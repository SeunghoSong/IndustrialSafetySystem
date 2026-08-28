from huggingface_hub import hf_hub_download
from ultralytics import YOLO
import shutil

# 1. 다운로드
ckpt_path = hf_hub_download(
    repo_id="Hansung-Cho/yolov8-ppe-detection",
    filename="best.pt"
)

# 2. models/ 폴더로 복사 (우리 프로젝트 구조에 맞게)
shutil.copy(ckpt_path, "models/best.pt")

# 3. 클래스 이름 확인 (config.py 수정할 때 필요)
model = YOLO("models/best.pt")
print(model.names)