/* U-뉴스 서비스 워커 — 앱 껍데기(HTML·아이콘·매니페스트)만 오프라인 캐시하고,
   뉴스·프록시·GitHub API 등 외부 요청은 그대로 네트워크로 보낸다.
   새 버전은 waiting 상태로 기다렸다가 앱의 "새 버전이 있어요 · 업데이트" 배너를 누르면
   SKIP_WAITING 메시지로 바로 활성화된다. */
var CACHE = 'u-news-shell-v1.1.0';
var SHELL = ['./', './index.html', './manifest.webmanifest', './icon-192.png', './icon-512.png', './apple-touch-icon.png'];

self.addEventListener('install', function (e) {
  e.waitUntil(
    caches.open(CACHE).then(function (c) { return c.addAll(SHELL); })
  );
});

self.addEventListener('activate', function (e) {
  e.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('message', function (e) {
  if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting();
});

self.addEventListener('fetch', function (e) {
  var req = e.request;
  if (req.method !== 'GET') return;
  var url;
  try { url = new URL(req.url); } catch (err) { return; }
  // 같은 사이트(github.io)의 앱 껍데기만 캐시 우선(stale-while-revalidate)
  if (url.origin !== self.location.origin) return;
  e.respondWith(
    caches.match(req, { ignoreSearch: true }).then(function (hit) {
      var net = fetch(req).then(function (res) {
        if (res && res.ok) {
          var copy = res.clone();
          caches.open(CACHE).then(function (c) { c.put(req, copy); });
        }
        return res;
      }).catch(function () { return hit; });
      return hit || net;
    })
  );
});
