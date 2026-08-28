# =====================================================================
# 관제 웹 대시보드
#   빌드 단계가 없는 정적 페이지 + nginx.
#   라즈베리파이(ARM64)에서도 그대로 빌드된다. node_modules 없음.
# =====================================================================
FROM nginx:1.27-alpine

# 정적 파일
COPY html/ /usr/share/nginx/html/

# 로컬 개발용 config 는 이미지에 넣지 않는다 (entrypoint 가 생성)
RUN rm -f /usr/share/nginx/html/config.js \
          /usr/share/nginx/html/config.example.js

# nginx 설정 템플릿 + 기동 스크립트
COPY nginx.conf           /etc/nginx/site.conf.template
COPY docker-entrypoint.sh /docker-entrypoint-web.sh

# 윈도우에서 편집했을 때 섞여 들어오는 CRLF 제거 (안 하면 exec 오류)
RUN sed -i 's/\r$//' /docker-entrypoint-web.sh \
 && chmod +x /docker-entrypoint-web.sh

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -qO- http://localhost/ >/dev/null 2>&1 || exit 1

ENTRYPOINT ["/docker-entrypoint-web.sh"]
