"""
supabase_uploader.py
=====================================================================
위반 사진을 Supabase Storage 에 올리고 violations 테이블에 기록하는 모듈.

  담당: 팀원1(웹/DB) 이 작성 → 업로드를 실제로 수행하는 컨테이너에 얹어서 사용.
        inference 든 webserver 든, 이미지 바이트와 검출 결과를 들고 있는
        쪽에서 호출하면 된다.

  쓸지 말지는 자유. 이미 자체 업로드 코드가 있으면 안 써도 되고,
  그 경우 supabase/04_compat.sql 트리거가 형식을 맞춰준다.

---------------------------------------------------------------------
설치할 것: 없음. 파이썬 표준 라이브러리만 사용한다.
           (requests / supabase-py 불필요 → 컨테이너 이미지 안 건드림)

환경변수:
  SUPABASE_URL                프로젝트 URL
  SUPABASE_SERVICE_ROLE_KEY   secret 키 (SUPABASE_KEY 라는 이름도 인식)
  SUPABASE_BUCKET             기본 violation-images
  SUPABASE_TABLE              기본 violations
  VIOLATION_COOLDOWN_SEC      기본 10. 같은 위반 종류의 중복 적재를 막는다.

사용법:
  from supabase_uploader import upload_violation

  upload_violation(
      annotated_jpg = boxed_bytes,      # 빨간 박스 그린 JPEG (필수)
      original_jpg  = raw_bytes,        # 원본 JPEG (없으면 None)
      detections    = [                 # 추론 결과 그대로
          {"class": "no_helmet", "confidence": 0.87,
           "box": [140, 60, 230, 160], "violation": True},
      ],
      device_id     = "xiao-esp32s3-01",
  )

반환값:
  성공 → insert 된 행(dict)
  쿨다운으로 건너뜀 → None
  실패 → None  (예외를 밖으로 던지지 않는다. 추론 루프가 멈추면 안 되므로)
=====================================================================
"""

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

# ---------------------------------------------------------------- 설정

SUPABASE_URL = (os.environ.get("SUPABASE_URL") or "").rstrip("/")
SUPABASE_KEY = (
    os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    or os.environ.get("SUPABASE_KEY")
    or ""
)
BUCKET   = os.environ.get("SUPABASE_BUCKET", "violation-images")
TABLE    = os.environ.get("SUPABASE_TABLE", "violations")
COOLDOWN = float(os.environ.get("VIOLATION_COOLDOWN_SEC", "10"))

_TIMEOUT = 10          # 초. 네트워크가 느려도 추론 루프를 오래 잡지 않는다.
_last_sent = {}        # violation_type -> 마지막 전송 시각


# ---------------------------------------------------------------- 내부 유틸

