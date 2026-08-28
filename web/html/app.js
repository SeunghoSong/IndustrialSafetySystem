/* =====================================================================
   스마트 산업 안전 관제 - 프론트엔드
   ---------------------------------------------------------------------
   데이터 경로 2개
     1) 위반 기록 : Supabase (초기 select 1회 + 이후 Realtime INSERT 푸시)
     2) 현장 프레임 : 라즈베리파이 receiver-api 의 /latest.jpg 폴링
   설정값은 config.js 의 window.APP_CONFIG 에서 읽는다.
   ===================================================================== */

(() => {
'use strict';

const CFG = window.APP_CONFIG || {};

/* ------------------------------------------------------------------ 상수 */

// best.pt 클래스가 확정되면 여기만 고치면 된다.
// 없는 타입이 들어와도 아래 typeMeta() 가 자동으로 처리하므로 지금 몰라도 무방.
const TYPE_META = {
  no_helmet:          { label: '안전모 미착용',      color: '#f0523f' },
  no_vest:            { label: '안전조끼 미착용',    color: '#f0b429' },
  no_helmet_no_vest:  { label: '안전모+조끼 미착용', color: '#e0349b' },
};

const PAGE_SIZE   = 200;   // 초기에 불러올 최근 기록 수
const LIVE_PERIOD = 1000;  // 현장 프레임 폴링 주기(ms)
const STALE_AFTER = 10;    // 이 시간(초) 넘게 갱신 없으면 "정지" 표시

/* ------------------------------------------------------------------ 상태 */

const state = {
  rows: [],            // 위반 기록 (최신순)
  filterType: 'all',
  todayOnly: false,
  soundOn: false,
  audioCtx: null,
  dbError: false,      // 초기 조회 실패 여부 (표시등이 초록으로 덮이지 않게)
  lastFrameAt: 0,      // 마지막으로 "새 프레임"을 받은 시각
  lastFrameSig: null,  // 프레임 변경 감지용 시그니처
  liveObjectUrl: null,
  liveMode: 'fetch',   // fetch 실패가 반복되면 'img' 로 자동 전환
  liveFailCount: 0,
};

/* ------------------------------------------------------------------ DOM */

const $ = (id) => document.getElementById(id);
const el = {
  pillDb:      $('pillDb'),
  pillEdge:    $('pillEdge'),
  soundToggle: $('soundToggle'),

  liveImg:     $('liveImg'),
  livePh:      $('livePlaceholder'),
  phDesc:      $('phDesc'),
  liveAge:     $('liveAge'),

  statToday:   $('statToday'),
  statTotal:   $('statTotal'),
  breakdown:   $('typeBreakdown'),

  chips:       $('typeChips'),
  todayOnly:   $('todayOnly'),
  grid:        $('grid'),
  empty:       $('empty'),
  count:       $('galleryCount'),

  lightbox:    $('lightbox'),
  lbImg:       $('lbImg'),
  lbType:      $('lbType'),
  lbDl:        $('lbDl'),
  lbBbox:      $('lbBbox'),
  lbSwitch:    $('lbSwitch'),

  flash:       $('flash'),
};

/* ------------------------------------------------------------------ 유틸 */

function setPill(node, stateName, text) {
  node.dataset.state = stateName;
  if (text) node.querySelector('span').textContent = text;
}

// 등록되지 않은 violation_type 도 안정적인 색을 갖도록 문자열 해시로 색 생성
function typeMeta(type) {
  if (TYPE_META[type]) return TYPE_META[type];
  let h = 0;
  for (let i = 0; i < type.length; i++) h = (h * 31 + type.charCodeAt(i)) % 360;
  return { label: type, color: `hsl(${h} 62% 58%)` };
}

function fmtAbs(iso) {
  const d = new Date(iso);
  const p = (n) => String(n).padStart(2, '0');
  return `${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

function fmtRel(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60)    return '방금';
  if (s < 3600)  return `${Math.floor(s / 60)}분 전`;
  if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
  return `${Math.floor(s / 86400)}일 전`;
}

function isToday(iso) {
  const d = new Date(iso), n = new Date();
  return d.getFullYear() === n.getFullYear()
      && d.getMonth()    === n.getMonth()
      && d.getDate()     === n.getDate();
}

// 이미지가 아직 안 올라왔을 때를 대비 (업로드보다 insert 가 먼저인 경우)
function imgFallback(img) {
  img.onerror = () => {
    img.onerror = null;
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="240">
         <rect width="100%" height="100%" fill="#08111b"/>
         <text x="50%" y="50%" fill="#6b8399" font-family="sans-serif"
               font-size="13" text-anchor="middle">이미지 없음</text>
       </svg>`);
  };
}

