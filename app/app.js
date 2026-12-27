/* 나의 한자 사전 — 검색 · 훈음 · 획순 애니메이션 · 따라 쓰기 */
(() => {
'use strict';

const $ = s => document.querySelector(s);
const NS = 'http://www.w3.org/2000/svg';
const STORE_KEY = 'kanji-pwa-v1';
const INK = '#1d1a16', ACCENT = '#c4442c', HINT = '#eda898';
// 학년은 일본 학교 기준이에요: 초1~초6(교육한자 1,026자), 중·고(나머지 상용한자 1,110자)
const FILTERS = [['all', '전체'], [1, '초1'], [2, '초2'], [3, '초3'], [4, '초4'],
                 [5, '초5'], [6, '초6'], [8, '중·고'], ['star', '★ 완성'], ['wrong', '오답']];
const SPEEDS = [['느리게', 1.7], ['보통', 1], ['빠르게', 0.55]];

/* ---------- 상태 ---------- */
let K = [], byK = new Map(), S = null, strokesReady = null, W = null, wordsReady = null;
const st = loadStore();
let filter = 'all', query = '', results = [], rendered = 0;
let curView = null, homeScroll = 0, homeBuilt = false, navInApp = false;

function loadStore(){
  // wrong: 오답 노트 {한자: {due:'다시 볼 날', ok:연속으로 맞힌 횟수, src:'quiz'|'trace'}}
  // streak: 연속 학습일 {n, last:'마지막으로 세트를 끝낸 날', best}, qlog: {한자: '마지막으로 문제에 나온 날'}
  const base = {stars:{}, recent:[], speed:1, nums:true, outline:true, installDismissed:false,
                wrong:{}, streak:{n:0, last:'', best:0}, qlog:{}};
  try { return Object.assign(base, JSON.parse(localStorage.getItem(STORE_KEY)) || {}); }
  catch { return base; }
}
function save(){ try { localStorage.setItem(STORE_KEY, JSON.stringify(st)); } catch {} }

/* ---------- 도우미 ---------- */
const toHira = s => s.replace(/[\u30a1-\u30f6]/g, c => String.fromCharCode(c.charCodeAt(0) - 0x60));
const kunPlain = r => r.replace(/[.\-]/g, '');
const RE_CJK = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]|[\ud840-\ud87f][\udc00-\udfff]/;
const RE_HANGUL = /[\uac00-\ud7a3\u3131-\u318e]/;
const RE_KANA = /[\u3041-\u30ff]/;
const gradeLabel = g => g <= 6 ? `초등 ${g}학년` : '중·고등';
const starStr = n => n ? '★'.repeat(n) + '☆'.repeat(3 - n) : '';
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const mean = a => a.reduce((s, v) => s + v, 0) / (a.length || 1);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

function mk(tag, attrs, parent){
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}
let toastTimer;
function toast(msg, kind = '', ms = 1500){
  const t = $('#toast');
  t.textContent = msg; t.className = 'toast show ' + kind;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.className = 'toast ' + kind; }, ms);
}

/* ---------- 시작 ---------- */
async function init(){
  try {
    K = await (await fetch('data/kanji.json')).json();
  } catch (e) {
    document.body.innerHTML = '<p style="padding:24px;font-family:sans-serif">데이터를 불러오지 못했어요.<br>' +
      '파일을 직접 열지 말고 웹 서버로 열어 주세요 (README 참고).</p>';
    return;
  }
  K.forEach((x, i) => {
    x.i = i;
    byK.set(x.k, x);
    x._on = x.on.map(toHira);
    x._kun = x.kun.map(kunPlain);
    x._kunStem = x.kun.map(r => r.split('.')[0].replace(/-/g, ''));
    x._hun = x.h ? x.h.slice(0, x.h.lastIndexOf(' ')) : '';
    x._eum = x.h ? x.h.slice(x.h.lastIndexOf(' ') + 1) : '';
    x._en = x.en.map(e => e.toLowerCase());
    // 띄어쓰기 없이 비교하려고 공백을 뺀 훈음도 만들어 둬요 ("근근" → "근 근")
    x._hn = x.h ? x.h.replace(/\s+/g, '') : '';
    x._alln = x.all ? x.all.map(a => a.replace(/\s+/g, '')) : null;
  });
  strokesReady = fetch('data/strokes.json').then(r => r.json()).then(d => { S = d; });
  wordsReady = fetch('data/words.json').then(r => r.json()).then(d => { W = d; }).catch(() => {});

  buildChips();
  bindHome();
  bindDetail();
  bindAbout();
  bindQuiz();
  window.addEventListener('hashchange', route);
  route();

  if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
    // 새 버전(sw.js 의 VERSION 이 바뀜)이 설치되면 한 번 새로고침해서 새 데이터를 바로 보여 줘요.
    // 처음 설치할 때(전에 서비스 워커가 없을 때)는 새로고침하지 않아요.
    const hadController = !!navigator.serviceWorker.controller;
    let reloaded = false;
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (hadController && !reloaded) { reloaded = true; location.reload(); }
    });
    navigator.serviceWorker.register('sw.js').then(r => r.update()).catch(() => {});
  }
  setupInstall();
  // 홈 화면에 설치한 앱이면 열 때 바로 영구 저장을 요청해요 (브라우저가 묻지 않고 허락해 줘요)
  if (matchMedia('(display-mode: standalone)').matches || navigator.standalone) askPersist();
}

/* ---------- 화면 전환 ---------- */
function show(v){
  if (curView === 'home' && v !== 'home') homeScroll = window.scrollY;
  if (v !== 'quiz') restoreBoard();
  if (v !== 'detail') document.title = (v === 'quiz' ? '오늘의 문제 · ' : v === 'about' ? '앱 정보 · ' : '') + '나의 한자 사전';
  ['home', 'detail', 'about', 'quiz'].forEach(id => { $('#' + id).hidden = id !== v; });
  const was = curView; curView = v;
  return was;
}
function route(){
  const h = location.hash;
  if (h.startsWith('#/k/')) {
    const k = decodeURIComponent(h.slice(4));
    if (byK.has(k)) { show('detail'); window.scrollTo(0, 0); openDetail(k); return; }
  }
  stopAll();
  if (h === '#/about') { show('about'); window.scrollTo(0, 0); renderAbout(); return; }
  if (h === '#/quiz') { show('quiz'); window.scrollTo(0, 0); if (!quiz) startQuiz(); else renderQuiz(); return; }
  const was = show('home');
  refreshChips();
  if (!homeBuilt || filter === 'star' || filter === 'wrong') { renderHome(); homeBuilt = true; }
  else { renderRecent(); refreshTileStars(); renderQCard(); }
  if (was && was !== 'home') requestAnimationFrame(() => window.scrollTo(0, homeScroll));
}
function goHome(){
  if (navInApp) history.back();
  else location.hash = '#/';
}
function openKanji(k, replace = false){
  navInApp = true;
  const url = '#/k/' + encodeURIComponent(k);
  if (replace) location.replace(url); else location.hash = url;
}

/* ---------- 홈: 검색 ---------- */
function buildChips(){
  const wrap = $('#chips');
  FILTERS.forEach(([v, label]) => {
    const b = document.createElement('button');
    b.className = 'chip' + (v === filter ? ' on' : '');
    b.textContent = label; b.dataset.v = v;
    b.setAttribute('role', 'tab');
    b.addEventListener('click', () => {
      filter = v === 'all' || v === 'star' || v === 'wrong' ? v : Number(v);
      wrap.querySelectorAll('.chip').forEach(c => c.classList.toggle('on', c === b));
      renderHome(); window.scrollTo(0, 0);
    });
    wrap.appendChild(b);
  });
}

function bindHome(){
  const q = $('#q');
  let t;
  q.addEventListener('input', () => {
    $('#clearQ').hidden = !q.value;
    clearTimeout(t);
    t = setTimeout(() => { query = q.value; renderHome(); window.scrollTo(0, 0); }, 120);
  });
  q.addEventListener('keydown', e => {
    if (e.key === 'Enter') { q.blur(); if (results.length === 1) openKanji(results[0].k); }
  });
  $('#clearQ').addEventListener('click', () => {
    q.value = ''; query = ''; $('#clearQ').hidden = true; renderHome(); q.focus();
  });
  $('#grid').addEventListener('click', e => {
    const b = e.target.closest('.tile'); if (b) openKanji(b.dataset.k);
  });
  $('#qcStart').addEventListener('click', () => {
    if (quiz && quiz.finished) quiz = null;   // 다 푼 세트는 새로 만들고, 풀던 세트는 이어서 풀어요
    navInApp = true; location.hash = '#/quiz';
  });
  $('#recent').addEventListener('click', e => {
    const b = e.target.closest('button'); if (b) openKanji(b.dataset.k);
  });
  const io = new IntersectionObserver(entries => {
    if (!entries[0].isIntersecting) return;
    let guard = 0;
    while (rendered < results.length && guard++ < 10) {
      renderMore();
      if ($('#sentinel').getBoundingClientRect().top > window.innerHeight + 600) break;
    }
  }, {rootMargin: '600px'});
  io.observe($('#sentinel'));
}

