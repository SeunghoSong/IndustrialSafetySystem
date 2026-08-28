-- =====================================================================
-- 01_schema.sql  : violations 테이블 + Storage 버킷
-- 실행 위치      : Supabase 대시보드 → SQL Editor → 붙여넣고 Run
-- =====================================================================

-- ---------------------------------------------------------------------
-- 위반 기록 테이블
--   사진 "파일"은 Storage 에, 여기에는 그 URL 문자열과 메타데이터만 넣는다.
-- ---------------------------------------------------------------------
create table if not exists public.violations (
  id             bigint generated always as identity primary key,

  -- 파이 시계가 틀어져도 안전하도록 DB 시간을 쓴다.
  -- (엣지에서 보낸 시각을 쓰고 싶으면 captured_at 컬럼을 따로 두고 이건 그대로 둘 것)
  detected_at    timestamptz not null default now(),

  device_id      text        not null default 'xiao-esp32s3-01',

  -- best.pt 클래스 확정 전이라 enum 대신 text.
  -- 예상값: no_helmet | no_vest | no_helmet_no_vest
  violation_type text        not null,

  confidence     real,

  -- 추론 컨테이너가 넘기는 박스 배열
  -- [{"cls":"head","conf":0.91,"x":12,"y":30,"w":80,"h":95}, ...]
  bbox           jsonb,

  image_url      text        not null,   -- 원본 사진
  annotated_url  text,                   -- 빨간 박스 그린 사진 (갤러리에 우선 표시)

  created_at     timestamptz not null default now()
);

create index if not exists violations_detected_at_idx
  on public.violations (detected_at desc);

create index if not exists violations_type_idx
  on public.violations (violation_type);

-- ---------------------------------------------------------------------
-- Storage 버킷 (대시보드에서 클릭으로 만들어도 동일)
--   public = true  →  웹에서 <img src="..."> 한 줄로 표시 가능
-- ---------------------------------------------------------------------
insert into storage.buckets (id, name, public)
values ('violation-images', 'violation-images', true)
on conflict (id) do nothing;

-- 팀원2 webserver 의 SUPABASE_BUCKET 기본값이 'violations' 라서
-- 같은 이름의 버킷도 함께 만들어 둔다. 어느 쪽에 올려도 동작한다.
insert into storage.buckets (id, name, public)
values ('violations', 'violations', true)
on conflict (id) do nothing;
