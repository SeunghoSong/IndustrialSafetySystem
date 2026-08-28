"""receiver 단독 실행 검증용 스크립트.

사전 준비:
    docker compose -f docker-compose.receiver.yml up --build -d

실행:
    python receiver/test_upload.py [이미지_경로]
    (경로 생략 시 receiver/test.jpg 사용)

업로드 후 redis 큐에 실제로 들어간 항목을 꺼내와 원본과 바이트 단위로 비교하고,
눈으로 확인할 수 있도록 verify_output/ 폴더에 이미지로 복원해서 저장한다.
"""
import base64
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

RECEIVER_URL = "http://localhost:8000/upload"
DEFAULT_IMAGE = Path(__file__).parent / "test.jpg"
VERIFY_DIR = Path(__file__).parent / "verify_output"


def upload(image_path):
    data = image_path.read_bytes()
    req = urllib.request.Request(
        RECEIVER_URL, data=data,
        headers={"Content-Type": "image/jpeg", "X-Device-Id": "test-script"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        body = json.loads(resp.read().decode())
        print(f"[test] POST {RECEIVER_URL} -> {resp.status} {body}")
        return body["id"]


def fetch_last_queued_envelope():
    # receiver가 RPUSH로 꼬리에 추가하므로, 방금 넣은 항목은 리스트의 마지막(-1) 요소다.
    result = subprocess.run(
        ["docker", "exec", "infer-queue", "redis-cli", "LINDEX", "image_queue", "-1"],
        capture_output=True, text=True,
    )
    if result.returncode != 0 or not result.stdout.strip():
        print(f"[test] 큐 조회 실패: {result.stderr.strip() or '(빈 결과)'}")
        return None
    return json.loads(result.stdout.strip())


def verify_and_save(image_id, original_bytes, envelope):
    if envelope is None:
        print("[test] 확인 불가: 큐에서 항목을 가져오지 못함")
        return
    if envelope.get("id") != image_id:
        print(f"[test] 경고: 큐 마지막 항목 id({envelope.get('id')})가 "
              f"업로드 응답 id({image_id})와 다름 - 다른 요청과 섞였을 수 있음")

    queued_bytes = base64.b64decode(envelope["image"])
    match = queued_bytes == original_bytes
    print(f"[test] 원본과 큐에 저장된 이미지 바이트 일치 여부: {match}")

    VERIFY_DIR.mkdir(exist_ok=True)
    out_path = VERIFY_DIR / f"{envelope.get('id', image_id)}.jpg"
    out_path.write_bytes(queued_bytes)
    print(f"[test] 큐에서 복원한 이미지를 저장함: {out_path} "
          f"(device={envelope.get('device')}, ts={envelope.get('ts')})")


if __name__ == "__main__":
    image_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_IMAGE
    if not image_path.exists():
        print(f"[test] 이미지 파일을 찾을 수 없습니다: {image_path}")
        sys.exit(1)

    original_bytes = image_path.read_bytes()

    try:
        image_id = upload(image_path)
    except urllib.error.URLError as exc:
        print(f"[test] receiver 연결 실패: {exc}")
        print("[test] docker compose -f docker-compose.receiver.yml up --build 로 먼저 띄우세요.")
        sys.exit(1)

    envelope = fetch_last_queued_envelope()
    verify_and_save(image_id, original_bytes, envelope)