def _request(method, path, body, content_type):
    """Supabase REST/Storage 호출. 실패하면 예외 대신 None 을 돌려준다."""
    req = urllib.request.Request(
        f"{SUPABASE_URL}{path}",
        data=body,
        method=method,
        headers={
            "apikey": SUPABASE_KEY,
            "Authorization": f"Bearer {SUPABASE_KEY}",
            "Content-Type": content_type,
            # insert 결과를 그대로 돌려받는다 (id 확인용)
            "Prefer": "return=representation",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as res:
            raw = res.read()
            return json.loads(raw) if raw else True
    except urllib.error.HTTPError as e:
        print(f"[uploader] HTTP {e.code} {path} :: {e.read()[:200]!r}", flush=True)
    except Exception as e:                                    # noqa: BLE001
        print(f"[uploader] 실패 {path} :: {e}", flush=True)
    return None


def _put_object(path, jpeg_bytes):
    """Storage 에 JPEG 하나를 올리고 공개 URL 을 돌려준다."""
    ok = _request("POST", f"/storage/v1/object/{BUCKET}/{path}",
                  jpeg_bytes, "image/jpeg")
    if ok is None:
        return None
    return f"{SUPABASE_URL}/storage/v1/object/public/{BUCKET}/{path}"


def _violation_type(detections):
    """
    detections 에서 위반 종류 문자열을 만든다.
      [no_helmet]           -> 'no_helmet'
      [no_vest, no_helmet]  -> 'no_helmet_no_vest'   (정렬해서 결합)
    04_compat.sql 트리거와 같은 규칙이라 어느 경로로 넣어도 값이 일치한다.
    """
    names = sorted({
        d.get("class") for d in detections
        if d.get("violation") and d.get("class")
    })
    if not names:                     # violation 플래그를 안 쓰는 구현 대비
        names = sorted({d.get("class") for d in detections if d.get("class")})
    return "_".join(names) if names else "unknown"


def _max_conf(detections):
    confs = [
        float(d["confidence"]) for d in detections
        if d.get("violation") and d.get("confidence") is not None
    ]
    if not confs:
        confs = [float(d["confidence"]) for d in detections
                 if d.get("confidence") is not None]
    return max(confs) if confs else None


# ---------------------------------------------------------------- 공개 함수

def upload_violation(annotated_jpg, original_jpg=None,
                     detections=None, device_id="xiao-esp32s3-01"):
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("[uploader] SUPABASE_URL / KEY 가 비어 있어 업로드를 건너뜁니다.",
              flush=True)
        return None

    detections = detections or []
    vtype = _violation_type(detections)

    # ---------------- 쿨다운 : 같은 사람이 계속 서 있어도 갤러리가 안 도배되도록
    now = time.time()
    if now - _last_sent.get(vtype, 0) < COOLDOWN:
        return None
    _last_sent[vtype] = now

    # ---------------- 1) Storage 업로드가 먼저다.
    #    순서가 반대면 Realtime 이 카드를 먼저 띄우는데 이미지가 없어서 깨져 보인다.
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d/%H%M%S_%f")
    base  = f"{stamp}_{vtype}"

    annotated_url = _put_object(f"{base}_annotated.jpg", annotated_jpg)
    if annotated_url is None:
        _last_sent.pop(vtype, None)          # 실패했으니 쿨다운을 되돌린다
        return None

    original_url = None
    if original_jpg:
        original_url = _put_object(f"{base}_original.jpg", original_jpg)

    # ---------------- 2) 업로드가 끝난 뒤에 DB insert
    row = {
        "device_id":      device_id,
        "violation_type": vtype,
        "confidence":     _max_conf(detections),
        "bbox":           detections,
        # 원본이 없으면 박스 그린 이미지를 원본 자리에도 쓴다 (image_url 은 NOT NULL)
        "image_url":      original_url or annotated_url,
        "annotated_url":  annotated_url,
    }
    result = _request("POST", f"/rest/v1/{TABLE}",
                      json.dumps(row).encode("utf-8"), "application/json")
    if not result:
        return None

    inserted = result[0] if isinstance(result, list) else result
    print(f"[uploader] 적재 완료 id={inserted.get('id')} type={vtype}", flush=True)
    return inserted


# ---------------------------------------------------------------- 단독 실행 테스트
#   python supabase_uploader.py
#   → 더미 이미지 한 장을 실제로 올려보고 결과를 출력한다.
if __name__ == "__main__":
    # 1x1 짜리 최소 JPEG (테스트용)
    tiny = bytes.fromhex(
        "ffd8ffe000104a46494600010100000100010000ffdb004300"
        "ffffffffffffffffffffffffffffffffffffffffffffffffff"
        "ffffffffffffffffffffffffffffffffffffffffffffffffff"
        "ffffffffffffffffffffffffffffffffffffffffffffffffff"
        "ffffffffffffffffffffffffffffffc00011080001000101011100"
        "ffc4001f0000010501010101010100000000000000000102030405060708090a0b"
        "ffda0008010100003f00d2cf20ffd9"
    )
    print("SUPABASE_URL :", SUPABASE_URL or "(비어있음)")
    print("BUCKET       :", BUCKET)
    print("TABLE        :", TABLE)
    print(f"COOLDOWN     : {COOLDOWN}초")

    dets = [{"class": "no_helmet", "confidence": 0.91,
             "box": [10, 10, 50, 50], "violation": True}]

    print("\n[1회차] 적재되어야 정상")
    first = upload_violation(tiny, tiny, dets, "uploader-selftest")
    print("  →", f"id={first['id']}" if first else "None")

    print("\n[2회차] 같은 프로세스에서 즉시 재호출 → 쿨다운으로 None 이어야 정상")
    second = upload_violation(tiny, tiny, dets, "uploader-selftest")
    print("  →", f"id={second['id']} (쿨다운 미작동!)" if second else "None (쿨다운 정상)")

    print("\n[3회차] 다른 위반 종류 → 쿨다운은 종류별이므로 적재되어야 정상")
    other = upload_violation(
        tiny, tiny,
        [{"class": "no_vest", "confidence": 0.7, "box": [1, 2, 3, 4],
          "violation": True}],
        "uploader-selftest",
    )
    print("  →", f"id={other['id']}" if other else "None")

    print("\n※ 쿨다운은 프로세스 메모리 기준이다. 컨테이너가 계속 떠 있는 실제")
    print("   운영에서는 문제없지만, 스크립트를 매번 새로 실행하면 초기화된다.")
