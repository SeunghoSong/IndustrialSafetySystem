# 스마트 산업 안전 시스템 — AI 모델 & ONNX 엔진 (팀원3)

PPE(안전모/조끼/마스크) 미착용 탐지 모델. YOLOv8(.pt) → ONNX 변환 후,
onnxruntime으로 추론하여 위반자를 판별하고 redis 큐와 연동하는 `inference` 컨테이너 담당 파트입니다.

## 사용 모델

**Hansung-Cho/yolov8-ppe-detection** (Hugging Face, YOLOv8n 기반)
https://huggingface.co/Hansung-Cho/yolov8-ppe-detection

건설현장 PPE 데이터셋으로 fine-tuning된 공개 모델을 팀 프로젝트의 정식 탐지 모델로 채택했습니다.

| Metric | Score |
|---|---|
| mAP@0.50 | 0.744 |
| mAP@0.50:0.95 | 0.436 |
| Precision | 0.831 |
| Recall | 0.685 |

## 폴더 구조
raspberryPi_esp32/
├── models/
│ ├── best.pt # Hugging Face에서 다운로드, download.py 참고
│ └── best.onnx # export.py 실행하면 자동 생성
├── samples/ # 테스트용 이미지
├── outputs/ # 추론 결과 이미지 (gitignore됨)
├── config.py # 경로/클래스명/임계값 (환경변수로 오버라이드 가능)
├── export.py # best.pt -> best.onnx 변환
├── inference.py # onnxruntime 추론 + 전처리(letterbox) + NMS + 위반 판별
├── worker.py # redis 큐 감시 + 자동 추론 + 결과 발행 (컨테이너 진입점)
├── download.py # Hugging Face에서 best.pt 다운로드
├── Dockerfile
└── requirements.txt


## 클래스 목록 (10개)

모델이 탐지하는 클래스와 인덱스입니다. 순서가 중요하며 `config.py`의
`CLASS_NAMES`와 정확히 일치해야 합니다.

```python
{0: 'Hardhat', 1: 'Mask', 2: 'NO-Hardhat', 3: 'NO-Mask', 4: 'NO-Safety Vest',
 5: 'Person', 6: 'Safety Cone', 7: 'Safety Vest', 8: 'machinery', 9: 'vehicle'}
```

위반(미착용)으로 판정하는 클래스: `NO-Hardhat`, `NO-Mask`, `NO-Safety Vest`

## 시작하는 법

```bash
# 1. 가상환경 활성화
venv\Scripts\activate         # Windows
source venv/bin/activate      # Mac/Linux

# 2. 패키지 설치
pip install -r requirements.txt

# 3. 모델 다운로드 (최초 1회)
python download.py

# 4. onnx로 변환
python export.py

# 5. 샘플 이미지로 추론 테스트
python inference.py samples/sample.jpg
```

## 환경변수 (Docker Compose에서 주입됨)

| 변수 | 기본값 | 설명 |
|---|---|---|
| `MODEL_PATH` | `models/best.onnx` | ONNX 모델 경로 |
| `CLASS_NAMES` | `Hardhat,Mask,NO-Hardhat,NO-Mask,NO-Safety Vest,Person,Safety Cone,Safety Vest,machinery,vehicle` | 콤마 구분 전체 클래스 이름, 순서 중요 |
| `VIOLATION_CLASSES` | `NO-Hardhat,NO-Mask,NO-Safety Vest` | 위반으로 판정할 클래스 이름들 |
| `CONF_THRESHOLD` | `0.5` | confidence 임계값 |
| `IOU_THRESHOLD` | `0.45` | NMS IOU 임계값 |
| `INPUT_SIZE` | `640` | 모델 입력 해상도 |
| `REDIS_HOST` | `redis` | redis 컨테이너 호스트명 |
| `QUEUE_KEY` | `image_queue` | 소비할 이미지 큐 키 |
| `VIOLATION_CHANNEL` | `violations` | 위반 발생 시 발행할 pub/sub 채널 |
| `LATEST_FRAME_KEY` | `latest_frame` | 최신 프레임 저장 키 (TTL 10초) |

## 핵심 함수 인터페이스

```python
from inference import PPEDetector
import cv2

detector = PPEDetector()          # 모델 1회 로드
image = cv2.imread("사진.jpg")     # BGR 이미지
result = detector.detect(image)
```

**출력:**
```json
{
  "violation": true,
  "detections": [
    {"class": "NO-Hardhat", "confidence": 0.92, "box": [120, 45, 260, 190], "violation": true},
    {"class": "Person", "confidence": 0.81, "box": [10, 5, 400, 450], "violation": false}
  ],
  "annotated_image": "<numpy array, 바운딩 박스 그려진 BGR 이미지>"
}
```

## worker.py — redis 연동 (inference 컨테이너)

`image_queue`를 `BLPOP`으로 계속 감시하다가:
1. 이미지를 꺼내서 `PPEDetector.detect()` 호출
2. 결과 이미지를 `latest_frame`에 저장 (실시간 스트리밍용, TTL 10초)
3. 위반 있으면 `violations` 채널에 JSON 발행

```json
{
  "file": "1735300000_ab12cd34.jpg",
  "device": "xiao-esp32s3-01",
  "ts": 1735300000.123,
  "detections": [ ... ]
}
```

### ⚠️ 미확정 — 팀2 확인 필요

`worker.py`의 `parse_queue_item()` 함수는 `receiver`가 `image_queue`에 넣는
데이터 형식을 **JSON(base64 이미지 포함) 또는 raw bytes 둘 다 시도**하도록
임시로 작성되어 있습니다. `receiver`의 실제 형식이 확정되면 이 함수만 수정하면 됩니다.

## 팀1(웹) 연동 참고

`violation_type` 라벨(`web/html/app.js`의 `TYPE_META`)에 반영할 클래스 목록은
위 "클래스 목록" 섹션과 동일합니다.

## Letterbox 전처리

단순 resize(stretch) 대신 **letterbox(비율 유지 + 패딩)** 방식을 씁니다.
정사각형이 아닌 이미지에서 바운딩 박스 좌표가 어긋나는 문제(같은 사람이 두 번
잡히는 등)를 이 방식으로 해결했습니다. `preprocess()`/`postprocess()` 참고.