function scoreOf(x, q, enRe){
  if (RE_HANGUL.test(q)) {
    const qn = q.replace(/\s+/g, '');
    if (x.h === q || x._hn === qn) return 100;
    // "물"처럼 한 음절이면 훈(물 수)과 음(만물 물)을 같은 순위로 두고, 쉬운 글자부터
    if (x._hun === q || x._eum === q) return 90;
    if (x.ko.includes(q)) return 70;
    if (x.h && (x.h.includes(q) || x._hn.includes(qn))) return 50;
    if (x.all && (x.all.some(a => a.includes(q)) || x._alln.some(a => a.includes(qn)))) return 30;
    if (x.n && x.n.includes(q)) return 10;
    return 0;
  }
  if (RE_KANA.test(q)) {
    const h = toHira(q);
    if (x._on.includes(h) || x._kun.includes(h) || x._kunStem.includes(h)) return 100;
    if (x._on.some(r => r.startsWith(h)) || x._kun.some(r => r.startsWith(h))) return 50;
    return 0;
  }
  if (x._en.includes(q)) return 100;
  if (x._en.some(e => enRe.test(e))) return 60;
  if (x._en.some(e => e.includes(q))) return 30;
  return 0;
}

function computeResults(){
  const raw = query.trim();
  let list;
  if (!raw) list = K;
  else if (RE_CJK.test(raw)) {
    const seen = new Set(); list = [];
    for (const ch of raw) {
      const x = byK.get(ch);
      if (x && !seen.has(ch)) { seen.add(ch); list.push(x); }
    }
  } else {
    const q = RE_KANA.test(raw) ? raw.replace(/\s/g, '') : raw.toLowerCase().replace(/\s+/g, ' ');
    const enRe = new RegExp('\\b' + q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    const scored = [];
    for (const x of K) { const s = scoreOf(x, q, enRe); if (s > 0) scored.push([s, x]); }
    scored.sort((a, b) => b[0] - a[0] || a[1].i - b[1].i);
    list = scored.map(p => p[1]);
  }
  if (filter === 'star') list = list.filter(x => st.stars[x.k]);
  else if (filter === 'wrong') list = list.filter(x => st.wrong[x.k]);
  else if (filter !== 'all') list = list.filter(x => x.g === filter);
  return list;
}

function renderHome(){
  results = computeResults();
  rendered = 0;
  $('#grid').replaceChildren();
  const label = FILTERS.find(f => f[0] === filter)[1];
  $('#count').textContent = query.trim()
    ? `검색 결과 ${results.length}자` + (filter !== 'all' ? ` · ${label}` : '')
    : (filter === 'all' ? `상용한자 ${results.length}자` : `${label} ${results.length}자`);
  $('#empty').hidden = results.length > 0;
  if (!results.length && filter === 'star' && !query.trim())
    $('#empty').innerHTML = '아직 완성한 글자가 없어요.<br><small>글자를 열고 "따라 쓰기"를 끝까지 하면 여기에 모여요.</small>';
  else if (!results.length && filter === 'wrong' && !query.trim())
    $('#empty').innerHTML = '오답 노트가 비어 있어요.<br><small>오늘의 문제에서 틀리거나 따라 쓰기에서 별 1개를 받은 한자가 여기에 모여요.</small>';
  else
    $('#empty').innerHTML = '찾는 한자가 없어요.<br><small>한자, 한국 훈음, 일본어 읽기, 영어 뜻으로 찾을 수 있어요.</small>';
  renderMore();
  renderRecent();
  renderQCard();
}
// "오답" 버튼에 지금 오답 노트에 있는 글자 수를 붙여요
function refreshChips(){
  const n = Object.keys(st.wrong).filter(k => byK.has(k)).length;
  $('#chips .chip[data-v="wrong"]').textContent = n ? `오답 ${n}` : '오답';
}
// 홈 맨 위 카드: 오늘의 문제 + 따라 쓰기 진도 (학년을 고르면 그 학년 기준)
function renderQCard(){
  $('#qCard').hidden = !!query.trim();
  const s = streakNow(), doneToday = st.streak.last === dayStr(), due = dueWrong().length;
  const going = quiz && quiz.qs && !quiz.finished;
  $('#qcStreak').textContent = s ? `🔥 연속 ${s}일` : '';
  $('#qcSub').textContent = going ? `${quiz.qs.filter(q => q.ok !== null).length} / ${quiz.qs.length} 풀었어요`
    : doneToday ? '오늘 완료 ✓' + (due ? ` · 다시 볼 오답 ${due}자` : '')
    : due ? `다시 볼 오답 ${due}자 포함` : '읽기·뜻·한자 고르기 5 + 백지 쓰기 2';
  $('#qcStart').textContent = going ? '이어서 풀기' : doneToday ? '한 세트 더' : '시작하기 · 7문제';
  const list = typeof filter === 'number' ? K.filter(x => x.g === filter) : K;
  const done = list.filter(x => st.stars[x.k]).length;
  $('#progLabel').textContent = `${typeof filter === 'number' ? FILTERS.find(f => f[0] === filter)[1] : '전체'} 따라 쓰기 완성`;
  $('#progNum').textContent = `${done.toLocaleString()} / ${list.length.toLocaleString()}`;
  $('#progFill').style.width = (done ? Math.max(1.5, done / list.length * 100) : 0) + '%';
}
function renderMore(){
  const frag = document.createDocumentFragment();
  const end = Math.min(results.length, rendered + 120);
  for (let i = rendered; i < end; i++) {
    const x = results[i];
    const b = document.createElement('button');
    b.className = 'tile'; b.dataset.k = x.k;
    b.innerHTML = `<span class="st">${starStr(st.stars[x.k])}</span><span class="k" lang="ja">${esc(x.k)}</span><span class="h">${esc(x.h || '')}</span>`;
    frag.appendChild(b);
  }
  rendered = end;
  $('#grid').appendChild(frag);
}
function refreshTileStars(){
  document.querySelectorAll('#grid .tile').forEach(b => {
    b.querySelector('.st').textContent = starStr(st.stars[b.dataset.k]);
  });
}
function renderRecent(){
  const show = !query.trim() && filter === 'all' && st.recent.length > 0;
  $('#recentWrap').hidden = !show;
  if (!show) return;
  const r = $('#recent'); r.replaceChildren();
  st.recent.forEach(k => {
    if (!byK.has(k)) return;
    const b = document.createElement('button');
    b.lang = 'ja'; b.dataset.k = k; b.textContent = k;
    b.setAttribute('aria-label', `${k} ${byK.get(k).h || ''}`);
    r.appendChild(b);
  });
}
function addRecent(k){
  st.recent = [k, ...st.recent.filter(x => x !== k)].slice(0, 16);
  save();
}

/* ---------- 상세 ---------- */
let cur = null, mode = 'watch';
let strokes = [], n = 0, runId = 0;
let shown = 0, playing = false, animIdx = null;
let tk = 0, mistakes = 0, missOnStroke = 0, traceDone = false, drawing = null;

const board = $('#board'), boardWrap = $('#boardWrap'), boardCard = $('#boardCard');
const gOutline = $('#gOutline'), gInk = $('#gInk'), gHint = $('#gHint'), gUser = $('#gUser'), gNums = $('#gNums');

function bindDetail(){
  $('#back').addEventListener('click', goHome);
  $('#modeSeg').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b || b.dataset.mode === mode) return;
    enterMode(b.dataset.mode, false);
  });
  $('#bPlay').addEventListener('click', play);
  $('#bNext').addEventListener('click', next);
  $('#bPrev').addEventListener('click', prev);
  $('#bRestart').addEventListener('click', restart);
  $('#bSpeed').addEventListener('click', () => {
    const i = (SPEEDS.findIndex(s => s[1] === st.speed) + 1) % SPEEDS.length;
    st.speed = SPEEDS[i][1]; save(); updateToggles();
  });
  $('#bNums').addEventListener('click', () => { st.nums = !st.nums; save(); updateToggles(); });
  $('#bOutline').addEventListener('click', () => { st.outline = !st.outline; save(); updateToggles(); });
  $('#bRetry').addEventListener('click', resetTrace);
  $('#bHint').addEventListener('click', () => { if (!traceDone) hint(); });
  $('#pPrev').addEventListener('click', e => { const k = e.currentTarget.dataset.k; if (k) openKanji(k, true); });
  $('#pNext').addEventListener('click', e => { const k = e.currentTarget.dataset.k; if (k) openKanji(k, true); });
  $('#iParts').addEventListener('click', e => {
    const b = e.target.closest('button'); if (b) openKanji(b.dataset.k);
  });
  document.addEventListener('click', e => {
    const r = e.target.closest('.rd, .rd-word'); if (r) speak(r.dataset.say, r);
  });

  board.addEventListener('pointerdown', onDown);
  board.addEventListener('pointermove', onMove);
  board.addEventListener('pointerup', onUp);
  board.addEventListener('pointercancel', onCancel);

  document.addEventListener('keydown', e => {
    if (curView !== 'detail' || e.target.closest('input')) return;
    if (e.key === 'Escape') goHome();
    if (mode !== 'watch') return;
    if (e.key === 'ArrowRight') { e.preventDefault(); next(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); prev(); }
    else if (e.key === ' ' && !e.target.closest('button')) { e.preventDefault(); play(); }
  });
}

