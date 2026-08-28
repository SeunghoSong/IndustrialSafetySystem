import base64
import json
import os
import time
import uuid

import cv2
import numpy as np
import onnxruntime as ort
import redis

REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
QUEUE_KEY = os.environ.get("QUEUE_KEY", "image_queue")
VIOLATION_CHANNEL = os.environ.get("VIOLATION_CHANNEL", "violations")
LATEST_FRAME_KEY = os.environ.get("LATEST_FRAME_KEY", "latest_frame")
MODEL_PATH = os.environ.get("MODEL_PATH", "/app/best.onnx")
CONF_THRESHOLD = float(os.environ.get("CONF_THRESHOLD", "0.5"))
IOU_THRESHOLD = float(os.environ.get("IOU_THRESHOLD", "0.45"))
INPUT_SIZE = int(os.environ.get("INPUT_SIZE", "640"))
VIOLATIONS_DIR = os.environ.get("VIOLATIONS_DIR", "/app/violations")

CLASS_NAMES = [c.strip() for c in os.environ.get("CLASS_NAMES", "").split(",") if c.strip()]
VIOLATION_CLASSES = {c.strip() for c in os.environ.get("VIOLATION_CLASSES", "").split(",") if c.strip()}

os.makedirs(VIOLATIONS_DIR, exist_ok=True)

r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0)
session = ort.InferenceSession(MODEL_PATH, providers=["CPUExecutionProvider"])
input_name = session.get_inputs()[0].name


def letterbox(image, size):
    h, w = image.shape[:2]
    scale = min(size / h, size / w)
    nh, nw = int(round(h * scale)), int(round(w * scale))
    resized = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_LINEAR)
    pad_top = (size - nh) // 2
    pad_bottom = size - nh - pad_top
    pad_left = (size - nw) // 2
    pad_right = size - nw - pad_left
    padded = cv2.copyMakeBorder(
        resized, pad_top, pad_bottom, pad_left, pad_right,
        cv2.BORDER_CONSTANT, value=(114, 114, 114),
    )
    return padded, scale, pad_left, pad_top


def preprocess(image):
    padded, scale, pad_left, pad_top = letterbox(image, INPUT_SIZE)
    blob = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    blob = np.transpose(blob, (2, 0, 1))[None, ...]
    return blob, scale, pad_left, pad_top


def postprocess(output, scale, pad_left, pad_top, orig_w, orig_h):
    # Ultralytics ONNX export shape: (1, 4 + num_classes, num_boxes) -> transpose to (num_boxes, 4 + num_classes)
    preds = np.squeeze(output[0], axis=0).T
    boxes_xywh = preds[:, :4]
    class_scores = preds[:, 4:]
    class_ids = np.argmax(class_scores, axis=1)
    confs = class_scores[np.arange(len(class_ids)), class_ids]

    keep = confs >= CONF_THRESHOLD
    boxes_xywh, class_ids, confs = boxes_xywh[keep], class_ids[keep], confs[keep]
    if len(boxes_xywh) == 0:
        return []

    cx, cy, w, h = boxes_xywh[:, 0], boxes_xywh[:, 1], boxes_xywh[:, 2], boxes_xywh[:, 3]
    x1 = cx - w / 2
    y1 = cy - h / 2
    boxes_xyxy = np.stack([x1, y1, w, h], axis=1)  # x, y, w, h for NMSBoxes

    indices = cv2.dnn.NMSBoxes(
        boxes_xyxy.tolist(), confs.tolist(), CONF_THRESHOLD, IOU_THRESHOLD
    )
    if len(indices) == 0:
        return []
    indices = np.array(indices).flatten()

    detections = []
    for i in indices:
        bx, by, bw, bh = boxes_xyxy[i]
        # undo letterbox padding/scale to map back to original image coordinates
        ox1 = (bx - pad_left) / scale
        oy1 = (by - pad_top) / scale
        ox2 = (bx + bw - pad_left) / scale
        oy2 = (by + bh - pad_top) / scale
        ox1, oy1 = max(0, ox1), max(0, oy1)
        ox2, oy2 = min(orig_w, ox2), min(orig_h, oy2)

        cls_id = int(class_ids[i])
        name = CLASS_NAMES[cls_id] if cls_id < len(CLASS_NAMES) else str(cls_id)
        detections.append({
            "class": name,
            "confidence": float(confs[i]),
            "box": [float(ox1), float(oy1), float(ox2), float(oy2)],
            "violation": name in VIOLATION_CLASSES,
        })
    return detections


def draw_detections(image, detections):
    for det in detections:
        x1, y1, x2, y2 = [int(v) for v in det["box"]]
        color = (0, 0, 255) if det["violation"] else (0, 200, 0)
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 2)
        label = f'{det["class"]} {det["confidence"]:.2f}'
        cv2.putText(image, label, (x1, max(0, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    return image


def process_envelope(raw):
    envelope = json.loads(raw)
    image_bytes = base64.b64decode(envelope["image"])
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        return

    orig_h, orig_w = image.shape[:2]
    blob, scale, pad_left, pad_top = preprocess(image)
    output = session.run(None, {input_name: blob})
    detections = postprocess(output, scale, pad_left, pad_top, orig_w, orig_h)

    annotated = draw_detections(image.copy(), detections) if detections else image
    ok, buf = cv2.imencode(".jpg", annotated)
    if ok:
        r.set(LATEST_FRAME_KEY, buf.tobytes(), ex=10)

    violations = [d for d in detections if d["violation"]]
    if violations:
        filename = f'{int(envelope["ts"])}_{uuid.uuid4().hex[:8]}.jpg'
        cv2.imwrite(os.path.join(VIOLATIONS_DIR, filename), annotated)
        message = {
            "file": filename,
            "device": envelope.get("device"),
            "ts": envelope["ts"],
            "detections": violations,
        }
        r.publish(VIOLATION_CHANNEL, json.dumps(message))


def main():
    print(f"[inference] model={MODEL_PATH} classes={CLASS_NAMES} violation_classes={VIOLATION_CLASSES}", flush=True)
    while True:
        item = r.blpop(QUEUE_KEY, timeout=5)
        if item is None:
            continue
        _, raw = item
        try:
            process_envelope(raw)
        except Exception as exc:  # keep the worker alive across bad frames
            print(f"[inference] error processing frame: {exc}", flush=True)


if __name__ == "__main__":
    main()