/* ------------------------------------------------------------------ 데모 모드
   URL 에 ?demo=1 을 붙이면 Supabase 없이 샘플 데이터로 화면을 볼 수 있다.
   - 인터넷/Supabase 가 죽었을 때의 발표 백업
   - UI 수정할 때 DB 없이 확인
   데모 모드에서 d 키를 누르면 새 위반이 들어온 것처럼 동작한다.
   ------------------------------------------------------------------------- */

const DEMO_TYPES = ['no_helmet', 'no_vest', 'no_helmet_no_vest'];

function demoRow(i, minutesAgo) {
  return {
    id: 9000 + i,
    detected_at: new Date(Date.now() - minutesAgo * 60000).toISOString(),
    device_id: 'xiao-esp32s3-01',
    violation_type: DEMO_TYPES[i % DEMO_TYPES.length],
    confidence: 0.62 + ((i * 7) % 35) / 100,
    bbox: [{ cls: 'head', conf: 0.9, x: 120 + i * 5, y: 55, w: 88, h: 96 }],
    image_url: `https://picsum.photos/seed/demo${i}/640/480`,
    annotated_url: `https://picsum.photos/seed/demo${i}a/640/480`,
  };
}

function startDemo() {
  setPill(el.pillDb, 'ok', '데모 모드');
  state.rows = [0, 1, 2, 3, 4, 5].map((i) => demoRow(i, [1, 12, 40, 180, 600, 1900][i]));
  renderAll();

  let n = 100;
  document.addEventListener('keydown', (e) => {
    if (e.key === 'd' && el.lightbox.hidden) onNewViolation(demoRow(n++, 0));
  });
  console.info('[demo] 샘플 데이터 로드됨. d 키로 새 위반 추가.');
}

/* ------------------------------------------------------------------ Supabase */

let sb = null;

function initSupabase() {
  if (!CFG.SUPABASE_URL || !CFG.SUPABASE_ANON_KEY ||
      CFG.SUPABASE_URL.includes('여기에')) {
    setPill(el.pillDb, 'err', 'Supabase 미설정');
    showEmpty('config.js 에 SUPABASE_URL / SUPABASE_ANON_KEY 를 넣어주세요');
    return false;
  }
  sb = window.supabase.createClient(CFG.SUPABASE_URL, CFG.SUPABASE_ANON_KEY, {
    realtime: { params: { eventsPerSecond: 10 } },
  });
  return true;
}

async function loadInitial() {
  // Realtime 은 "구독한 시점 이후의 변경분"만 준다. 기존 기록은 여기서 직접 가져온다.
  const { data, error } = await sb
    .from('violations')
    .select('*')
    .order('detected_at', { ascending: false })
    .limit(PAGE_SIZE);

  if (error) {
    console.error('[violations] 조회 실패:', error);
    state.dbError = true;
    setPill(el.pillDb, 'err', 'DB 오류');
    // 테이블이 없을 때가 가장 흔하다. 다음에 뭘 해야 하는지 화면에 알려준다.
    showEmpty(
      error.message.includes('violations')
        ? 'violations 테이블이 없습니다. supabase/01~03 SQL 을 실행하세요.'
        : `조회 실패: ${error.message}`
    );
    return;
  }

  state.rows = data || [];
  renderAll();
}

