# Industrial Safety System

ESP32-S3(FOMO)로 사람을 감지해 사진을 찍고, 라즈베리파이에서 YOLOv8(ONNX)로
보호장구 미착용을 판별한 뒤, 위반 순간만 클라우드에 기록하는 엣지 AI 관제 시스템입니다.

## 아키텍처

```
ESP32-S3 --POST /upload--> [receiver] --RPUSH--> [redis: image_queue]
 FOMO 사람감지                                          |
 5초 쿨다운                                        BLPOP|
                                                        v
                                                  [inference]
                                    ONNX 추론 → 위반 판별 → 박스 그리기
                                          |                        |
                              위반 사진 저장 + PUBLISH      latest_frame (TTL 10s)
                                          |                        |
                                SUBSCRIBE v                        v
                                    [webserver] --업로드--> Supabase (Storage + DB)
                                    /stream (MJPEG)                    |
                                          ^                            | Realtime 구독
                                          |  /api/stream               v
                                       [web] 관제 대시보드  http://<host>:8080
```

핵심은 **클라우드로 나가는 트래픽이 위반 순간의 사진 한 장뿐**이라는 점입니다.
상시 영상 전송이 없어 서버/통신 비용이 들지 않습니다.

## 컨테이너 구성

| 컨테이너 | 베이스 | 역할 |
|---|---|---|
| `redis` | `redis:7-alpine` | 추론 큐, 최신 프레임, 위반 pub/sub |
| `receiver` | python + Flask | ESP32 사진 수신 → 큐 적재 |
| `inference` | python + onnxruntime | ONNX 추론, 위반 판별, 박스 그리기 |
| `webserver` | python + Flask | MJPEG 스트림, Supabase 업로드 |
| `web` | nginx | 관제 대시보드 (갤러리 · 통계 · 실시간 알림) |

## 빠른 시작

```bash
cp .env.example .env      # 값을 채운다 (아래 참고)
docker compose up -d --build
```

브라우저에서 **http://localhost:8080** (파이에서 띄웠으면 `http://<파이IP>:8080`)

`best.onnx` 는 저장소에 포함돼 있어 **클론 직후 바로 빌드됩니다.** 별도 준비가 필요 없습니다.

### Supabase 준비 (최초 1회)

프로젝트를 새로 만들었다면 SQL Editor에서 순서대로 실행합니다.

| 순서 | 파일 | 하는 일 |
|---|---|---|
| 1 | `supabase/01_schema.sql` | `violations` 테이블, 인덱스, Storage 버킷 |
| 2 | `supabase/02_rls.sql` | anon 읽기 정책 |
| 3 | `supabase/03_realtime.sql` | Realtime 발행 등록 |
| 4 | `supabase/04_compat.sql` | webserver insert 형식 → 대시보드 컬럼 변환 트리거 |
| 5 | `supabase/99_seed.sql` | 더미 데이터 (선택) |

### 키 두 개의 역할이 다릅니다

| 변수 | 키 | 쓰는 곳 | 성격 |
|---|---|---|---|
| `SUPABASE_KEY` | secret / service_role | `webserver` | **RLS 우회.** 깃·채팅·브라우저 금지 |
| `SUPABASE_ANON_KEY` | publishable / anon | `web` | 브라우저 노출이 정상. RLS 적용 |

신형(`sb_secret_...`)과 구형 JWT 둘 다 동작합니다.
신형 키에는 `supabase-py 2.18` 이상이 필요하며 이미 반영돼 있습니다.

## ESP32 펌웨어

`camera/esp32_camera/esp32_camera.ino` — Arduino IDE로 XIAO ESP32-S3 Sense에 업로드합니다.
`camera/FOMO_lib.zip` 이 Edge Impulse 라이브러리입니다.

업로드 전에 세 줄을 채워야 합니다.

```cpp
const char* WIFI_SSID     = "...";
const char* WIFI_PASSWORD = "...";
const char* SERVER_URL    = "http://<파이IP>:8000/upload";
```

파이 IP는 **고정 IP나 mDNS로 잡아두세요.** DHCP로 바뀌면 펌웨어를 다시 구워야 합니다.

FOMO가 사람을 감지하면 **5초 쿨다운**을 두고 VGA(640×480) JPEG를 전송합니다.
쿨다운은 `SEND_COOLDOWN_MS` 로 조정합니다.

해상도를 바꿀 때는 **세 곳을 함께** 고쳐야 합니다. `frame_size` 만 바꾸면
`fmt2rgb888()` 이 버퍼를 넘어 크래시합니다.

```cpp
.frame_size = FRAMESIZE_VGA,
#define EI_CAMERA_RAW_FRAME_BUFFER_COLS 640
#define EI_CAMERA_RAW_FRAME_BUFFER_ROWS 480
```

