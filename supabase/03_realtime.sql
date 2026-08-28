-- =====================================================================
-- 03_realtime.sql : Realtime 발행 대상에 테이블 등록
--   이걸 안 하면 구독해도 INSERT 이벤트가 오지 않는다.
-- =====================================================================

do $$
begin
  alter publication supabase_realtime add table public.violations;
exception
  when duplicate_object then
    raise notice 'violations 는 이미 등록되어 있음';
end $$;
