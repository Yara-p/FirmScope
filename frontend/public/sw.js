// FirmScope service worker（需要 HTTPS，例如 tailscale serve；http 下浏览器不会注册）
// 不缓存数据：数据始终来自本机后端。只预存一个离线页：打开 App 时连不上电脑，就显示它，而不是浏览器的错误页。
const CACHE = "firmscope-offline-v2";
const OFFLINE = "/offline.html";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.add(new Request(OFFLINE, { cache: "reload" }))).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("firmscope-offline-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

// 只处理页面导航：先走网络，失败（电脑关机 / 睡眠 / Tailscale 没连）时返回离线页
self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return;
  e.respondWith(fetch(e.request).catch(() => caches.match(OFFLINE)));
});
