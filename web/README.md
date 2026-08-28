# 스마트 산업 안전 시스템 — 웹 파트

관제 대시보드 + 웹 서버 + Supabase 스키마. **팀원1(웹) 담당 범위만** 들어 있습니다.
다른 팀원의 컨테이너(redis / receiver / inference / webserver)가 하나도 없어도
이 폴더만으로 완전히 동작합니다.

```
safety-dashboard/
├── docker-compose.yml       웹 컨테이너 정의 (+ 팀원2가 붙일 자리 주석)
├── .env.example             → .env 로 복사해서 키 입력
├── supabase/
│   ├── 01_schema.sql        violations 테이블 + Storage 버킷 2개
│   ├── 02_rls.sql           RLS 정책 (anon = 읽기 전용)
│   ├── 03_realtime.sql      Realtime 발행 등록
│   ├── 04_compat.sql        webserver insert 형식 호환 트리거
│   └── 99_seed.sql          더미 데이터 + 실시간 테스트용 insert
├── integration/
│   └── supabase_uploader.py 업로드+insert 모듈 (팀원2/3 이 쓸지 선택)
└── web/
    ├── Dockerfile           nginx 기반, 빌드 단계 없음 (ARM64 그대로 동작)
    ├── nginx.conf           정적 서빙 + /api/stream → webserver MJPEG 프록시
    ├── docker-entrypoint.sh 환경변수 → config.js 자동 생성
    └── html/
        ├── index.html
        ├── styles.css
        ├── app.js
        └── config.example.js
```

---

## 1. Supabase 세팅 (10분)

1. https://supabase.com → New project 생성 (리전은 **Northeast Asia (Seoul)**)
2. 좌측 **SQL Editor** 에서 순서대로 실행

   | 순서 | 파일 | 하는 일 |
   |---|---|---|
   | 1 | `supabase/01_schema.sql` | `violations` 테이블, 인덱스, Storage 버킷 **2개** |
   | 2 | `supabase/02_rls.sql` | anon 읽기 정책 |
   | 3 | `supabase/03_realtime.sql` | Realtime 발행 등록 |
   | 4 | `supabase/04_compat.sql` | **webserver insert 형식 호환 계층** (팀원2 연동 시 필수) |
   | 5 | `supabase/99_seed.sql` | 더미 데이터 5건 |

   버킷을 `violation-images` 와 `violations` 두 개 만드는 이유는, 팀원2 webserver 의
   `SUPABASE_BUCKET` 기본값이 `violations` 이기 때문입니다. **어느 이름으로 올려도
   동작하므로 이름을 맞추려고 조율할 필요가 없습니다.**

3. **Project Settings → API Keys** 에서 값을 복사

   | 용도 | 신형 키 (2025~) | 구형 키 | 비고 |
   |---|---|---|---|
   | `SUPABASE_URL` | Project URL | 동일 | `https://<ref>.supabase.co` |
   | `SUPABASE_ANON_KEY` | `sb_publishable_...` | `anon` | 브라우저 노출이 정상. RLS 적용됨 |
   | `SUPABASE_SERVICE_ROLE_KEY` | `sb_secret_...` | `service_role` | **RLS 우회. 업로드 담당 컨테이너에만** |

   > **secret 키는 채팅·깃허브·문서 어디에도 붙여넣지 마세요.**
   > 그 키 하나로 RLS를 전부 우회해 DB를 읽고 쓰고 지울 수 있습니다.
   > 웹 컨테이너에는 주입되지 않도록 `docker-compose.yml` 에 설정돼 있습니다.

---

## 2. 실행

```bash
cp .env.example .env
```

> `mv` 나 이름 바꾸기가 아니라 **복사**입니다. `.env.example` 은 깃에 남아 있어야
> 팀원이 clone 했을 때 템플릿이 있습니다.

`.env` 를 채운 뒤:

```bash
docker compose up --build -d
```

브라우저에서 `http://localhost:8080` (파이에서 띄웠으면 `http://<파이IP>:8080`)

### `.env` 변수

| 변수 | 기본값 | 설명 |
|---|---|---|
| `SUPABASE_URL` | (필수) | 프로젝트 URL |
| `SUPABASE_ANON_KEY` | (필수) | publishable / anon 키. 웹이 사용 |
| `SUPABASE_SERVICE_ROLE_KEY` | (비움) | secret 키. 웹에는 주입 안 됨 |
| `SUPABASE_KEY` | (비움) | 팀원2 코드가 읽는 이름. secret 키와 **같은 값** |
| `SUPABASE_BUCKET` | `violation-images` | 팀원2 코드가 읽음. 두 버킷 다 존재 |
| `SUPABASE_TABLE` | `violations` | 팀원2 코드가 읽음 |
| `STREAM_URL` | `/api/stream` | 브라우저가 볼 스트림 경로 |
| `WEBSERVER_UPSTREAM` | `http://webserver:3000` | nginx 가 프록시할 대상 |