function kunHtml(r){
  let lead = '', tail = '';
  if (r.startsWith('-')) { lead = '<span class="tilde">〜</span>'; r = r.slice(1); }
  if (r.endsWith('-')) { tail = '<span class="tilde">〜</span>'; r = r.slice(0, -1); }
  const [stem, oku] = r.split('.');
  return lead + esc(stem) + (oku ? `<span class="oku">${esc(oku)}</span>` : '') + tail;
}

async function openDetail(k){
  const x = byK.get(k);
  cur = x;
  stopAll();
  $('#dKanji').textContent = x.k;
  $('#dHun').textContent = x.h || '';
  setBest(x);
  document.title = `${x.k} ${x.h || ''} · 나의 한자 사전`;

  $('#iHun').textContent = x.h || '훈음 없음';
  $('#iBadge').hidden = !x.p;
  $('#iNote').textContent = x.n || '';
  renderWords(x);
  if (!W) wordsReady.then(() => { if (cur === x && W) renderWords(x); });
  $('#iEn').textContent = x.en.join(', ');
  $('#iKo').textContent = x.ko.join(' · ') || '—';
  const meta = [`${x.s}획`, gradeLabel(x.g)];
  if (x.f) meta.push(`빈도 ${x.f}위`);
  $('#iMeta').innerHTML = meta.map(m => `<span>${esc(m)}</span>`).join('');
  $('#allCard').hidden = !x.all;
  $('#allCard').open = false;
  $('#iAll').textContent = x.all ? x.all.join(' / ') : '';

  const list = results.includes(x) ? results : K;
  const idx = list.indexOf(x);
  setPager($('#pPrev'), list[idx - 1], '‹ ');
  setPager($('#pNext'), list[idx + 1], '', ' ›');

  addRecent(x.k);

  if (!S) {
    ['gOutline', 'gInk', 'gHint', 'gUser', 'gNums'].forEach(id => $('#' + id).replaceChildren());
    $('#msg').textContent = '획순 불러오는 중…';
    $('#partsCard').hidden = true;
    try { await strokesReady; } catch { $('#msg').textContent = '획순을 불러오지 못했어요.'; return; }
    if (cur !== x) return;
  }
  buildBoard(x);
  enterMode(mode, true);
}
/* 읽기와 단어 */
// 누르면 소리가 난다는 걸 알려 주는 작은 스피커 그림
const SPK = '<svg class="spk" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4 4 0 0 1 0 6"/><path d="M18 6.5a7.5 7.5 0 0 1 0 11"/></svg>';
// 마지막 낱말과 스피커를 붙여 둬서, 줄이 바뀌어도 스피커만 혼자 다음 줄로 내려가지 않게 해요
function withSpk(text){
  const i = text.lastIndexOf(' ');
  return esc(text.slice(0, i + 1)) + `<span class="nw">${esc(text.slice(i + 1))}${SPK}</span>`;
}
// 읽기 글자를 한 덩어리로 묶어서, 버튼이 좁아도 글자가 세로로 쪼개지지 않게 해요
function readingHtml(r, t){ return `<span class="rdt">${t === 'o' ? esc(toHira(r)) : kunHtml(r)}</span>`; }
function readingSay(r, t){ return t === 'o' ? toHira(r) : kunPlain(r); }
const RUBY_RE = /\[([^|\]]+)\|([^\]]+)\]|([^\[]+)/g;
function rubyHtml(ruby, k){
  let html = '', say = '';
  for (const m of ruby.matchAll(RUBY_RE)) {
    if (m[3]) { html += esc(m[3]); say += m[3]; continue; }
    html += `<ruby${m[1].includes(k) ? ' class="hl"' : ''}>${esc(m[1])}<rt>${esc(m[2])}</rt></ruby>`;
    say += m[2];
  }
  return {html, say};
}
function wordHtml(w, k){
  const [ruby, ko, en] = w;
  const {html, say} = rubyHtml(ruby, k);
  // 뜻 사이 가운뎃점은 앞뒤로 한 칸씩 띄워서 읽기 쉽게 보여 줘요
  const mean = ko ? `<span class="wk">${withSpk(ko.replace(/\s*·\s*/g, ' · '))}</span>` : `<span class="wk en">${withSpk(en)}</span>`;
  return `<button class="word rd-word" data-say="${esc(say)}"><span class="wj" lang="ja">${html}</span>${mean}</button>`;
}
function renderWords(x){
  const groups = (W && W[x.k]) || [...x.on.map(r => [r, 'o', []]), ...x.kun.map(r => [r, 'k', []])];
  const withW = groups.filter(g => g[2].length), noW = groups.filter(g => !g[2].length);
  let html = '', lastT = null, first = true, anyEn = false;
  for (const [r, t, ws] of withW) {
    const badge = t !== lastT ? `<span class="rb ${t}">${t === 'o' ? '음독' : '훈독'}</span>` : '';
    lastT = t;
    if (ws.some(w => !w[1])) anyEn = true;
    html += `<div class="wrow${first ? ' first' : ''}"><div class="wl">${badge}` +
      `<button class="rd" lang="ja" data-say="${esc(readingSay(r, t))}">${readingHtml(r, t)}${SPK}</button></div>` +
      `<div class="wlist">${ws.map(w => wordHtml(w, x.k)).join('')}</div></div>`;
    first = false;
  }
  if (noW.length) {
    html += `<div class="wother${first ? ' first' : ''}"><span>${withW.length ? '기타 읽기' : (W ? '읽기' : '읽기 (단어 불러오는 중…)')}</span>` +
      noW.map(([r, t]) => `<button class="rd small" lang="ja" data-say="${esc(readingSay(r, t))}" title="${t === 'o' ? '음독' : '훈독'}">${readingHtml(r, t)}${SPK}</button>`).join('') + '</div>';
  }
  $('#iWords').innerHTML = html || '<div class="nowords">읽기 정보가 없어요.</div>';
  $('#wordsFoot').hidden = !anyEn;
}

function setPager(btn, x, pre, post = ''){
  btn.disabled = !x;
  btn.style.visibility = x ? 'visible' : 'hidden';
  if (x) {
    btn.dataset.k = x.k;
    btn.innerHTML = `${pre}<span lang="ja">${esc(x.k)}</span> ${esc(x.h || '')}${post}`;
  }
}

function buildBoard(x){
  [gOutline, gInk, gHint, gUser, gNums].forEach(g => g.replaceChildren());
  const d = S[x.k];
  n = d.d.length;
  strokes = d.d.map((pd, i) => {
    mk('path', {d: pd, class: 'outline'}, gOutline);
    const ink = mk('path', {d: pd, class: 'ink'}, gInk);
    const L = ink.getTotalLength();
    const m = Math.max(4, Math.ceil(L / 1.5));
    const pts = [];
    for (let j = 0; j <= m; j++) { const p = ink.getPointAtLength(L * j / m); pts.push([p.x, p.y]); }
    return {i, ink, L, pts, d: pd};
  });
  d.n.forEach(([x0, y0], i) => {
    if (!strokes[i]) return;
    const g = mk('g', {class: 'num'}, gNums);
    const cx = clamp(x0 + 2.2, 4, 105), cy = clamp(y0 - 2.8, 4, 105);
    mk('circle', {cx, cy, r: 3.4}, g);
    const t = mk('text', {x: cx, y: cy + 0.15, 'font-size': i >= 9 ? 3.5 : 4.3}, g);
    t.textContent = i + 1;
    strokes[i].num = g;
  });
  const parts = d.p.filter(p => p !== x.k);
  $('#partsCard').hidden = parts.length === 0;
  $('#iParts').innerHTML = parts.map(p => byK.has(p)
    ? `<button lang="ja" data-k="${esc(p)}" aria-label="${esc(p)} ${esc(byK.get(p).h || '')}">${esc(p)}</button>`
    : `<span lang="ja">${esc(p)}</span>`).join('');
}

function updateToggles(){
  $('#bSpeed').textContent = '속도: ' + (SPEEDS.find(s => s[1] === st.speed) || SPEEDS[1])[0];
  $('#bNums').classList.toggle('on', st.nums);
  $('#bOutline').classList.toggle('on', st.outline);
  gNums.style.display = mode === 'watch' && st.nums ? '' : 'none';
  // 문제의 백지 쓰기에서는 윤곽을 늘 숨겨요
  gOutline.style.opacity = mode === 'trace' && (quizHook || !st.outline) ? 0 : 1;
}

function enterMode(m, fromOpen){
  mode = m;
  stopAll();
  $('#modeSeg').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.mode === m));
  $('#watchCtl').hidden = $('#watchCtl2').hidden = m !== 'watch';
  $('#traceCtl').hidden = m !== 'trace';
  boardWrap.classList.toggle('tracing', m === 'trace');
  boardWrap.classList.remove('celebrate');
  gUser.replaceChildren(); gHint.replaceChildren();
  updateToggles();
  if (m === 'watch') {
    shown = fromOpen ? 0 : n;
    renderWatch();
    if (fromOpen) { const t = runId; setTimeout(() => { if (t === runId) play(); }, 350); }
  } else {
    resetTrace();
  }
}
function stopAll(){ runId++; playing = false; animIdx = null; drawing = null; }