function subscribeRealtime() {
  sb.channel('violations-feed')
    .on('postgres_changes',
        { event: 'INSERT', schema: 'public', table: 'violations' },
        (payload) => onNewViolation(payload.new))
    .subscribe((status) => {
      // DB 조회가 실패한 상태라면 채널이 붙었어도 초록불로 바꾸지 않는다
      if (status === 'SUBSCRIBED' && !state.dbError) setPill(el.pillDb, 'ok', 'Supabase 실시간');
      if (status === 'CHANNEL_ERROR') setPill(el.pillDb, 'err', 'Supabase 오류');
      if (status === 'TIMED_OUT')   setPill(el.pillDb, 'wait', 'Supabase 재연결');
    });
}

function onNewViolation(row) {
  if (state.rows.some((r) => r.id === row.id)) return;   // 중복 방지
  state.rows.unshift(row);
  renderAll(row.id);
  el.flash.classList.remove('on');
  void el.flash.offsetWidth;          // 애니메이션 재시작
  el.flash.classList.add('on');
  beep();
}

/* ------------------------------------------------------------------ 렌더 */

function visibleRows() {
  return state.rows.filter((r) => {
    if (state.filterType !== 'all' && r.violation_type !== state.filterType) return false;
    if (state.todayOnly && !isToday(r.detected_at)) return false;
    return true;
  });
}

function renderAll(highlightId) {
  renderChips();
  renderStats();
  renderGrid(highlightId);
}

function renderChips() {
  const types = [...new Set(state.rows.map((r) => r.violation_type))].sort();
  if (state.filterType !== 'all' && !types.includes(state.filterType)) state.filterType = 'all';

  const mk = (value, label) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'chip' + (state.filterType === value ? ' on' : '');
    b.textContent = label;
    b.onclick = () => { state.filterType = value; renderAll(); };
    return b;
  };

  el.chips.replaceChildren(
    mk('all', `전체 ${state.rows.length}`),
    ...types.map((t) => mk(t, typeMeta(t).label))
  );
}

function renderStats() {
  el.statTotal.textContent = state.rows.length;
  el.statToday.textContent = state.rows.filter((r) => isToday(r.detected_at)).length;

  const counts = {};
  for (const r of state.rows) counts[r.violation_type] = (counts[r.violation_type] || 0) + 1;

  el.breakdown.replaceChildren(...Object.entries(counts)
    .sort((a, b) => b[1] - a[1])
    .map(([type, n]) => {
      const m = typeMeta(type);
      const li = document.createElement('li');
      li.innerHTML =
        `<span class="dot" style="background:${m.color}"></span>` +
        `<span class="name"></span><span class="cnt">${n}</span>`;
      li.querySelector('.name').textContent = m.label;
      return li;
    }));
}

function renderGrid(highlightId) {
  const rows = visibleRows();
  el.count.textContent = `${rows.length}건`;

  if (!rows.length) {
    el.grid.replaceChildren();
    showEmpty();
    return;
  }
  el.empty.hidden = true;

  el.grid.replaceChildren(...rows.map((r, i) => card(r, r.id === highlightId, i)));
}

// 화면 위쪽 카드와 새로 들어온 카드는 lazy 로 두지 않는다.
// 브라우저가 백그라운드 탭이거나 창이 가려져 있으면 lazy 이미지는
// 로드 자체가 지연되어, 발표 중에 빈 카드로 보일 수 있다.
const EAGER_COUNT = 8;

