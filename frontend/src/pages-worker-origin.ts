// HTTPS Worker in the public build. Loopback previews may use their own local adapter.
const origin:string=import.meta.env.VITE_FIRMSCOPE_AI_ORIGIN??"https://firmscope-overview.yara-p-apps.workers.dev";
export const workerOrigin=/^https:\/\/firmscope-overview\.[a-z0-9-]+\.workers\.dev$/.test(origin) ||
  (origin==="/FirmScope/ai" && location.hostname==="127.0.0.1")?origin:"";
