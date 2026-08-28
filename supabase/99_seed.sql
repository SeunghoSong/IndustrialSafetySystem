-- =====================================================================
-- 99_seed.sql : 더미 데이터
--   팀원3 컨테이너가 완성되기 전에 UI 를 100% 만들기 위한 것.
--   대시보드를 띄워둔 상태에서 맨 아래 "실시간 테스트" 블록을 실행하면
--   화면에 카드가 즉시 튀어나와야 정상이다.
-- =====================================================================

insert into public.violations
  (detected_at, violation_type, confidence, bbox, image_url, annotated_url)
values
  (now() - interval '2 minutes',  'no_helmet',
   0.93, '[{"cls":"head","conf":0.93,"x":140,"y":60,"w":90,"h":100}]',
   'https://picsum.photos/seed/v1/640/480', 'https://picsum.photos/seed/v1a/640/480'),

  (now() - interval '18 minutes', 'no_vest',
   0.81, '[{"cls":"person","conf":0.81,"x":200,"y":90,"w":150,"h":300}]',
   'https://picsum.photos/seed/v2/640/480', 'https://picsum.photos/seed/v2a/640/480'),

  (now() - interval '1 hour',     'no_helmet_no_vest',
   0.88, '[{"cls":"head","conf":0.88,"x":150,"y":50,"w":85,"h":95}]',
   'https://picsum.photos/seed/v3/640/480', 'https://picsum.photos/seed/v3a/640/480'),

  (now() - interval '5 hours',    'no_helmet',
   0.76, null,
   'https://picsum.photos/seed/v4/640/480', 'https://picsum.photos/seed/v4a/640/480'),

  (now() - interval '2 days',     'no_vest',
   0.69, null,
   'https://picsum.photos/seed/v5/640/480', 'https://picsum.photos/seed/v5a/640/480');


-- ---------------------------------------------------------------------
-- 실시간 테스트 : 대시보드 열어두고 아래 한 줄만 따로 Run
-- ---------------------------------------------------------------------
-- insert into public.violations (violation_type, confidence, image_url, annotated_url)
-- values ('no_helmet', 0.97,
--         'https://picsum.photos/seed/live/640/480',
--         'https://picsum.photos/seed/live/640/480');


-- 전체 초기화가 필요하면:
-- truncate table public.violations restart identity;