/* ---------- 그리기 ---------- */
function setDash(path, d, L){
  if (d <= 0.05) { path.style.visibility = 'hidden'; return; }
  path.style.visibility = 'visible';
  path.style.strokeDasharray = `${d} ${L + 20}`;
}
function animate(path, L, color, ms, token){
  return new Promise(res => {
    path.style.transition = 'none';
    path.style.stroke = color;
    const t0 = performance.now();
    const f = t => {
      if (token !== runId) return res(false);
      const p = Math.min(1, (t - t0) / ms);
      const e = p < .5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
      setDash(path, e * L, L);
      if (p < 1) requestAnimationFrame(f); else res(true);
    };
    requestAnimationFrame(f);
  });
}
function showFull(s, fromColor){
  const p = s.ink;
  p.style.visibility = 'visible';
  p.style.strokeDasharray = 'none';
  if (fromColor) {
    p.style.transition = 'none'; p.style.stroke = fromColor;
    p.getBoundingClientRect();
    p.style.transition = '';
  }
  p.style.stroke = INK;
}
function hideStroke(s){ s.ink.style.visibility = 'hidden'; }
const durOf = s => clamp(s.L * 18, 280, 1000) * st.speed;
const sleep = (ms, token) => new Promise(r => setTimeout(() => r(token === runId), ms));

/* ---------- 획순 보기 ---------- */
function dotsHtml(now, done){
  let h = '';
  for (let k = 0; k < n; k++) h += `<i class="${k === now ? 'now' : k < done ? 'on' : ''}"></i>`;
  return h;
}
function renderWatch(){
  strokes.forEach((s, k) => k < shown ? showFull(s) : hideStroke(s));
  updateWatchUI();
}
function updateWatchUI(){
  const now = animIdx !== null ? animIdx : shown;
  strokes.forEach((s, k) => {
    if (!s.num) return;
    s.num.classList.toggle('done', k < shown);
    s.num.classList.toggle('cur', k === now);
  });
  $('#dots').innerHTML = dotsHtml(animIdx !== null ? animIdx : -1, shown);
  let msg;
  if (animIdx !== null) msg = `<b>${animIdx + 1}번째 획</b> / 총 ${n}획`;
  else if (shown >= n) msg = `<b>${n}획 완성</b> · 이제 따라 써 볼까요?`;
  else if (shown === 0) msg = `<b>재생</b>을 누르면 1번째 획부터 보여 줘요`;
  else msg = `<b>${shown} / ${n}획</b> · 다음은 ${shown + 1}번째 획`;
  $('#msg').innerHTML = msg;
  $('#bPlay').textContent = playing ? '❚❚ 멈춤' : (shown >= n ? '↻ 다시 재생' : '▶ 재생');
}
async function drawStroke(k, token){
  const s = strokes[k];
  animIdx = k; updateWatchUI();
  const ok = await animate(s.ink, s.L, ACCENT, durOf(s), token);
  if (!ok) return false;
  animIdx = null; shown = k + 1;
  showFull(s, ACCENT);
  updateWatchUI();
  return true;
}
async function play(){
  if (playing) { pause(); return; }
  if (shown >= n) shown = 0;
  const token = ++runId; playing = true; animIdx = null; renderWatch();
  while (shown < n) {
    if (!(await drawStroke(shown, token))) return;
    if (shown < n && !(await sleep(220 * st.speed, token))) return;
  }
  playing = false; updateWatchUI();
}
function pause(){ runId++; playing = false; animIdx = null; renderWatch(); }
async function next(){
  if (animIdx !== null) { const k = animIdx; runId++; playing = false; animIdx = null; shown = k + 1; renderWatch(); return; }
  if (playing) pause();
  if (shown >= n) return;
  const token = ++runId;
  await drawStroke(shown, token);
}
function prev(){
  const k = animIdx !== null ? animIdx : Math.max(0, shown - 1);
  runId++; playing = false; animIdx = null; shown = k; renderWatch();
}
function restart(){ runId++; playing = false; animIdx = null; shown = 0; renderWatch(); }

/* ---------- 따라 쓰기 ---------- */
function resetTrace(){
  stopAll();
  tk = 0; mistakes = 0; missOnStroke = 0; traceDone = false;
  strokes.forEach(hideStroke);
  gUser.replaceChildren(); gHint.replaceChildren();
  boardWrap.classList.remove('celebrate');
  updateTraceUI();
}
const starsFor = m => m === 0 ? 3 : m <= 3 ? 2 : 1;
function updateTraceUI(){
  $('#dots').innerHTML = dotsHtml(traceDone ? -1 : tk, tk);
  if (traceDone && quizHook) return;   // 문제에서는 결과 문구를 문제 쪽에서 써요
  if (traceDone) {
    $('#msg').innerHTML = `<span class="stars">${starStr(starsFor(mistakes))}</span><b>완성했어요!</b> 실수 ${mistakes}번`;
  } else {
    $('#msg').innerHTML = `<b>${tk + 1}번째 획</b>을 써 보세요 (총 ${n}획)` +
      (mistakes ? ` · 실수 ${mistakes}번` : '');
  }
}

function toBoard(e){
  const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(board.getScreenCTM().inverse());
  return [p.x, p.y];
}
const polyD = p => 'M' + p.map(q => q[0].toFixed(2) + ' ' + q[1].toFixed(2)).join(' L');
function onDown(e){
  if (mode !== 'trace' || traceDone || !strokes.length) return;
  if (e.pointerType === 'mouse' && e.button !== 0) return;
  if (drawing) return;
  e.preventDefault();
  try { board.setPointerCapture(e.pointerId); } catch {}
  const p = toBoard(e);
  drawing = {id: e.pointerId, pts: [p], path: mk('path', {class: 'user', d: polyD([p, p])}, gUser)};
}
function onMove(e){
  if (!drawing || e.pointerId !== drawing.id) return;
  const evs = (e.getCoalescedEvents && e.getCoalescedEvents()) || [];
  for (const ev of (evs.length ? evs : [e])) {
    const p = toBoard(ev);
    if (dist(p, drawing.pts[drawing.pts.length - 1]) > 0.4) drawing.pts.push(p);
  }
  const pts = drawing.pts;
  drawing.path.setAttribute('d', polyD(pts.length > 1 ? pts : [pts[0], pts[0]]));
}
function onUp(e){
  if (!drawing || e.pointerId !== drawing.id) return;
  const d = drawing; drawing = null;
  judge(d.pts, d.path);
}
function onCancel(e){
  if (!drawing || e.pointerId !== drawing.id) return;
  drawing.path.remove(); drawing = null;
}

