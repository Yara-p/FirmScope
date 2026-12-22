const VERSION = "d241cf285e22500c";
const FILES = ["AAPL.json", "apple-touch-icon.png", "assets/index-Dj8zKMZ1.js", "assets/index-prTck-li.css", "CHTR.json", "favicon.ico", "favicon.svg", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "index.html", "manifest.webmanifest", "MSFT.json", "NVDA.json"];
// VERSION and FILES are injected by build_pages.py.
const prefix = "firmscope-pages-";
const cacheName = prefix + VERSION;
const root = self.registration.scope;
const urls = FILES.map(path => new URL(path, root).href);

self.addEventListener("install", event => {
  event.waitUntil(caches.open(cacheName).then(cache =>
    cache.addAll(urls.map(url => new Request(url, { cache: "reload" })))));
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
  const key = url.href === root ? new URL("index.html", root).href : url.href;
  if (!urls.includes(key)) return;
  event.respondWith(caches.open(cacheName).then(async cache => (await cache.match(key)) || fetch(event.request)));
});
