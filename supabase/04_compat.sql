-- =====================================================================
-- 04_compat.sql : 팀원2 webserver 의 insert 형식을 그대로 받기 위한 호환 계층
-- 실행 위치     : Supabase 대시보드 → SQL Editor
-- 실행 시점     : 01~03 이후. 여러 번 실행해도 안전(idempotent).
-- ---------------------------------------------------------------------
-- 배경
--   webserver 는 이 형태로 insert 한다:
--     { file, device, ts(epoch float), detections[], image_url }
--   대시보드는 이 컬럼을 읽는다:
--     { detected_at, device_id, violation_type, confidence, bbox, ... }
--
--   양쪽 코드를 고치는 대신, 테이블을 두 형식의 상위집합으로 만들고
--   BEFORE INSERT 트리거가 webserver 형식 → 대시보드 형식으로 채운다.
--   결과적으로 webserver 도 대시보드도 코드 수정이 필요 없다.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1) webserver 가 보내는 컬럼 추가
-- ---------------------------------------------------------------------
alter table public.violations add column if not exists file       text;
alter table public.violations add column if not exists device     text;
alter table public.violations add column if not exists ts         double precision;
alter table public.violations add column if not exists detections jsonb;

-- violation_type 은 트리거가 채우므로 NOT NULL 을 해제한다.
-- (해제하지 않으면 webserver 의 insert 가 통째로 거부된다)
alter table public.violations alter column violation_type drop not null;


-- ---------------------------------------------------------------------
-- 2) 변환 트리거
-- ---------------------------------------------------------------------
create or replace function public.violations_fill()
returns trigger
language plpgsql
as $$
declare
  v_classes text[];
  v_conf    real;
begin
  ------------------------------------------------------------------
  -- ts(epoch) → detected_at
  --   detected_at 은 default now() 가 있어 NULL 이 아니므로,
  --   ts 가 온 경우에만 덮어쓴다.
  ------------------------------------------------------------------
  if new.ts is not null then
    new.detected_at := to_timestamp(new.ts);
  end if;

  ------------------------------------------------------------------
  -- device → device_id
  ------------------------------------------------------------------
  if new.device is not null and new.device <> '' then
    new.device_id := new.device;
  end if;

  ------------------------------------------------------------------
  -- detections[] → violation_type / confidence / bbox
  ------------------------------------------------------------------
  if new.detections is not null
     and jsonb_typeof(new.detections) = 'array' then

    -- violation:true 인 클래스만 뽑아 중복 제거 + 정렬
    --   ["no_helmet"]            → 'no_helmet'
    --   ["no_vest","no_helmet"]  → 'no_helmet_no_vest'
    select array_agg(distinct d->>'class' order by d->>'class')
      into v_classes
      from jsonb_array_elements(new.detections) d
     where coalesce((d->>'violation')::boolean, false);

    -- violation 플래그를 안 쓰는 구현이면 전체 클래스를 사용
    if v_classes is null then
      select array_agg(distinct d->>'class' order by d->>'class')
        into v_classes
        from jsonb_array_elements(new.detections) d;
    end if;

    select max((d->>'confidence')::real)
      into v_conf
      from jsonb_array_elements(new.detections) d
     where coalesce((d->>'violation')::boolean, false);

    if new.violation_type is null and v_classes is not null then
      new.violation_type := array_to_string(v_classes, '_');
    end if;

    if new.confidence is null then
      new.confidence := v_conf;
    end if;

    -- 대시보드 상세보기는 bbox 를 JSON 그대로 표시하므로 원본을 넣어둔다
    if new.bbox is null then
      new.bbox := new.detections;
    end if;
  end if;

  ------------------------------------------------------------------
  -- 그래도 못 정했으면 최소한 NULL 은 막는다
  ------------------------------------------------------------------
  if new.violation_type is null then
    new.violation_type := 'unknown';
  end if;

  return new;
end
$$;

drop trigger if exists trg_violations_fill on public.violations;
create trigger trg_violations_fill
  before insert on public.violations
  for each row execute function public.violations_fill();


-- ---------------------------------------------------------------------
-- 3) 확인용 — webserver 형식으로 넣어보고 대시보드 컬럼이 채워지는지 검사
--    (주석을 풀고 실행 → 결과 확인 → 마지막 delete 로 정리)
-- ---------------------------------------------------------------------
-- insert into public.violations (file, device, ts, detections, image_url)
-- values (
--   '1756350000_ab12cd34.jpg',
--   '192.168.0.10',
--   extract(epoch from now()),
--   '[{"class":"no_helmet","confidence":0.87,"box":[140,60,230,160],"violation":true},
--     {"class":"no_vest",  "confidence":0.71,"box":[120,160,260,400],"violation":true},
--     {"class":"person",   "confidence":0.99,"box":[110,50,270,440],"violation":false}]',
--   'https://picsum.photos/seed/compat/640/480'
-- );
--
-- select id, detected_at, device_id, violation_type, confidence,
--        jsonb_array_length(bbox) as bbox_n
--   from public.violations order by id desc limit 1;
--   -- 기대값: violation_type = 'no_helmet_no_vest', confidence = 0.87, bbox_n = 3
--
-- delete from public.violations where file = '1756350000_ab12cd34.jpg';
