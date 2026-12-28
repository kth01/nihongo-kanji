/* 오프라인용 서비스 워커.
   VERSION 은 kanji-data/tools/build_app_data.py 가 앱 파일 내용으로 자동으로 정해요.
   파일이 바뀌면 VERSION 이 바뀌고, 휴대폰은 앱을 열 때 새 파일을 받아 한 번 새로고침해요. */
const VERSION = 'v-cdece48289';
const CACHE = 'kanji-pwa-' + VERSION;
const ASSETS = [
  './', 'index.html', 'style.css', 'app.js', 'manifest.webmanifest',
  'data/kanji.json', 'data/strokes.json', 'data/words.json',
  'icons/icon.svg', 'icons/icon-192.png', 'icons/icon-512.png', 'icons/maskable-512.png'
];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS.map(u => new Request(u, {cache: 'reload'})))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k.startsWith('kanji-pwa-') && k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// 저장해 둔 파일을 먼저 보여 주고(빠르고 오프라인 가능), 뒤에서 새 파일을 받아 저장해 둬요.
// 큰 업데이트는 VERSION 이 바뀌면서 새 캐시를 통째로 받아요.
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== location.origin) return;
  e.respondWith(caches.open(CACHE).then(async cache => {
    const hit = await cache.match(req, {ignoreSearch: true});
    const net = fetch(req, {cache: 'no-cache'}).then(res => {
      if (res.ok) cache.put(req, res.clone());
      return res;
    }).catch(() => null);
    if (hit) { e.waitUntil(net); return hit; }
    const res = await net;
    if (res) return res;
    if (req.mode === 'navigate') return cache.match('index.html');
    return Response.error();
  }));
});
