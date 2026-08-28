"""
export.py
best.pt (YOLOv8 PyTorch 모델)를 best.onnx로 변환하는 스크립트.

사용법:
    1. models/best.pt 파일을 넣어둔다.
    2. 터미널에서 실행: python export.py
    3. models/best.onnx 가 생성되면 성공.
"""

import os
import shutil
from ultralytics import YOLO
import config


def export_to_onnx():
    if not os.path.exists(config.PT_MODEL_PATH):
        print(f"[에러] best.pt 파일이 없습니다: {config.PT_MODEL_PATH}")
        print("       models/ 폴더에 best.pt를 먼저 넣어주세요.")
        return

    print(f"[진행] 모델 로드 중: {config.PT_MODEL_PATH}")
    model = YOLO(config.PT_MODEL_PATH)

    print(f"[확인] 모델이 가진 클래스: {model.names}")

    print(f"[진행] ONNX로 export 중 (imgsz={config.INPUT_SIZE})...")
    exported_path = model.export(format="onnx", imgsz=config.INPUT_SIZE)

    print(f"[완료] ONNX 파일 생성 위치: {exported_path}")

    # export()가 models/ 폴더가 아닌 다른 곳(pt 파일과 같은 폴더)에
    # 만들었을 수 있으므로, 우리가 쓰기로 한 위치(config.ONNX_MODEL_PATH)로 확실히 복사
    if os.path.abspath(exported_path) != os.path.abspath(config.ONNX_MODEL_PATH):
        shutil.copy(exported_path, config.ONNX_MODEL_PATH)
        print(f"[복사] {config.ONNX_MODEL_PATH} 로 복사 완료")

    print(f"[완료] 최종 위치: {config.ONNX_MODEL_PATH}")


if __name__ == "__main__":
    export_to_onnx()