function card(row, isNew, idx = 0) {
  const m = typeMeta(row.violation_type);

  const div = document.createElement('div');
  div.className = 'vcard' + (isNew ? ' is-new' : '');
  div.innerHTML = `
    <div class="vcard-img">
      <img loading="${isNew || idx < EAGER_COUNT ? 'eager' : 'lazy'}"
           decoding="async" alt="">
      ${row.confidence != null
        ? `<span class="conf">${(row.confidence * 100).toFixed(0)}%</span>` : ''}
    </div>
    <div class="vcard-body">
      <span class="type-badge"></span>
      <p class="vcard-time"></p>
    </div>`;

  const img = div.querySelector('img');
  imgFallback(img);
  img.src = row.annotated_url || row.image_url;

  const badge = div.querySelector('.type-badge');
  badge.textContent = m.label;
  badge.style.background = m.color + '26';
  badge.style.color = m.color;
  badge.style.boxShadow = `inset 0 0 0 1px ${m.color}55`;

  div.querySelector('.vcard-time').textContent =
    `${fmtAbs(row.detected_at)}  ·  ${fmtRel(row.detected_at)}`;

  div.onclick = () => openLightbox(row);
  if (isNew) setTimeout(() => div.classList.remove('is-new'), 3000);
  return div;
}

function showEmpty(msg) {
  el.empty.hidden = false;
  if (msg) el.empty.querySelector('.empty-desc').textContent = msg;
}

/* ------------------------------------------------------------------ 상세 보기 */

let lbRow = null;

function openLightbox(row) {
  lbRow = row;
  const m = typeMeta(row.violation_type);

  el.lbType.textContent = m.label;
  el.lbType.style.background = m.color + '26';
  el.lbType.style.color = m.color;
  el.lbType.style.boxShadow = `inset 0 0 0 1px ${m.color}55`;

  const dl = [
    ['감지 시각', fmtAbs(row.detected_at)],
    ['경과',      fmtRel(row.detected_at)],
    ['장치',      row.device_id || '-'],
    ['신뢰도',    row.confidence != null ? `${(row.confidence * 100).toFixed(1)}%` : '-'],
    ['ID',        `#${row.id}`],
  ];
  el.lbDl.replaceChildren(...dl.flatMap(([k, v]) => {
    const dt = document.createElement('dt'); dt.textContent = k;
    const dd = document.createElement('dd'); dd.textContent = v;
    return [dt, dd];
  }));

  el.lbBbox.textContent = row.bbox
    ? JSON.stringify(row.bbox, null, 2)
    : '바운딩 박스 데이터 없음';

  setLbSource(row.annotated_url ? 'annotated' : 'original');
  el.lightbox.hidden = false;
  document.body.style.overflow = 'hidden';
}

function setLbSource(which) {
  if (!lbRow) return;
  const url = which === 'original'
    ? lbRow.image_url
    : (lbRow.annotated_url || lbRow.image_url);
  imgFallback(el.lbImg);
  el.lbImg.src = url;
  el.lbSwitch.querySelectorAll('button').forEach((b) =>
    b.classList.toggle('on', b.dataset.src === which));
}

function closeLightbox() {
  el.lightbox.hidden = true;
  document.body.style.overflow = '';
  lbRow = null;
}

/* ------------------------------------------------------------------ 현장 프레임 */

