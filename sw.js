const VERSION = "169196c95f900abc";
const FILES = [".nojekyll", "apple-touch-icon.png", "assets/index-_JfiQZED.css", "assets/index-BIZTvDpB.js", "assets/risks.zh-DFf4A16E.js", "directory.json", "favicon.ico", "favicon.svg", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "index.html", "manifest.webmanifest", "reports/0000320193.bin", "reports/0000789019.bin", "reports/0001045810.bin", "reports/0001091667.bin"];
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
  const report = key.startsWith(root + "reports/") && /^\d{10}\.bin$/.test(key.slice((root + "reports/").length));
  if (report || key === root+"directory.json" || key === root+"index.html") {
    event.respondWith(caches.open(cacheName).then(async cache => {
      try {
        const response = await fetch(event.request, { cache: "no-cache", signal: AbortSignal.timeout(15000) });
        if (!response.ok) throw Error("Update unavailable");
        await cache.put(key,response.clone()).catch(()=>{});
        return response;
      } catch (error) {
        const cached = await cache.match(key);
        if (!cached) throw error;
        const headers = new Headers(cached.headers);
        headers.set("X-FirmScope-Offline","1");
        return new Response(cached.body, {headers});
      }
    }));
    return;
  }
  if (!urls.includes(key)) return;
  event.respondWith(caches.open(cacheName).then(async cache => (await cache.match(key)) || fetch(event.request)));
});
