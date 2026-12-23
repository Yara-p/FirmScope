// VERSION and FILES are injected by build_pages.py.
const prefix = "firmscope-pages-";
const cacheName = prefix + VERSION;
const root = self.registration.scope;
const urls = FILES.map(path => new URL(path, root).href);

self.addEventListener("install", event => {
  event.waitUntil(caches.open(cacheName).then(cache =>
    cache.addAll(urls.map(url => new Request(url, { cache: "reload" })))).then(() => self.skipWaiting()));
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(key => key.startsWith(prefix) && key !== cacheName).map(key => caches.delete(key))
  )).then(() => self.clients.claim()));
});
self.addEventListener("fetch", event => {
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  url.search = "";
  url.hash = "";
  const key = url.href === root ? new URL("index.html", root).href : url.href;
  if (key.startsWith(root + "reports/") && /^\d{10}\.bin$/.test(key.slice((root + "reports/").length))) {
    event.respondWith(caches.open(cacheName).then(async cache => {
      const saved = await cache.match(key);
      if (saved) return saved;
      const response = await fetch(event.request, { cache: "reload" });
      if (response.ok) await cache.put(key, response.clone()).catch(() => {});
      return response;
    }));
    return;
  }
  if (!urls.includes(key)) return;
  event.respondWith(caches.open(cacheName).then(async cache => (await cache.match(key)) || fetch(event.request)));
});
