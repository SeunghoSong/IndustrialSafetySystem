/* =====================================================================
   config.example.js
   ---------------------------------------------------------------------
   Docker 로 띄우면 이 파일은 필요 없다. (entrypoint 가 .env 값으로
   config.js 를 자동 생성한다.)

   Docker 없이 로컬에서 바로 열어볼 때만 이 파일을
   config.js 로 복사해서 값을 채운다.

       cp config.example.js config.js
   ===================================================================== */

window.APP_CONFIG = {
  // Supabase 대시보드 → Project Settings → API
  SUPABASE_URL:      'https://여기에-프로젝트-ID.supabase.co',
  SUPABASE_ANON_KEY: '여기에-anon-public-키',

  // webserver 의 MJPEG 스트림 (multipart/x-mixed-replace).
  //   Docker/compose 로 띄울 때 : '/api/stream'   (nginx 가 프록시 → CORS 없음)
  //   로컬에서 파이를 직접 볼 때 : 'http://192.168.0.50:3000/stream'
  //                               (이 경우 파이 쪽에 CORS 허용 헤더가 필요하며,
  //                                없으면 자동으로 <img> 직결 모드로 강등된다)
  STREAM_URL: 'http://192.168.0.50:3000/stream',
};
