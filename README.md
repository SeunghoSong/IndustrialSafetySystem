# 스마트 산업 안전 시스템 — 웹 파트

관제 대시보드 + 웹 서버 + Supabase 스키마. **팀원1(웹) 담당 범위만** 들어 있습니다.
다른 팀원의 컨테이너(redis / receiver / inference / webserver)가 하나도 없어도
이 폴더만으로 완전히 동작합니다.

```
safety-dashboard/
├── docker-compose.yml       웹 컨테이너 정의 (+ 팀원2가 붙일 자리 주석)
├── .env.example             → .env 로 복사해서 키 입력
├── supabase/
│   ├── 01_schema.sql        violations 테이블 + Storage 버킷
│   ├── 02_rls.sql           RLS 정책 (anon = 읽기 전용)
│   ├── 03_realtime.sql      Realtime 발행 등록
│   ├── 04_compat.sql        webserver insert 형식 호환 트리거
│   └── 99_seed.sql          더미 데이터 + 실시간 테스트용 insert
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
   | 1 | `supabase/01_schema.sql` | `violations` 테이블, 인덱스, `violation-images` 버킷 |
   | 2 | `supabase/02_rls.sql` | anon 읽기 정책 |
   | 3 | `supabase/03_realtime.sql` | Realtime 발행 등록 |
   | 4 | `supabase/04_compat.sql` | **webserver insert 형식 호환 계층** (팀원2 연동 시 필수) |
   | 5 | `supabase/99_seed.sql` | 더미 데이터 5건 |

3. **Project Settings → API Keys** 에서 값을 복사

   | .env | 신형 키 (2025~) | 구형 키 | 비고 |
   |---|---|---|---|
   | `SUPABASE_URL` | Project URL | 동일 | `https://<ref>.supabase.co` |
   | `SUPABASE_ANON_KEY` | `sb_publishable_...` | `anon` | 브라우저 노출 정상, RLS 적용 |
   | (웹에 넣지 않음) | `sb_secret_...` | `service_role` | **RLS 우회. 팀원3에게만** |

   > secret 키는 채팅·깃허브·문서 어디에도 붙여넣지 마세요.
   > 그 키 하나로 RLS를 전부 우회해 DB를 읽고 쓰고 지울 수 있습니다.

---

## 2. 실행

```bash
cp .env.example .env
```

`.env` 에 위에서 복사한 두 값을 넣고:

```bash
docker compose up --build -d
```

브라우저에서 `http://localhost:8080` (파이에서 띄웠으면 `http://<파이IP>:8080`)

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
주황색 플래시, 알림음까지 Realtime과 완전히 같은 경로를 탑니다.

발표 당일 인터넷이나 Supabase가 죽었을 때의 백업으로도 쓸 수 있습니다.

---

## 3. 동작 확인

**갤러리** — 더미 데이터 5건이 카드로 보이면 DB 연결 정상.
헤더의 `Supabase` 표시등이 초록불이면 Realtime 구독까지 성공.

**Realtime** — 대시보드를 띄워둔 채로 SQL Editor에서 실행:

```sql
insert into public.violations (violation_type, confidence, image_url, annotated_url)
values ('no_helmet', 0.97,
        'https://picsum.photos/seed/live/640/480',
        'https://picsum.photos/seed/live/640/480');
```

새로고침 없이 화면에 카드가 튀어나오고 주황색 플래시가 터지면 성공입니다.

**현장 뷰** — 파이가 없으면 "엣지 게이트웨이 대기 중"이 정상입니다.
`webserver` 가 뜨면 자동으로 스트림이 잡힙니다. 끊기면 1.5초마다 재연결을 시도하고,
복구되면 알아서 다시 붙습니다.

---

## 4. 팀원2 연동 (webserver)

`docker-compose.yml` 의 주석 블록을 참고해 같은 `safety-net` 네트워크에 붙이면 됩니다.
웹이 요구하는 건 **하나뿐**입니다.

```
GET http://webserver:3000/stream
  → Content-Type: multipart/x-mixed-replace; boundary=frame
```

nginx가 `/api/stream` 으로 프록시하므로 **CORS 설정이 필요 없습니다.**
컨테이너 이름이나 포트가 다르면 `.env` 의 `WEBSERVER_UPSTREAM` 만 고치면 됩니다.

