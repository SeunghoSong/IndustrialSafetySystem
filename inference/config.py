import os

"""
config.py
프로젝트 전체에서 쓰는 경로/설정값을 한 곳에 모아둠.

사용 모델: Hansung-Cho/yolov8-ppe-detection (Hugging Face, YOLOv8n)
"""

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ── 로컬 개발용 경로 (export.py에서 pt -> onnx 변환할 때 사용) ──────
PT_MODEL_PATH = os.path.join(BASE_DIR, "models", "best.pt")
ONNX_MODEL_PATH = os.path.join(BASE_DIR, "models", "best.onnx")

# ── 실제 컨테이너 배포 시 읽는 경로 (환경변수 없으면 위 onnx 경로 기본값) ──
MODEL_PATH = os.environ.get("MODEL_PATH", ONNX_MODEL_PATH)

# ── 이 테스트 모델(Hansung-Cho/yolov8-ppe-detection)의 실제 클래스 순서 ──
CLASS_NAMES = os.environ.get("CLASS_NAMES",
    "Hardhat,Mask,NO-Hardhat,NO-Mask,NO-Safety Vest,Person,Safety Cone,Safety Vest,machinery,vehicle"
).split(",")

VIOLATION_CLASSES = os.environ.get("VIOLATION_CLASSES",
    "NO-Hardhat,NO-Mask,NO-Safety Vest"
).split(",")

# 실측: NO-Safety Vest 가 0.38 로 잡히는 경우가 있어 0.5 는 너무 높다
CONF_THRESHOLD = float(os.environ.get("CONF_THRESHOLD", 0.35))
IOU_THRESHOLD = float(os.environ.get("IOU_THRESHOLD", 0.45))
INPUT_SIZE = int(os.environ.get("INPUT_SIZE", 640))

REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
QUEUE_KEY = os.environ.get("QUEUE_KEY", "image_queue")
VIOLATION_CHANNEL = os.environ.get("VIOLATION_CHANNEL", "violations")
LATEST_FRAME_KEY = os.environ.get("LATEST_FRAME_KEY", "latest_frame")

VIOLATION_BOX_COLOR = (0, 0, 255)
NORMAL_BOX_COLOR = (0, 255, 0)