async function pollFrame() {
  const url = CFG.LIVE_IMAGE_URL;
  if (!url) { setPill(el.pillEdge, 'err', '엣지 URL 미설정'); return; }

  if (state.liveMode === 'img') { pollFrameViaImg(url); return; }

  try {
    const res = await fetch(`${url}?t=${Date.now()}`, { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);

    const blob = await res.blob();
    if (!blob.size) throw new Error('빈 응답');

    // 같은 프레임이 계속 내려올 수 있으므로 변경 여부를 판별한다.
    const sig = res.headers.get('Last-Modified') || `${blob.size}`;
    if (sig !== state.lastFrameSig) {
      state.lastFrameSig = sig;
      state.lastFrameAt  = Date.now();
      if (state.liveObjectUrl) URL.revokeObjectURL(state.liveObjectUrl);
      state.liveObjectUrl = URL.createObjectURL(blob);
      el.liveImg.src = state.liveObjectUrl;
      el.liveImg.hidden = false;
      el.livePh.hidden  = true;
    }
    state.liveFailCount = 0;
    setPill(el.pillEdge, 'ok', '엣지 수신');

  } catch (e) {
    state.liveFailCount++;
    // CORS 등으로 fetch 가 계속 막히면 <img> 방식으로 전환 (수신 시각 판별은 포기)
    if (state.liveFailCount === 5 && !url.startsWith('/')) state.liveMode = 'img';
    setPill(el.pillEdge, 'wait', '엣지 대기');
    el.phDesc.textContent = '게이트웨이 응답 없음 - 파이 컨테이너 확인';
  }
}

function pollFrameViaImg(url) {
  const probe = new Image();
  probe.onload = () => {
    state.lastFrameAt = Date.now();
    el.liveImg.src = probe.src;
    el.liveImg.hidden = false;
    el.livePh.hidden  = true;
    setPill(el.pillEdge, 'ok', '엣지 수신');
  };
  probe.onerror = () => setPill(el.pillEdge, 'wait', '엣지 대기');
  probe.src = `${url}?t=${Date.now()}`;
}

function tickAge() {
  if (!state.lastFrameAt) { el.liveAge.textContent = '대기 중'; return; }
  const s = Math.floor((Date.now() - state.lastFrameAt) / 1000);
  el.liveAge.textContent = s < 2 ? '수신 중' : `${s}초 전 수신`;
  el.liveAge.dataset.state = s > STALE_AFTER ? 'stale' : 'live';
}

/* ------------------------------------------------------------------ 알림음 */

function beep() {
  if (!state.soundOn || !state.audioCtx) return;
  const ctx = state.audioCtx;
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = 'sine';
  osc.frequency.setValueAtTime(880, ctx.currentTime);
  osc.frequency.setValueAtTime(660, ctx.currentTime + 0.09);
  gain.gain.setValueAtTime(0.001, ctx.currentTime);
  gain.gain.exponentialRampToValueAtTime(0.2, ctx.currentTime + 0.02);
  gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
  osc.connect(gain).connect(ctx.destination);
  osc.start();
  osc.stop(ctx.currentTime + 0.26);
}

/* ------------------------------------------------------------------ 시작 */

function wireEvents() {
  el.todayOnly.onchange = (e) => { state.todayOnly = e.target.checked; renderAll(); };

  el.soundToggle.onclick = () => {
    state.soundOn = !state.soundOn;
    // 브라우저 자동재생 정책상 사용자 클릭 시점에 AudioContext 를 만든다.
    if (state.soundOn && !state.audioCtx) {
      state.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    }
    state.audioCtx?.resume?.();
    setPill(el.soundToggle, state.soundOn ? 'on' : 'off',
            state.soundOn ? '알림음 켜짐' : '알림음 꺼짐');
    if (state.soundOn) beep();
  };

  el.lbSwitch.querySelectorAll('button')
    .forEach((b) => b.onclick = () => setLbSource(b.dataset.src));

  el.lightbox.querySelectorAll('[data-close]')
    .forEach((n) => n.onclick = closeLightbox);

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !el.lightbox.hidden) closeLightbox();
  });
}

async function main() {
  wireEvents();

  // 현장 프레임은 Supabase 와 무관하게 항상 돌린다.
  pollFrame();
  setInterval(pollFrame, LIVE_PERIOD);
  setInterval(tickAge, 500);

  if (new URLSearchParams(location.search).has('demo')) { startDemo(); return; }

  if (!initSupabase()) return;
  await loadInitial();
  subscribeRealtime();

  // 카드의 "N분 전" 표시 갱신
  setInterval(() => { if (el.lightbox.hidden) renderGrid(); }, 60000);
}

main();

})();