`webserver` 가 없어도 웹 컨테이너는 정상 기동합니다
(nginx가 업스트림을 요청 시점에 해석하도록 구성해 둠).

### 이 대시보드가 webserver 의 `/gallery` 를 대체합니다

역할이 이렇게 나뉩니다.

| | 담당 |
|---|---|
| `/stream` (MJPEG), Supabase 업로드 | webserver (팀원2) |
| 위반 갤러리, 통계, 상세보기, 실시간 알림 | **이 대시보드 (web)** |

webserver 쪽 `/gallery` 라우트는 만들 필요 없습니다. 중복입니다.

### nginx 설정에서 건드리면 안 되는 것

`nginx.conf` 의 `/api/stream` 블록에 있는 `proxy_buffering off` 는 **필수**입니다.
MJPEG 는 끝나지 않는 응답이라, 버퍼링을 켜두면 nginx가 응답을 모아뒀다 보내려 해서
화면이 영원히 멈춰 있거나 뭉텅이로 튑니다. `proxy_read_timeout` 도 길게(3600s) 잡혀 있어야
연결이 유지됩니다.

## 5. 팀원3 연동

웹은 팀원3의 코드와 **직접 통신하지 않습니다.** Supabase 테이블이 유일한 접점입니다.
아래 계약만 지키면 웹은 코드 수정 없이 붙습니다.

```python
# 1) Storage 업로드를 먼저 끝내고
url = supabase.storage.from_("violation-images").upload(path, jpeg_bytes)

# 2) 그 다음에 DB insert  ← 순서 중요
supabase.table("violations").insert({
    "violation_type": "no_helmet",     # ★ best.pt 클래스 확정 후 결정
    "confidence":     0.93,
    "bbox":           [{"cls":"head","conf":0.93,"x":140,"y":60,"w":90,"h":100}],
    "image_url":      original_url,     # 원본
    "annotated_url":  annotated_url,    # 빨간 박스 그린 것
}).execute()
```

- **순서를 지켜야 합니다.** insert가 먼저면 Realtime이 즉시 카드를 띄우는데
  이미지가 아직 없어서 깨져 보입니다.
- `detected_at` 은 보내지 마세요. DB의 `default now()` 가 넣습니다.
- **같은 위반은 10초 쿨다운**을 걸어주세요. 안 그러면 한 사람이 30초 서 있을 때
  갤러리가 같은 사진 60장으로 도배됩니다.

### webserver 가 대신 insert 하는 경우

팀원2 의 `webserver` 가 Supabase 업로드를 담당한다면, 그쪽은 자기 형식
`{file, device, ts, detections, image_url}` 그대로 insert 하면 됩니다.
`supabase/04_compat.sql` 의 트리거가 대시보드용 컬럼으로 자동 변환합니다.

| webserver 가 보내는 것 | 트리거가 채우는 것 |
|---|---|
| `ts` (epoch float) | `detected_at` (timestamptz) |
| `device` | `device_id` |
| `detections[]` 의 `violation:true` 클래스 | `violation_type` (정렬·결합, 예 `no_helmet_no_vest`) |
| `detections[]` 의 최대 confidence | `confidence` |
| `detections[]` 전체 | `bbox` |

이미지를 한 장만 올리면 `annotated_url` 이 비고, 대시보드는 `image_url` 로 대체 표시합니다.
그 경우 상세보기의 원본↔검출결과 전환 버튼은 자동으로 숨겨집니다.

### `violation_type` 값이 바뀌면

`web/html/app.js` 상단 `TYPE_META` 만 고치면 됩니다.

```js
const TYPE_META = {
  no_helmet: { label: '안전모 미착용', color: '#f0523f' },
  // ...
};
```

등록되지 않은 값이 들어와도 라벨/색이 자동 생성되므로 **당장 몰라도 됩니다.**

---

## 6. 주의

| | |
|---|---|
| `service_role` 키 | 웹에 넣으면 DB가 통째로 열립니다. `anon` 키만 사용. |
| Storage `public` | URL을 아는 사람은 누구나 봅니다. 데모용으로만 사용. |
| 전부 `http` | 웹을 https로 띄우면 파이의 http 이미지가 mixed content로 차단됩니다. |
| 게스트 WiFi | AP 격리가 걸리면 브라우저↔파이 통신이 막힙니다. 폰 핫스팟 권장. |
