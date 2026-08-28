-- =====================================================================
-- 02_rls.sql : 행 수준 보안(RLS)
--   웹(anon)  = 읽기만
--   추론(service_role) = RLS 자체를 우회하므로 insert 정책 불필요
-- =====================================================================

alter table public.violations enable row level security;

-- 웹 대시보드용 읽기 권한.
-- ★ 이 정책이 없으면 Realtime 구독이 "에러 없이 조용히" 아무것도 안 받는다.
drop policy if exists "anon can read violations" on public.violations;
create policy "anon can read violations"
  on public.violations
  for select
  to anon
  using (true);

-- 웹에서 쓰기는 막아둔다 (insert/update/delete 정책을 만들지 않으면 자동 차단)