### Docker 없이 빠르게 보기

```bash
cd web/html && cp config.example.js config.js
```

`config.js` 에 값을 채운 뒤:

```bash
python -m http.server 5500 --directory web/html
```

> `file://` 로 직접 열면 안 됩니다. Supabase JS가 CORS로 막힙니다.

### 데모 모드 — Supabase 없이 화면만 보기

URL 뒤에 `?demo=1` 을 붙이면 샘플 데이터 6건으로 화면이 채워집니다.
`config.js` 도, 인터넷도 필요 없습니다.

```
http://localhost:8080/?demo=1
```

**`d` 키를 누르면 새 위반이 들어온 것처럼 동작합니다** — 카드 등장 애니메이션,
빨간색 경고 플래시, 알림음까지 Realtime과 완전히 같은 경로를 탑니다.

발표 당일 인터넷이나 Supabase가 죽었을 때의 백업으로도 쓸 수 있습니다.

### UI / 디자인을 고칠 때

기본 구성은 파일이 이미지에 구워져 있어서 고칠 때마다 재빌드해야 합니다.
디자인 작업 중에는 `docker-compose.yml` 의 `web:` 아래에 볼륨을 붙이세요.

```yaml
    volumes:
      - ./web/html:/usr/share/nginx/html:ro
```

`docker compose up -d` 한 번이면, 이후로는 **파일 저장 → 새로고침**으로 바로 반영됩니다
(nginx 가 css/js 에 `no-cache` 를 걸어둠). **발표 전에는 다시 지우세요.**

| 바꿀 것 | 위치 |
|---|---|
| 색·간격·폰트 전부 | `styles.css` 최상단 `:root` 변수 |
| 위반 종류 라벨·색 | `app.js` 의 `TYPE_META` |
| 제목·문구 | `index.html` |

---

## 3. 동작 확인

**갤러리** — 더미 데이터 5건이 카드로 보이면 DB 연결 정상.
헤더의 `Supabase` 표시등이 초록불이면 Realtime 구독까지 성공.
빨간불이면 SQL 실행이 빠진 것이고, 화면에 원인이 표시됩니다.

**Realtime** — 대시보드를 띄워둔 채로 SQL Editor에서 실행:

```sql
insert into public.violations (violation_type, confidence, image_url, annotated_url)
values ('no_helmet', 0.97,
        'https://picsum.photos/seed/live/640/480',
        'https://picsum.photos/seed/live/640/480');
```

새로고침 없이 카드가 튀어나오고 빨간 경고 플래시가 터지면 성공입니다.
**안 뜨면 `02_rls.sql` 이나 `03_realtime.sql` 실행이 빠진 것입니다** —
둘 다 없으면 구독은 성공했다고 나오는데 이벤트만 조용히 안 옵니다.

**현장 뷰** — 파이가 없으면 "엣지 게이트웨이 대기 중"이 정상입니다.
`webserver` 가 뜨면 자동으로 스트림이 잡힙니다. 끊기면 1.5초마다 재연결을 시도하고,
복구되면 알아서 다시 붙습니다.

---

## 4. 팀원2 연동 (webserver)

`docker-compose.yml` 의 주석 블록을 참고해 같은 `safety-net` 네트워크에 붙이면 됩니다.
웹이 화면 표시를 위해 요구하는 건 **하나뿐**입니다.

```
GET http://webserver:3000/stream
  → Content-Type: multipart/x-mixed-replace; boundary=frame
```

nginx가 `/api/stream` 으로 프록시하므로 **CORS 설정이 필요 없습니다.**
컨테이너 이름이나 포트가 다르면 `.env` 의 `WEBSERVER_UPSTREAM` 만 고치면 됩니다.

`webserver` 가 없어도 웹 컨테이너는 정상 기동합니다
(nginx가 업스트림을 요청 시점에 해석하도록 구성해 둠).

### 역할 분담

| | 담당 |
|---|---|
| `/stream` (MJPEG), Supabase 업로드 + insert | webserver (팀원2) |
| 위반 갤러리, 통계, 상세보기, 실시간 알림 | **이 대시보드 (web)** |

**webserver 쪽 `/gallery` 라우트는 만들 필요 없습니다.** 이 대시보드가 대체합니다.
`/gallery` 는 읽기 전용 페이지라 있어도 아무것도 망가지지 않지만, 중복 작업입니다.

### nginx 설정에서 건드리면 안 되는 것

`nginx.conf` 의 `/api/stream` 블록에 있는 `proxy_buffering off` 는 **필수**입니다.
MJPEG 는 끝나지 않는 응답이라, 버퍼링을 켜두면 nginx가 응답을 모아뒀다 보내려 해서
화면이 영원히 멈춰 있거나 뭉텅이로 튑니다. `proxy_read_timeout` 도 길게(3600s) 잡혀 있어야
연결이 유지됩니다.

---