function polyLen(p){ let L = 0; for (let i = 1; i < p.length; i++) L += dist(p[i - 1], p[i]); return L; }
function distToSeg(p, a, b){
  const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
  const t = l2 ? clamp(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2, 0, 1) : 0;
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
}
function distToPoly(p, poly){
  if (poly.length === 1) return dist(p, poly[0]);
  let m = Infinity;
  for (let i = 1; i < poly.length; i++) m = Math.min(m, distToSeg(p, poly[i - 1], poly[i]));
  return m;
}
function resample(poly, k){
  const L = polyLen(poly);
  if (L === 0) return Array.from({length: k}, () => poly[0]);
  const out = []; let seg = 1, acc = 0;
  for (let j = 0; j < k; j++) {
    const target = L * j / (k - 1);
    while (seg < poly.length - 1 && acc + dist(poly[seg - 1], poly[seg]) < target) { acc += dist(poly[seg - 1], poly[seg]); seg++; }
    const a = poly[seg - 1], b = poly[seg], sl = dist(a, b) || 1, t = clamp((target - acc) / sl, 0, 1);
    out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
  }
  return out;
}
// 좌표는 KanjiVG 109x109 기준
function score(user, med){
  const L = polyLen(med), uL = polyLen(user);
  const sd = dist(user[0], med[0]), ed = dist(user[user.length - 1], med[med.length - 1]);
  const avgU = mean(resample(user, 16).map(p => distToPoly(p, med)));
  const avgM = mean(resample(med, 16).map(p => distToPoly(p, user)));
  let dirOK = true;
  if (L > 12 && uL > 4) {
    const a = [med[med.length - 1][0] - med[0][0], med[med.length - 1][1] - med[0][1]];
    const b = [user[user.length - 1][0] - user[0][0], user[user.length - 1][1] - user[0][1]];
    const na = Math.hypot(...a), nb = Math.hypot(...b);
    if (na > 1 && nb > 1) dirOK = (a[0] * b[0] + a[1] * b[1]) / (na * nb) > 0.3;
  }
  const lenOK = L < 14 ? uL < 45 : (uL > L * 0.4 && uL < L * 2.2 + 10);
  // 백지 쓰기는 윤곽이 없어서 위치가 조금 어긋나기 쉬워요. 그만큼 너그럽게 봐요(tol)
  const match = sd < 18 * tol && ed < 18 * tol && avgU < 9.5 * tol && avgM < 11.5 * tol && dirOK && lenOK;
  return {match, score: avgU + avgM + (sd + ed) * 0.25, reversed: !dirOK};
}
function judge(pts, path){
  if (pts.length === 1) pts = [pts[0], [pts[0][0] + 0.05, pts[0][1]]];
  const exp = score(pts, strokes[tk].pts);
  let other = null;
  for (let k = tk + 1; k < n; k++) {
    const r = score(pts, strokes[k].pts);
    if (r.match && (!other || r.score < other.score)) other = {...r, k};
  }
  if (exp.match && (!other || other.score >= exp.score * 0.6)) success(path);
  else fail(path, other, exp);
}
function fadeUser(path, kind){
  path.classList.add(kind);
  setTimeout(() => path.classList.add('fade'), kind === 'bad' ? 380 : 0);
  setTimeout(() => path.remove(), 950);
}
async function success(path){
  fadeUser(path, 'ok');
  const s = strokes[tk];
  tk++; missOnStroke = 0;
  gHint.replaceChildren();
  if (tk === n) traceDone = true;
  updateTraceUI();
  const token = runId;
  const ok = await animate(s.ink, s.L, INK, 200, token);
  if (!ok) return;
  showFull(s);
  if (tk === n && traceDone) complete();
}
function fail(path, other, exp){
  fadeUser(path, 'bad');
  mistakes++; missOnStroke++;
  if (other) toast(`획순이 달라요 · ${tk + 1}번째 획 먼저!`, 'warn', 1700);
  else if (exp.reversed) toast('방향이 반대예요', 'warn');
  else toast('윤곽을 따라 다시 그어 보세요', 'warn');
  updateTraceUI();
  if (missOnStroke >= 3) hint();
}
async function hint(){
  if (mode !== 'trace' || traceDone || !strokes[tk]) return;
  const s = strokes[tk];
  gHint.replaceChildren();
  const p = mk('path', {d: s.d, class: 'hint'}, gHint);
  const token = runId;
  const ok = await animate(p, s.L, HINT, Math.max(600, durOf(s) * 1.1), token);
  if (!ok || !p.isConnected) return;
  setTimeout(() => p.classList.add('fade'), 500);
  setTimeout(() => p.remove(), 1400);
}
// 따라 쓰기 버튼 아래 줄에 그 글자의 최고 기록을 보여 줘요 (아직 안 썼으면 "기록 없음")
function setBest(x){
  const n = st.stars[x.k];
  $('#dBest').innerHTML = n ? `최고 기록 <b>${starStr(n)}</b>` : '기록 없음';
}
function celebrate(){
  boardWrap.classList.remove('celebrate'); void boardWrap.offsetWidth;
  boardWrap.classList.add('celebrate');
  if (navigator.vibrate) navigator.vibrate(30);
}
function complete(){
  if (quizHook) { if (mistakes <= WRITE_OK) celebrate(); quizHook(mistakes); return; }
  const x = cur, stars = starsFor(mistakes);
  st.stars[x.k] = Math.max(st.stars[x.k] || 0, stars);
  if (stars === 1) addWrong(x.k, 'trace');
  askPersist();   // 기록이 생기는 때에 영구 저장을 요청해요   // 별 1개면 오답 노트에 넣어 내일 다시 보게 해요
  save();
  setBest(x);
  celebrate();
  toast(`완성! ${starStr(stars)}`, 'ok', 2000);
  updateTraceUI();
}

/* ---------- 발음 ---------- */
// 지금 소리 내는 버튼을 강조해요. 소리가 끝나면(또는 끝 신호가 안 오면 잠시 뒤) 원래대로 돌려요.
let playTimer = 0;
function setPlaying(el){
  document.querySelectorAll('.playing').forEach(b => b.classList.remove('playing'));
  clearTimeout(playTimer);
  if (el) el.classList.add('playing');
}
function speak(text, el){
  if (!text) return;
  if (!('speechSynthesis' in window)) { toast('이 기기는 음성 읽기를 지원하지 않아요'); return; }
  const voices = speechSynthesis.getVoices();
  const ja = voices.find(v => /^ja/i.test(v.lang));
  if (voices.length && !ja) { toast('일본어 음성이 설치되어 있지 않아요'); return; }
  const u = new SpeechSynthesisUtterance(text);
  u.lang = 'ja-JP'; u.rate = 0.85;
  if (ja) u.voice = ja;
  speechSynthesis.cancel();
  setPlaying(el);
  if (el) {
    const done = () => { if (el.classList.contains('playing')) setPlaying(null); };
    u.onend = done; u.onerror = done;
    playTimer = setTimeout(done, Math.max(1500, text.length * 450));
  }
  speechSynthesis.speak(u);
}

/* ---------- 오늘의 문제 · 오답 노트 · 연속 학습일 ---------- */
const QN = 7, Q_MCQ = 5;       // 7문제 = 고르기 5 + 백지 쓰기 2
const WRITE_OK = 2;            // 백지 쓰기는 실수 2번까지 맞은 걸로 쳐요
const TYPE_NAME = {read: '읽기 고르기', mean: '뜻 고르기', kanji: '한자 고르기', write: '백지 쓰기'};
let quiz = null;               // 지금 푸는 세트 {qs, i, done, finished}
let quizHook = null, tol = 1, savedMode = 'watch';

