#!/bin/sh
# =====================================================================
# 컨테이너 기동 시
#   1) 환경변수 → /usr/share/nginx/html/config.js 생성
#   2) nginx.conf 템플릿의 자리표시자 치환
#   3) nginx 실행
#
# 이렇게 하면 이미지를 다시 빌드하지 않고 .env 만 고쳐서 재시작하면 된다.
# =====================================================================
set -e

: "${SUPABASE_URL:=}"
: "${SUPABASE_ANON_KEY:=}"
: "${LIVE_IMAGE_URL:=/api/latest.jpg}"
: "${RECEIVER_UPSTREAM:=http://receiver-api:8000}"
: "${NGINX_RESOLVER:=127.0.0.11}"

echo "[entrypoint] SUPABASE_URL      = ${SUPABASE_URL:-(비어있음)}"
echo "[entrypoint] SUPABASE_ANON_KEY = $( [ -n "$SUPABASE_ANON_KEY" ] && echo '설정됨' || echo '(비어있음)' )"
echo "[entrypoint] LIVE_IMAGE_URL    = ${LIVE_IMAGE_URL}"
echo "[entrypoint] RECEIVER_UPSTREAM = ${RECEIVER_UPSTREAM}"

if [ -z "$SUPABASE_URL" ] || [ -z "$SUPABASE_ANON_KEY" ]; then
  echo "[entrypoint] 경고: Supabase 값이 비어 있습니다. .env 를 확인하세요."
  echo "[entrypoint]       (웹은 뜨지만 갤러리가 비어 있게 됩니다)"
fi

# ---------------------------------------------------------------- config.js
cat > /usr/share/nginx/html/config.js <<EOF
/* 컨테이너 기동 시 자동 생성됨 - 직접 수정하지 말 것 */
window.APP_CONFIG = {
  SUPABASE_URL:      "${SUPABASE_URL}",
  SUPABASE_ANON_KEY: "${SUPABASE_ANON_KEY}",
  LIVE_IMAGE_URL:    "${LIVE_IMAGE_URL}"
};
EOF

# ---------------------------------------------------------------- nginx 설정
sed -e "s|__RESOLVER__|${NGINX_RESOLVER}|g" \
    -e "s|__UPSTREAM__|${RECEIVER_UPSTREAM}|g" \
    /etc/nginx/site.conf.template > /etc/nginx/conf.d/default.conf

nginx -t

echo "[entrypoint] nginx 시작"
exec nginx -g 'daemon off;'