## 5. Supabase 쓰기 (업로드 + insert)

**담당: 팀원2 webserver.** 웹은 쓰기를 하지 않고 읽기만 합니다.
Supabase 테이블이 웹과 나머지 시스템의 **유일한 접점**입니다.

### 팀원2 는 자기 형식 그대로 넣으면 됩니다

`{file, device, ts, detections, image_url}` 을 그대로 insert 하면
`supabase/04_compat.sql` 의 트리거가 대시보드용 컬럼으로 자동 변환합니다.
**양쪽 다 코드를 고칠 필요가 없습니다.**

| webserver 가 보내는 것 | 트리거가 채우는 것 |
|---|---|
| `ts` (epoch float) | `detected_at` (timestamptz) |
| `device` | `device_id` |
| `detections[]` 의 `violation:true` 클래스 | `violation_type` (정렬·결합, 예 `no_helmet_no_vest`) |
| `detections[]` 의 최대 confidence | `confidence` |
| `detections[]` 전체 | `bbox` |

이미지를 한 장만 올리면 `annotated_url` 이 비고, 대시보드는 `image_url` 로 대체 표시합니다.
그 경우 상세보기의 원본↔검출결과 전환 버튼은 자동으로 숨겨집니다.

### 지켜야 할 것 두 가지

- **Storage 업로드를 먼저 끝내고 그다음 DB insert.** 순서가 반대면 Realtime이 즉시
  카드를 띄우는데 이미지가 아직 없어서 깨져 보입니다.
- **같은 위반은 10초 쿨다운.** 안 그러면 한 사람이 30초 서 있을 때 갤러리가
  같은 사진 수십 장으로 도배됩니다.

`detected_at` 은 보내지 않아도 됩니다. `ts` 를 보내면 트리거가 변환하고,
둘 다 없으면 DB의 `default now()` 가 채웁니다.

### 준비된 업로더 모듈 — `integration/supabase_uploader.py`

직접 짜기 번거로우면 이 파일 하나를 컨테이너에 복사해서 쓰면 됩니다.
**쓸지 말지는 자유입니다.** 자체 업로드 코드가 이미 있으면 04_compat.sql 트리거가
형식을 맞춰주므로 안 써도 됩니다.

```python
from supabase_uploader import upload_violation

upload_violation(
    annotated_jpg = boxed_bytes,     # 빨간 박스 그린 JPEG (필수)
    original_jpg  = raw_bytes,       # 원본 (없으면 None)
    detections    = [                # 추론 결과 그대로 넘기면 됨
        {"class": "no_helmet", "confidence": 0.87,
         "box": [140, 60, 230, 160], "violation": True},
    ],
    device_id     = "xiao-esp32s3-01",
)
```

- **설치할 패키지 없음.** 파이썬 표준 라이브러리만 씁니다
  (`requests` / `supabase-py` 불필요 → 컨테이너 이미지를 안 건드림).
- **Storage 업로드 → DB insert 순서**와 **10초 쿨다운**이 안에 들어 있습니다.
- **예외를 밖으로 던지지 않습니다.** Supabase 가 죽어도 `None` 만 돌려주므로
  추론 루프가 멈추지 않습니다.
- 환경변수 `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`(또는 `SUPABASE_KEY`),
  `SUPABASE_BUCKET`, `SUPABASE_TABLE`, `VIOLATION_COOLDOWN_SEC` 를 읽습니다.

동작 확인은 파일을 그냥 실행하면 됩니다. 더미 이미지로 적재 → 쿨다운 → 다른 종류
적재까지 순서대로 찍어줍니다.

```bash
python integration/supabase_uploader.py
```

---

## 6. `violation_type` 라벨 (팀원3)

`best.pt` 클래스 목록이 확정되면 `web/html/app.js` 상단 `TYPE_META` 만 고칩니다.

```js
const TYPE_META = {
  no_helmet: { label: '안전모 미착용', color: '#ff3b57' },
  // ...
};
```

```python
# 팀원3에게 요청할 것 — 이 한 줄이면 됩니다
print(YOLO('best.pt').names)
```

**등록되지 않은 값이 들어와도 라벨과 색이 자동 생성되므로, 몰라도 동작에는 지장이 없습니다.**
한글 라벨을 붙일지 말지의 문제일 뿐입니다.

---

## 7. 주의

| | |
|---|---|
| secret 키 | 웹에 넣으면 DB가 통째로 열립니다. 웹은 publishable(anon) 키만 사용. |
| Storage `public` | URL을 아는 사람은 누구나 봅니다. 데모용으로만 사용. |
| 전부 `http` | 웹을 https로 띄우면 파이의 http MJPEG 스트림이 mixed content로 차단됩니다. |
| 게스트 WiFi | AP 격리가 걸리면 브라우저↔파이 통신이 막힙니다. 폰 핫스팟 권장. |
| 발표 전 | 더미 데이터를 지우세요 — `truncate table public.violations restart identity;` |
