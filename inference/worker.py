"""
worker.py
redis의 image_queue를 계속 감시(BLPOP)하다가 이미지가 들어오면
YOLO 추론 -> 위반 판별 -> 결과를 redis에 다시 기록하는 무한 루프 워커.

가정한 image_queue 데이터 형식 :
{
    "file": "1735300000_ab12cd34.jpg",
    "device": "xiao-esp32s3-01",
    "ts": 1735300000.123,
    "image": "<base64 인코딩된 JPEG bytes>"
}

"""

import json
import base64
import os
import time
import traceback
import uuid

import cv2
import numpy as np
import redis

import config
from inference import PPEDetector

# webserver 가 이 폴더에서 파일을 읽어 Supabase 로 업로드한다.
# (docker-compose 의 violation_images 볼륨이 두 컨테이너에 함께 마운트됨)
VIOLATIONS_DIR = os.environ.get("VIOLATIONS_DIR", "/app/violations")
os.makedirs(VIOLATIONS_DIR, exist_ok=True)


def connect_redis():
    """redis 연결. 연결될 때까지 재시도 (컨테이너 시작 순서 이슈 대응)."""
    while True:
        try:
            r = redis.Redis(host=config.REDIS_HOST, port=6379, decode_responses=False)
            r.ping()
            print(f"[진행] redis 연결 성공: {config.REDIS_HOST}")
            return r
        except redis.exceptions.ConnectionError:
            print(f"[대기] redis 연결 실패, 3초 후 재시도... ({config.REDIS_HOST})")
            time.sleep(3)


def parse_queue_item(raw_item):
    """
    큐에서 꺼낸 원본 데이터를 (image_bgr, device, ts, filename)으로 변환.

    """
    device = "unknown"
    ts = time.time()
    filename = f"{int(ts)}.jpg"

    try:
        # 1순위: JSON 형식 시도
        data = json.loads(raw_item.decode("utf-8"))
        image_bytes = base64.b64decode(data["image"])
        device = data.get("device", device)
        ts = data.get("ts", ts)
        filename = data.get("file", filename)
    except (json.JSONDecodeError, UnicodeDecodeError, KeyError):
        # 2순위: JSON이 아니면 raw bytes 그대로 이미지로 간주
        image_bytes = raw_item

    nparr = np.frombuffer(image_bytes, np.uint8)
    image_bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    return image_bgr, device, ts, filename


def main():
    print("[시작] inference worker 실행")
    r = connect_redis()

    print("[진행] 모델 로드 중...")
    detector = PPEDetector()
    print("[완료] 모델 로드 완료, 큐 감시 시작")

    while True:
        try:
            # BLPOP: 큐가 비어있으면 최대 5초 대기, 들어오면 즉시 반환
            item = r.blpop(config.QUEUE_KEY, timeout=5)
            if item is None:
                continue  # 5초 동안 아무것도 안 들어옴 -> 다시 대기

            _, raw_item = item
            image_bgr, device, ts, filename = parse_queue_item(raw_item)

            if image_bgr is None:
                print(f"[경고] 이미지 디코딩 실패, 건너뜀 (device={device})")
                continue

            # ── 추론 ──────────────────────────────────────
            result = detector.detect(image_bgr)

            # ── 최신 프레임 저장 (웹 실시간 스트리밍용) ──────────
            success, encoded = cv2.imencode(".jpg", result["annotated_image"])
            if success:
                r.set(config.LATEST_FRAME_KEY, encoded.tobytes(), ex=10)  # TTL 10초

            # ── 위반이면 파일 저장 후 violations 채널에 발행 ──────
            if result["violation"]:
                # 같은 초에 두 건이 들어와도 덮어쓰지 않도록 uuid 를 붙인다
                filename = f"{int(ts)}_{uuid.uuid4().hex[:8]}.jpg"
                out_path = os.path.join(VIOLATIONS_DIR, filename)

                # ★ 반드시 publish 보다 먼저.
                #   webserver 가 메시지를 받는 즉시 이 파일을 열기 때문에,
                #   순서가 바뀌면 FileNotFoundError 로 업로드가 통째로 실패한다.
                ok, encoded_jpg = cv2.imencode(".jpg", result["annotated_image"])
                if not ok:
                    print(f"[경고] 위반 이미지 인코딩 실패, 발행 건너뜀 (device={device})")
                    continue
                with open(out_path, "wb") as f:
                    f.write(encoded_jpg.tobytes())

                message = {
                    "file": filename,
                    "device": device,
                    "ts": ts,
                    "detections": result["detections"],  # class/confidence/box/violation
                }
                r.publish(config.VIOLATION_CHANNEL, json.dumps(message))
                print(f"[위반 발생] device={device} file={filename} "
                      f"detections={[d['class'] for d in result['detections'] if d['violation']]}")
            else:
                print(f"[정상] device={device} file={filename}")

        except Exception as e:
            print(f"[에러] 처리 중 예외 발생: {e}")
            traceback.print_exc()
            time.sleep(1)  # 에러 나도 루프 자체는 멈추지 않음


if __name__ == "__main__":
    main()