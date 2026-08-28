"""
inference.py
best.onnx로 이미지를 추론하고, 미착용(위반) 여부를 판별하는 핵심 모듈.
"""

import sys
import os
import cv2
import numpy as np
import onnxruntime as ort

import config


class PPEDetector:
    def __init__(self, onnx_path=config.MODEL_PATH):
        print(f"[진행] ONNX 모델 로드 중: {onnx_path}")
        self.session = ort.InferenceSession(
            onnx_path, providers=["CPUExecutionProvider"]
        )
        self.input_name = self.session.get_inputs()[0].name
        print(f"[확인] 입력 노드 이름: {self.input_name}")

    def preprocess(self, image_bgr):
        # """Letterbox 방식으로 리사이즈 (비율 유지 + 패딩). 스케일/패딩 값도 같이 반환."""
        orig_h, orig_w = image_bgr.shape[:2]
        scale = min(config.INPUT_SIZE / orig_w, config.INPUT_SIZE / orig_h)
        new_w, new_h = int(orig_w * scale), int(orig_h * scale)

        resized = cv2.resize(image_bgr, (new_w, new_h))

        pad_w = config.INPUT_SIZE - new_w
        pad_h = config.INPUT_SIZE - new_h
        top, bottom = pad_h // 2, pad_h - pad_h // 2
        left, right = pad_w // 2, pad_w - pad_w // 2

        padded = cv2.copyMakeBorder(
            resized, top, bottom, left, right,
            cv2.BORDER_CONSTANT, value=(114, 114, 114)
        )

        img = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        img = img.astype(np.float32) / 255.0
        img = img.transpose(2, 0, 1)
        img = np.expand_dims(img, axis=0)

        # 나중에 좌표 복원할 때 필요한 값들 저장
        self._scale = scale
        self._pad = (left, top)

        return img

    def postprocess(self, outputs, orig_shape):
        """YOLOv8 onnx 출력을 파싱해서 confidence threshold + NMS 적용 (letterbox 좌표 복원 포함)."""
        predictions = np.squeeze(outputs[0]).T

        boxes, scores, class_ids = [], [], []
        scale = self._scale
        pad_x, pad_y = self._pad

        for pred in predictions:
            class_scores = pred[4:]
            class_id = int(np.argmax(class_scores))
            confidence = float(class_scores[class_id])

            if confidence < config.CONF_THRESHOLD:
                continue

            cx, cy, w, h = pred[0], pred[1], pred[2], pred[3]

            # 패딩 제거 후 원본 스케일로 복원
            x1 = (cx - w / 2 - pad_x) / scale
            y1 = (cy - h / 2 - pad_y) / scale
            x2 = (cx + w / 2 - pad_x) / scale
            y2 = (cy + h / 2 - pad_y) / scale

            boxes.append([x1, y1, x2 - x1, y2 - y1])
            scores.append(confidence)
            class_ids.append(class_id)

        if not boxes:
            return []

        indices = cv2.dnn.NMSBoxes(boxes, scores, config.CONF_THRESHOLD, config.IOU_THRESHOLD)

        detections = []
        for i in np.array(indices).flatten():
            x, y, w, h = boxes[i]
            class_id = class_ids[i]
            class_name = (
                config.CLASS_NAMES[class_id]
                if class_id < len(config.CLASS_NAMES)
                else f"unknown-{class_id}"
            )
            is_violation = class_name in config.VIOLATION_CLASSES

            detections.append({
                "class": class_name,
                "confidence": round(scores[i], 3),
                "box": [int(x), int(y), int(x + w), int(y + h)],
                "violation": is_violation,
            })

        return detections

    def draw_boxes(self, image_bgr, detections):
        annotated = image_bgr.copy()
        for det in detections:
            x1, y1, x2, y2 = det["box"]
            color = (
                config.VIOLATION_BOX_COLOR
                if det["violation"]
                else config.NORMAL_BOX_COLOR
            )
            label = f"{det['class']} {det['confidence']:.2f}"

            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                annotated,
                label,
                (x1, max(y1 - 10, 0)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                color,
                2,
            )
        return annotated

    def detect(self, image_bgr):
        """이미지 한 장을 받아 위반 여부 + 상세 결과를 반환하는 최종 인터페이스."""
        input_tensor = self.preprocess(image_bgr)
        outputs = self.session.run(None, {self.input_name: input_tensor})
        detections = self.postprocess(outputs, image_bgr.shape)
        annotated_image = self.draw_boxes(image_bgr, detections)

        has_violation = any(det["violation"] for det in detections)

        return {
            "violation": has_violation,
            "detections": detections,
            "annotated_image": annotated_image,
        }


def detect_from_path(image_path, onnx_path=config.MODEL_PATH):
    """파일 경로를 받아 바로 결과를 반환하는 헬퍼 함수."""
    image = cv2.imread(image_path)
    if image is None:
        raise FileNotFoundError(f"이미지를 읽을 수 없습니다: {image_path}")

    detector = PPEDetector(onnx_path)
    return detector.detect(image)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("사용법: python inference.py <이미지경로>")
        sys.exit(1)

    image_path = sys.argv[1]
    result = detect_from_path(image_path)

    print(f"\n[결과] 위반 여부: {result['violation']}")
    for det in result["detections"]:
        mark = "🔴" if det["violation"] else "🟢"
        print(f"  {mark} {det['class']} (conf={det['confidence']}) box={det['box']}")

    os.makedirs(os.path.join(config.BASE_DIR, "outputs"), exist_ok=True)
    out_path = os.path.join(
        config.BASE_DIR, "outputs", "result_" + os.path.basename(image_path)
    )

    # 한글 경로 대응: cv2.imwrite 대신 imencode + 파일 쓰기 사용
    success, encoded_img = cv2.imencode(".jpg", result["annotated_image"])
    if success:
        with open(out_path, "wb") as f:
            f.write(encoded_img.tobytes())
        print(f"\n[저장 성공] 결과 이미지: {out_path}")
    else:
        print(f"\n[저장 실패] 이미지 인코딩에 실패했습니다.")