VGA 기준 프레임 버퍼가 921KB라 `ps_malloc` 으로 PSRAM에서 할당합니다.
Arduino IDE 의 **Tools → PSRAM 을 반드시 켜세요.** 꺼져 있으면 할당에 실패합니다.

## 설정

대부분 기본값으로 동작합니다. 바꿀 만한 것만 적습니다.

| 변수 | 기본값 | 설명 |
|---|---|---|
| `CONF_THRESHOLD` | `0.35` | 낮출수록 민감. 0.5는 조끼 미착용(0.38)을 놓칩니다 |
| `QUEUE_MAXLEN` | `10` | 추론이 밀렸을 때 버릴 백로그 상한 |
| `CLASS_NAMES` | (config.py) | **compose에서 덮어쓰지 마세요.** 모델과 어긋납니다 |
| `VIOLATION_CLASSES` | `NO-Hardhat,NO-Mask,NO-Safety Vest` | 위반으로 볼 클래스 |

모델 클래스는 10종입니다.

```
Hardhat, Mask, NO-Hardhat, NO-Mask, NO-Safety Vest,
Person, Safety Cone, Safety Vest, machinery, vehicle
```

### 모델 교체

```bash
cd inference
python download.py    # Hugging Face 에서 best.pt 내려받기
python export.py      # best.pt -> models/best.onnx
```

클래스가 달라지면 `inference/config.py` 의 `CLASS_NAMES` 와
`web/html/app.js` 의 `TYPE_META`(한글 라벨) 를 함께 고칩니다.

## 인터페이스

### receiver (`:8000`)

| Method | Path | 요청 | 응답 |
|---|---|---|---|
| POST | `/upload` | raw JPEG(`image/jpeg`) 또는 multipart. 선택 헤더 `X-Device-Id` | `200 {"status":"queued","id":"..."}` |
| GET | `/health` | - | `200 {"status":"ok"}` / `503` |

### webserver (`:3000`)

| Method | Path | 설명 |
|---|---|---|
| GET | `/stream` | 최신 프레임 MJPEG (`multipart/x-mixed-replace`) |
| GET | `/`, `/gallery` | 초기 확인용 페이지. 실제 관제는 `web` 대시보드를 씁니다 |

### web (`:8080`)

관제 대시보드. 위반 갤러리(Supabase Realtime 구독), 통계, 상세보기,
현장 뷰(`/api/stream` → `webserver:3000/stream` 프록시).

`?demo=1` 을 붙이면 Supabase 없이 샘플 데이터로 화면을 볼 수 있습니다.
자세한 내용은 `web/README.md` 를 참고하세요.

### redis (내부 전용)

| 키/채널 | 타입 | 용도 |
|---|---|---|
| `image_queue` | List | receiver → inference (`RPUSH` / `BLPOP`) |
| `latest_frame` | String (TTL 10s) | inference → webserver 최신 프레임 |
| `violations` | Pub/Sub | inference → webserver 위반 알림 |

`violations` 채널 메시지:

```json
{
  "file": "1787896583_77997e7f.jpg",
  "device": "xiao-esp32s3-01",
  "ts": 1787896583.12,
  "detections": [
    {"class": "NO-Hardhat", "confidence": 0.87, "box": [x1,y1,x2,y2], "violation": true}
  ]
}
```

`inference` 는 이 파일을 공유 볼륨 `violation_images` 에 **먼저 저장한 뒤** 발행합니다.
순서가 바뀌면 `webserver` 가 파일을 못 찾아 업로드가 전부 실패합니다.

## 폴더 구조

```
IndustrialSafetySystem/
├── docker-compose.yml
├── .env.example
├── camera/
│   ├── esp32_camera/esp32_camera.ino   # ESP32-S3 펌웨어 (FOMO + HTTP POST)
│   └── FOMO_lib.zip
├── receiver/       app.py
├── inference/      config.py, inference.py, worker.py, download.py, export.py
│                   models/best.onnx
├── webserver/      app.py, templates/
├── web/            Dockerfile, nginx.conf, html/   (관제 대시보드)
└── supabase/       01~04, 99.sql
```

## 문제 해결

| 증상 | 원인 |
|---|---|
| `inference` 재시작 반복 | `models/best.onnx` 손상. `export.py` 로 다시 생성 |
| `webserver` 재시작 반복 | `SUPABASE_KEY` 형식. 신형 키는 supabase-py 2.18+ 필요 |
| 갤러리가 계속 빈 화면 | `02_rls.sql` / `03_realtime.sql` 실행 누락 |
| 현장 뷰가 "대기 중" | 사람이 감지되지 않으면 정상. `latest_frame` TTL 10초 |
| 감지가 이상함 | compose에서 `CLASS_NAMES` 를 덮어쓰고 있지 않은지 확인 |
| ESP32가 전송 실패 | 게스트 WiFi의 AP 격리. 폰 핫스팟 권장 |
```