const pad2 = v => String(v).padStart(2, '0');
function dayStr(add = 0){ const d = new Date(); d.setDate(d.getDate() + add); return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`; }
const rand = n => Math.floor(Math.random() * n);
function shuffle(a){ for (let i = a.length - 1; i > 0; i--) { const j = rand(i + 1); [a[i], a[j]] = [a[j], a[i]]; } return a; }
const RE_HIRA = /^[\u3041-\u309fー]+$/;

function streakNow(){ const s = st.streak; return s.last === dayStr() || s.last === dayStr(-1) ? s.n : 0; }
const dueWrong = () => Object.keys(st.wrong).filter(k => byK.has(k) && st.wrong[k].due <= dayStr());
function addWrong(k, src){ const w = st.wrong[k]; st.wrong[k] = {due: dayStr(1), ok: 0, src: w ? w.src : src}; }

/* 단어 꺼내기: [日|に][本|ほん] → 글자, 읽기, 조각 */
function parseWord(ruby){
  const segs = []; let text = '', reading = '';
  for (const m of ruby.matchAll(RUBY_RE)) {
    if (m[3]) { segs.push([m[3], null]); text += m[3]; reading += m[3]; }
    else { segs.push([m[1], m[2]]); text += m[1]; reading += m[2]; }
  }
  return {segs, text, reading, kana: RE_HIRA.test(reading)};
}
function wordsOf(x){
  const out = [];
  for (const [, , ws] of (W && W[x.k]) || []) ws.forEach((w, i) => { if (w[1]) out.push({w, i, ...parseWord(w[0])}); });
  return out;
}
let WP = null;   // 모든 단어 (틀린 보기를 고를 때 써요)
function wordPool(){
  if (!WP && W) { WP = []; for (const x of K) for (const o of wordsOf(x)) { o.k = x.k; o.g = x.g; WP.push(o); } }
  return WP || [];
}

/* 읽기 고르기의 틀린 보기: 이 한자의 다른 읽기로 바꾸기 → 탁음 바꾸기 → 장음·촉음 바꾸기 → 같은 길이의 다른 단어 */
const DAKU = 'かがきぎくぐけげこごさざしじすずせぜそぞただちぢつづてでとどはばひびふぶへべほぼ';
const flipDaku = c => { const i = DAKU.indexOf(c); return i < 0 ? null : DAKU[i ^ 1]; };
// 탁점을 뗀 모양: たい/だい, しょう/じょう 처럼 둘 다 맞는 읽기일 수 있는 짝을 보기에서 빼려고 써요
const plainKana = r => [...r].map(c => { const i = DAKU.indexOf(c); return i >= 0 && i % 2 ? DAKU[i - 1] : c; }).join('');
function readingChoices(o, x){
  const ans = o.reading, seen = new Set([ans]), groups = [[], [], [], []];
  const put = (g, r) => { if (r && !seen.has(r) && RE_HIRA.test(r) && !r.endsWith('っ')) { seen.add(r); groups[g].push(r); } };
  const join = (i, f) => o.segs.map((s, j) => j === i ? f : (s[1] || s[0])).join('');
  // 한자의 다른 읽기 (うれえるさま 같은 긴 설명형 읽기는 빼요)
  const altsOf = y => [...new Set([...y._on, ...y._kunStem.map(toHira)])].filter(a => a && a.length <= 4);
  o.segs.forEach((s, i) => {
    const f = s[1]; if (!f) return;
    const near = a => plainKana(a) !== plainKana(f) && Math.abs(a.length - f.length) <= 2;
    if (s[0].includes(x.k)) altsOf(x).forEach(a => near(a) && put(0, join(i, a)));
    else if (s[0].length === 1 && byK.has(s[0])) altsOf(byK.get(s[0])).forEach(a => near(a) && put(3, join(i, a)));   // 단어 속 다른 한자의 다른 읽기
    // 탁음은 단어 중간에서만 바꿔요 (첫 글자는 たいこく/だいこく 처럼 둘 다 맞을 때가 있어요)
    const d = i > 0 && flipDaku(f[0]); if (d) put(1, join(i, d + f.slice(1)));
    const last = f[f.length - 1];
    // 촉음(っ)은 뒤에 か·さ·た·ぱ행이 올 때만 만들어요 (단어 끝 っ는 없는 말이라 너무 쉬워요)
    const nx = o.segs[i + 1] && (o.segs[i + 1][1] || o.segs[i + 1][0])[0];
    if (f.length >= 2 && 'つくちき'.includes(last) && nx && 'かきくけこさしすせそたちつてとぱぴぷぺぽ'.includes(nx)) put(2, join(i, f.slice(0, -1) + 'っ'));
    if (f.length >= 2 && last === 'っ') put(2, join(i, f.slice(0, -1) + 'つ'));
    if (f.length >= 2 && last === 'う') put(2, join(i, f.slice(0, -1)));
    if (f.length <= 2 && 'こそとのほもよろごぞどぼょ'.includes(last)) put(2, join(i, f + 'う'));   // こ→こう, しょ→しょう
  });
  groups.forEach(shuffle);
  const picks = [];
  for (const g of groups) if (g.length && picks.length < 3) picks.push(g.shift());
  for (const r of shuffle(groups.flat())) if (picks.length < 3) picks.push(r);
  // 그래도 모자라면 같은 길이의 다른 단어 읽기에서, 첫 글자가 같은 것부터 골라요
  if (picks.length < 3)
    for (const p of shuffle(wordPool().filter(p => p.kana && p.reading.length === ans.length)).sort((a, b) => (b.reading[0] === ans[0]) - (a.reading[0] === ans[0])))
      { if (picks.length >= 3) break; if (!seen.has(p.reading)) { seen.add(p.reading); picks.push(p.reading); } }
  return picks;
}

/* 뜻 고르기의 틀린 보기: 같은 한자의 다른 단어 뜻 2개까지 + 같은 학년 단어 뜻. 겹치는 낱말이 있으면 빼요 */
const toks = s => s.split(/\s*[·,]\s*/).map(t => t.replace(/\(.*?\)/g, '').trim()).filter(Boolean);
function meaningChoices(o, x){
  const ans = o.w[1], used = new Set(toks(ans)), picks = [];
  const tryAdd = ko => {
    if (picks.length >= 3 || !ko || ko === ans) return;
    const t = toks(ko); if (!t.length || t.some(v => used.has(v))) return;
    t.forEach(v => used.add(v)); picks.push(ko);
  };
  for (const p of shuffle(wordsOf(x).filter(p => p.w !== o.w))) { if (picks.length >= 2) break; tryAdd(p.w[1]); }
  for (const p of shuffle(wordPool().filter(p => p.g === x.g && p.k !== x.k))) { if (picks.length >= 3) break; tryAdd(p.w[1]); }
  return picks;
}

/* 한자 고르기의 틀린 보기: 구성 부품이 겹치고 획수가 비슷한 글자 → 같은 학년 글자 */
let PI = null;
function partIndex(){
  if (!PI) {
    PI = new Map();
    for (const x of K) {
      x._parts = ((S[x.k] && S[x.k].p) || []).filter(p => p !== x.k);
      for (const p of x._parts) { if (!PI.has(p)) PI.set(p, []); PI.get(p).push(x); }
    }
  }
  return PI;
}
function kanjiChoices(x){
  const pi = partIndex(), sc = new Map();
  for (const p of x._parts) for (const y of pi.get(p) || []) if (y !== x) sc.set(y, (sc.get(y) || 0) + 10);
  const near = [...sc].map(([y, v]) => [y, v - Math.abs(y.s - x.s) + Math.random() * 4])
    .sort((a, b) => b[1] - a[1]).slice(0, 8).map(a => a[0]);
  const picks = [], hs = new Set([x.h]);
  const take = y => { if (picks.length < 3 && !hs.has(y.h)) { hs.add(y.h); picks.push(y.k); } };
  shuffle(near).forEach(take);
  if (picks.length < 3) shuffle(K.filter(y => y.g === x.g && y !== x)).forEach(take);
  return picks;
}

/* 낼 한자 7개: 다시 볼 날이 된 오답(5개까지) → 최근 본 한자(3개까지) → 따라 쓰기를 끝낸 한자 → 초1부터 차례로.
   오늘 이미 문제에 나온 글자는 빼요 (한 세트 더 풀 때 같은 문제가 안 나오게) */
function pickKanji(){
  const today = dayStr(), out = [], used = new Set();
  const add = (k, src) => {
    if (out.length >= QN || used.has(k) || !byK.has(k) || st.qlog[k] === today) return false;
    used.add(k); out.push({k, src}); return true;
  };
  dueWrong().sort((a, b) => st.wrong[a].due.localeCompare(st.wrong[b].due)).slice(0, 5).forEach(k => add(k, 'wrong'));
  let c = 0; for (const k of st.recent) { if (c >= 3) break; if (add(k, 'recent')) c++; }
  for (const k of shuffle(Object.keys(st.stars))) add(k, 'star');
  for (const x of K) { if (out.length >= QN) break; if (!st.qlog[x.k]) add(x.k, 'new'); }
  for (let g = 0; out.length < QN && g < 5000; g++) add(K[rand(K.length)].k, 'any');
  return out;
}

function makeQ(x, type, src){
  const q = {k: x.k, type, src, ok: null, picked: -1};
  if (type === 'read' || type === 'mean') {
    const ws = wordsOf(x).filter(o => type === 'mean' || o.kana);
    const top = ws.filter(o => o.i < 2), from = top.length ? top : ws;   // 읽기마다 앞쪽(자주 쓰는) 단어에서 골라요
    const o = from[rand(from.length)];
    if (o) {
      const wrong = type === 'read' ? readingChoices(o, x) : meaningChoices(o, x);
      if (wrong.length === 3) {
        q.word = o; q.right = type === 'read' ? o.reading : o.w[1];
        q.opts = shuffle([q.right, ...wrong]); return q;
      }
    }
    q.type = 'kanji';   // 쓸 만한 단어가 없으면 한자 고르기로 바꿔요
  }
  q.word = wordsOf(x)[0] || null;
  q.right = x.k; q.opts = shuffle([x.k, ...kanjiChoices(x)]);
  return q;
}

async function startQuiz(){
  quiz = {loading: true}; renderQuiz();
  await Promise.all([wordsReady, strokesReady.catch(() => {})]);
  if (!S) { quiz = {error: true}; renderQuiz(); return; }
  const picked = pickKanji();
  // 백지 쓰기 2문제는 따라 쓰기를 해 본 글자 → 따라 쓰기에서 틀린 글자 → 획수가 적은 글자 순으로 골라요
  const wScore = o => (st.stars[o.k] ? 0 : st.wrong[o.k] && st.wrong[o.k].src === 'trace' ? 1 : 2) * 100 + byK.get(o.k).s;
  const writes = [...picked].sort((a, b) => wScore(a) - wScore(b)).slice(0, QN - Q_MCQ);
  const types = shuffle(['read', 'read', 'mean', 'mean', 'kanji']);
  const qs = shuffle(picked.filter(o => !writes.includes(o))).map((o, i) => makeQ(byK.get(o.k), types[i], o.src));
  writes.forEach(o => qs.push({k: o.k, type: 'write', src: o.src, ok: null, word: wordsOf(byK.get(o.k))[0] || null}));
  quiz = {qs, i: 0, done: false, finished: false};
  if (curView === 'quiz') renderQuiz();
}

function bindQuiz(){
  $('#qBack').addEventListener('click', goHome);
  $('#qBox').addEventListener('click', e => { const b = e.target.closest('.qopt'); if (b) answerChoice(Number(b.dataset.i)); });
  $('#qNext').addEventListener('click', () => {
    if (quiz.qs.every(q => q.ok !== null)) quiz.finished = true; else quiz.i++;
    stopAll(); renderQuiz(); window.scrollTo(0, 0);
  });
  $('#qHint').addEventListener('click', () => {
    if (traceDone || !quizHook) return;
    mistakes++; updateTraceUI(); hint();   // 힌트를 보면 실수 1번으로 쳐요
  });
  $('#qGiveUp').addEventListener('click', giveUp);
  $('#qResult').addEventListener('click', e => {
    const r = e.target.closest('.qrow'); if (r) { openKanji(r.dataset.k); return; }
    if (e.target.closest('#qHome')) goHome();
    if (e.target.closest('#qAgain')) { startQuiz(); window.scrollTo(0, 0); }
  });
}

function renderQDots(){
  $('#qDots').innerHTML = quiz && quiz.qs ? quiz.qs.map((q, i) =>
    `<i class="${q.ok === true ? 'ok' : q.ok === false ? 'bad' : ''}${!quiz.finished && i === quiz.i ? ' now' : ''}"></i>`).join('') : '';
}
function renderQuiz(){
  const main = $('#qMain'), res = $('#qResult');
  renderQDots();
  if (!quiz || !quiz.qs) {
    main.hidden = false; res.hidden = true; $('#qNum').textContent = '';
    $('#qWrite').hidden = $('#qFeed').hidden = $('#qNext').hidden = true;
    $('#qBox').innerHTML = `<div class="qload">${quiz && quiz.error ? '획순 데이터를 불러오지 못했어요.' : '문제를 만드는 중…'}</div>`;
    return;
  }
  if (quiz.finished) { main.hidden = true; res.hidden = false; renderResult(); return; }
  main.hidden = false; res.hidden = true;
  const q = quiz.qs[quiz.i], x = byK.get(q.k);
  $('#qNum').textContent = `${quiz.i + 1} / ${quiz.qs.length}`;
  $('#qFeed').hidden = $('#qNext').hidden = true;
  $('#qWrite').hidden = q.type !== 'write';
  if (q.type === 'write') renderWriteQ(q, x); else renderChoiceQ(q, x);
  if (q.ok !== null) showFeedback(q, x);
}
function renderChoiceQ(q, x){
  let prompt;
  if (q.type === 'read') prompt = `<div class="qword" lang="ja">${esc(q.word.text)}</div><div class="qask">이 단어의 <b>읽기</b>는?</div>`;
  else if (q.type === 'mean') prompt = `<div class="qword" lang="ja">${rubyHtml(q.word.w[0], '').html}</div><div class="qask">이 단어의 <b>뜻</b>은?</div>`;
  else prompt = `<div class="qhun">${esc(x.h)}</div><div class="qask">알맞은 <b>한자</b>는?</div>`;
  const cls = q.type === 'kanji' ? ' kanji' : q.type === 'read' ? ' ja' : '';
  $('#qBox').innerHTML = `<div class="qtype">${TYPE_NAME[q.type]}</div>${prompt}<div class="qopts${cls}">` +
    q.opts.map((o, i) => `<button class="qopt" data-i="${i}"${q.type !== 'mean' ? ' lang="ja"' : ''}>${esc(q.type === 'mean' ? o.replace(/\s*·\s*/g, ' · ') : o)}</button>`).join('') + '</div>';
  if (q.ok !== null) markOpts(q);
}
function markOpts(q){
  $('#qBox').querySelectorAll('.qopt').forEach((b, i) => {
    b.disabled = true;
    if (q.opts[i] === q.right) b.classList.add('right');
    else if (i === q.picked) b.classList.add('wrong');
  });
}
function answerChoice(i){
  const q = quiz && quiz.qs && quiz.qs[quiz.i];
  if (!q || q.type === 'write' || q.ok !== null) return;
  q.picked = i; q.ok = q.opts[i] === q.right;
  markOpts(q); recordAnswer(q); showFeedback(q, byK.get(q.k));
}

/* 백지 쓰기: 상세 화면의 획순 판을 잠깐 빌려 와서 윤곽 없이 써요 */
function renderWriteQ(q, x){
  const rd = [...x.on.map(toHira), ...x.kun.map(kunPlain)].slice(0, 4).join(' · ');
  $('#qBox').innerHTML = `<div class="qtype">${TYPE_NAME.write}</div><div class="qhun">${esc(x.h)}</div>` +
    `<div class="qask">윤곽 없이 <b>획순대로</b> 써 보세요</div><div class="qrd" lang="ja">${esc(rd)}</div>`;
  if (boardCard.parentNode !== $('#qWrite')) {
    savedMode = mode;
    $('#qWrite').insertBefore(boardCard, $('#qWriteCtl'));
    boardCard.classList.add('quizmode');
  }
  quizHook = miss => answerWrite(miss, false);
  tol = 1.3;
  buildBoard(x);
  enterMode('trace', true);
  $('#qWriteCtl').hidden = q.ok !== null;
  if (q.ok !== null) { traceDone = true; strokes.forEach(s => showFull(s)); $('#msg').innerHTML = ''; $('#dots').innerHTML = ''; }
}
function restoreBoard(){
  quizHook = null; tol = 1;
  if (boardCard.parentNode === $('#qWrite')) {
    stopAll();
    $('#detail').insertBefore(boardCard, $('#detail .card.info'));
    boardCard.classList.remove('quizmode');
    mode = savedMode;
  }
}
function answerWrite(miss, gaveUp){
  const q = quiz && quiz.qs && quiz.qs[quiz.i];
  if (!q || q.type !== 'write' || q.ok !== null) return;
  q.miss = miss; q.gaveUp = gaveUp; q.ok = !gaveUp && miss <= WRITE_OK;
  $('#qWriteCtl').hidden = true;
  $('#msg').innerHTML = gaveUp ? '<b>정답 획순</b>을 보여 줄게요' : `<b>다 썼어요</b> · 실수 ${miss}번`;
  recordAnswer(q); showFeedback(q, byK.get(q.k));
}
async function giveUp(){
  if (traceDone || !quizHook) return;
  traceDone = true; drawing = null; gHint.replaceChildren();
  const from = tk; answerWrite(mistakes, true);
  $('#dots').innerHTML = dotsHtml(-1, n);
  const token = ++runId;
  for (let k = from; k < n; k++) {
    const s = strokes[k];
    if (!(await animate(s.ink, s.L, ACCENT, durOf(s) * 0.8, token))) return;
    showFull(s, ACCENT);
    if (!(await sleep(120, token))) return;
  }
}

function showFeedback(q, x){
  const f = $('#qFeed'); f.hidden = false;
  const head = q.ok
    ? `<div class="qf-head ok">○ 맞았어요${q.type === 'write' && q.miss ? ` · 실수 ${q.miss}번` : ''}</div>`
    : `<div class="qf-head bad">✕ ${q.type !== 'write' ? '틀렸어요' : q.gaveUp ? '정답 획순을 확인해요' : `실수 ${q.miss}번 · 다시 익혀요`}</div>`;
  const w = q.word || wordsOf(x)[0];
  f.innerHTML = head + `<div class="qf-k"><span lang="ja">${esc(x.k)}</span>${esc(x.h)}</div>` +
    (w ? `<div class="qf-w">${wordHtml(w.w, x.k)}</div>` : '') +
    (q.ok ? '' : '<div class="qf-note">오답 노트에 넣었어요. 내일 다시 나와요.</div>');
  const last = quiz.qs.every(v => v.ok !== null);
  $('#qNext').hidden = false;
  $('#qNext').textContent = last ? '결과 보기' : '다음 ›';
}

/* 답을 하나 낼 때마다 바로 저장해요 (중간에 나가도 오답 노트는 남아요) */
function recordAnswer(q){
  const k = q.k, today = dayStr();
  st.qlog[k] = today;
  if (!q.ok) addWrong(k, 'quiz');
  else if (st.wrong[k] && st.wrong[k].due <= today) {
    const w = st.wrong[k]; w.ok = (w.ok || 0) + 1;
    if (w.ok >= 2) delete st.wrong[k]; else w.due = dayStr(1);   // 두 번 연속 맞히면 빠져요
  }
  if (quiz.qs.every(v => v.ok !== null)) finishSet();
  save(); renderQDots();
}
// 세트를 다 풀면 연속 학습일을 세요: 어제도 풀었으면 +1, 아니면 1일부터
function finishSet(){
  if (quiz.done) return;
  quiz.done = true;
  const today = dayStr(), s = st.streak;
  if (s.last !== today) {
    s.n = s.last === dayStr(-1) ? s.n + 1 : 1;
    s.last = today; s.best = Math.max(s.best || 0, s.n);
    quiz.newDay = true;
  }
  askPersist();
}
function renderResult(){
  const qs = quiz.qs, right = qs.filter(q => q.ok).length, s = streakNow();
  $('#qNum').textContent = '결과';
  $('#qResult').innerHTML =
    `<div class="card qres"><div class="qres-score"><b>${right}</b> / ${qs.length}</div>` +
    `<div class="qres-msg">${right === qs.length ? '모두 맞혔어요!' : right >= qs.length - 2 ? '잘했어요!' : '틀린 한자는 내일 다시 나와요'}</div>` +
    (s ? `<div class="streak big">🔥 연속 ${s}일${quiz.newDay ? '째!' : ''}</div>` : '') + '</div>' +
    `<div class="card"><div class="sec-title tight">문제별 결과 <span class="hint-text">누르면 그 한자로 가요</span></div>` +
    qs.map(q => { const x = byK.get(q.k); return `<button class="qrow" data-k="${esc(q.k)}">` +
      `<span class="qmark ${q.ok ? 'ok' : 'bad'}">${q.ok ? '○' : '✕'}</span><span class="qrk" lang="ja">${esc(q.k)}</span>` +
      `<span class="qrh">${esc(x.h)}</span><span class="qrt">${TYPE_NAME[q.type]}</span><span class="qgo">›</span></button>`; }).join('') +
    '</div><div class="controls"><button class="btn" id="qHome">홈으로</button><button class="btn primary" id="qAgain">한 세트 더</button></div>';
}

/* ---------- 학습 기록 백업 · 복원 ---------- */
// 기록 파일에 담는 것: 별, 최근 본 한자, 오답 노트, 연속 학습일, 문제에 나온 날 (화면 설정은 담지 않아요)
const REC_KIND = 'nihongo-kanji-record';
const RE_DAY = /^\d{4}-\d{2}-\d{2}$/;
const dayNum = s => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)) / 864e5;
const numDay = n => new Date(n * 864e5).toISOString().slice(0, 10);

// 브라우저에 "이 사이트 기록은 지우지 말아 달라"고 한 번 요청해요 (설치한 앱이면 대부분 바로 허락돼요)
let persistAsked = false;
async function askPersist(){
  if (persistAsked || !(navigator.storage && navigator.storage.persist)) return;
  persistAsked = true;
  try { if (!(await navigator.storage.persisted())) await navigator.storage.persist(); } catch {}
  if (curView === 'about') renderPersist();
}
function renderPersist(){
  const el = $('#aPersist');
  const last = st.lastBackup ? ` 마지막 내보내기: ${st.lastBackup}` : '';
  if (!(navigator.storage && navigator.storage.persisted)) { el.textContent = '기록은 이 브라우저에만 저장돼요. 가끔 내보내 두세요.' + last; return; }
  navigator.storage.persisted().then(p => {
    el.textContent = (p ? '✓ 브라우저에 기록을 지우지 말아 달라고 해 뒀어요.' : '브라우저가 저장 공간을 정리하면 기록이 지워질 수 있어요. 가끔 내보내 두세요.') + last;
  }).catch(() => {});
}
function backupMsg(text, kind = ''){
  const el = $('#aBackupMsg');
  el.textContent = text; el.className = 'backup-msg ' + kind; el.hidden = !text;
}

async function exportRecord(){
  askPersist();
  const today = dayStr();
  const data = {kind: REC_KIND, version: 1, exported: new Date().toISOString(),
    data: {stars: st.stars, recent: st.recent, wrong: st.wrong, streak: st.streak, qlog: st.qlog}};
  const name = `한자사전-기록-${today}.json`;
  const blob = new Blob([JSON.stringify(data, null, 1)], {type: 'application/json'});
  // 아이폰은 공유 창("파일에 저장")이 더 잘 돼요. 나머지는 파일로 내려받아요
  const file = typeof File === 'function' ? new File([blob], name, {type: 'application/json'}) : null;
  if (/iphone|ipad|ipod/i.test(navigator.userAgent) && file && navigator.canShare && navigator.canShare({files: [file]})) {
    try { await navigator.share({files: [file], title: name}); }
    catch (e) { if (e && e.name === 'AbortError') return; backupMsg('내보내지 못했어요. 다시 해 주세요.', 'bad'); return; }
  } else {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }
  st.lastBackup = today; save();
  backupMsg(`${name} 파일로 내보냈어요.`, 'ok');
  renderPersist();
}

// 파일 내용을 확인하고 쓸 수 있는 값만 골라요 (모르는 한자 · 이상한 값은 버려요)
function cleanRecord(raw){
  const d = raw && raw.kind === REC_KIND && raw.data && typeof raw.data === 'object' ? raw.data : null;
  if (!d) return null;
  const out = {stars: {}, recent: [], wrong: {}, streak: {n: 0, last: '', best: 0}, qlog: {}};
  for (const [k, v] of Object.entries(d.stars || {})) if (byK.has(k) && [1, 2, 3].includes(v)) out.stars[k] = v;
  if (Array.isArray(d.recent)) out.recent = d.recent.filter(k => byK.has(k)).slice(0, 16);
  for (const [k, w] of Object.entries(d.wrong || {}))
    if (byK.has(k) && w && RE_DAY.test(w.due)) out.wrong[k] = {due: w.due, ok: w.ok === 1 ? 1 : 0, src: w.src === 'trace' ? 'trace' : 'quiz'};
  const s = d.streak || {};
  if (RE_DAY.test(s.last) && Number.isInteger(s.n) && s.n > 0) out.streak = {n: s.n, last: s.last, best: Math.max(s.n, Number.isInteger(s.best) ? s.best : 0)};
  for (const [k, v] of Object.entries(d.qlog || {})) if (byK.has(k) && RE_DAY.test(v)) out.qlog[k] = v;
  return out;
}
// 연속 학습일 합치기: 두 기록의 "이어서 공부한 날들"이 겹치거나 맞닿으면 하나로 이어요.
// (예: 기록이 지워진 뒤 오늘 1일째를 했는데, 어제까지 10일이던 백업을 불러오면 11일)
function mergeStreak(a, b){
  const run = s => s && RE_DAY.test(s.last) && s.n > 0 ? [dayNum(s.last) - s.n + 1, dayNum(s.last)] : null;
  const ra = run(a), rb = run(b);
  let n = 0, last = '';
  if (ra && rb && ra[0] <= rb[1] + 1 && rb[0] <= ra[1] + 1) {
    const s0 = Math.min(ra[0], rb[0]), e = Math.max(ra[1], rb[1]);
    n = e - s0 + 1; last = numDay(e);
  } else if (ra || rb) {
    const p = !rb || (ra && ra[1] >= rb[1]) ? a : b;
    n = p.n; last = p.last;
  }
  return {n, last, best: Math.max((a && a.best) || 0, (b && b.best) || 0, n)};
}
// 합치기 규칙: 별은 더 높은 쪽, 오답은 둘 다 남기고(다시 볼 날은 이른 쪽), 문제에 나온 날은 늦은 쪽, 최근 본 한자는 지금 기록 먼저
function mergeRecord(inc){
  for (const [k, v] of Object.entries(inc.stars)) st.stars[k] = Math.max(st.stars[k] || 0, v);
  for (const [k, w] of Object.entries(inc.wrong)) {
    const c = st.wrong[k];
    st.wrong[k] = !c ? w : {due: w.due < c.due ? w.due : c.due, ok: Math.min(w.ok, c.ok || 0), src: c.src || w.src};
  }
  st.streak = mergeStreak(st.streak, inc.streak);
  for (const [k, v] of Object.entries(inc.qlog)) if (!st.qlog[k] || v > st.qlog[k]) st.qlog[k] = v;
  st.recent = [...new Set([...st.recent, ...inc.recent])].slice(0, 16);
  save();
}
async function importRecord(file){
  if (!file) return;
  let inc = null;
  try { inc = cleanRecord(JSON.parse(await file.text())); } catch {}
  if (!inc) { backupMsg('이 앱에서 내보낸 기록 파일이 아니에요.', 'bad'); return; }
  const ns = Object.keys(inc.stars).length, nw = Object.keys(inc.wrong).length;
  const sum = `별 ${ns}자 · 오답 ${nw}자 · 연속 ${inc.streak.n}일` + (inc.streak.last ? ` (${inc.streak.last}까지)` : '');
  if (!confirm(`파일 기록: ${sum}\n\n지금 기록과 합칠까요?\n(별은 더 높은 쪽, 오답 노트는 둘 다 남겨요. 지금 기록은 지워지지 않아요)`)) return;
  const before = Object.keys(st.stars).length;
  mergeRecord(inc);
  askPersist();
  backupMsg(`합쳤어요. 따라 쓰기 완성 ${before}자 → ${Object.keys(st.stars).length}자, 연속 학습 ${streakNow()}일`, 'ok');
  renderAbout(); refreshTileStars(); refreshChips();
}

/* ---------- 정보 ---------- */
function bindAbout(){
  $('#aboutBack').addEventListener('click', () => { if (navInApp) history.back(); else location.hash = '#/'; });
  $('#aReset').addEventListener('click', () => {
    if (!confirm('완성 기록(별), 최근 본 한자, 오답 노트, 연속 학습일을 모두 지울까요?')) return;
    st.stars = {}; st.recent = []; st.wrong = {}; st.streak = {n:0, last:'', best:0}; st.qlog = {};
    quiz = null; save(); renderAbout(); refreshTileStars();
  });
  $('#aExport').addEventListener('click', exportRecord);
  $('#aImport').addEventListener('click', () => { $('#aFile').value = ''; $('#aFile').click(); });
  $('#aFile').addEventListener('change', e => importRecord(e.target.files[0]));
  document.querySelector('a[href="#/about"]').addEventListener('click', () => { navInApp = true; });
}
function renderAbout(){
  const sw = 'serviceWorker' in navigator && navigator.serviceWorker.controller;
  $('#aStatus').textContent = sw ? '✓ 오프라인에서도 쓸 수 있어요' : '';
  const done = Object.keys(st.stars).length;
  const three = Object.values(st.stars).filter(v => v === 3).length;
  $('#aProgress').textContent = `따라 쓰기 완성 ${done}자 (★★★ ${three}자) / ${K.length}자 · ` +
    `오답 노트 ${Object.keys(st.wrong).length}자 · 연속 학습 ${streakNow()}일 (최고 ${st.streak.best || 0}일)`;
  renderPersist();
}

/* ---------- 설치 안내 ---------- */
let deferredPrompt = null;
function setupInstall(){
  const standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  if (standalone || st.installDismissed) return;
  window.addEventListener('beforeinstallprompt', e => {
    e.preventDefault(); deferredPrompt = e; showInstall('android');
  });
  if (/iphone|ipad|ipod/i.test(navigator.userAgent)) showInstall('ios');
  $('#installBtn').addEventListener('click', async () => {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    await deferredPrompt.userChoice;
    deferredPrompt = null; $('#install').hidden = true;
  });
  $('#installClose').addEventListener('click', () => {
    st.installDismissed = true; save(); $('#install').hidden = true;
  });
}
function showInstall(kind){
  $('#install').hidden = false;
  $('#installText').textContent = kind === 'ios'
    ? 'Safari 공유 버튼 → "홈 화면에 추가"를 누르면 앱처럼 쓸 수 있어요'
    : '홈 화면에 설치하면 인터넷 없이도 쓸 수 있어요';
  $('#installBtn').hidden = kind === 'ios';
}

init();
})();
