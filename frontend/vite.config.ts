import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// 不引入 @types/node，只读这一个环境变量
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};
const apiPort = env.FIRMSCOPE_API_PORT ?? "8000";

export default defineConfig(({ mode }) => ({
  base: mode === "pages" ? "/FirmScope/" : "/",
  build: { outDir: mode === "pages" ? "dist-pages" : "dist" },
  plugins: [react(), tailwindcss(), mode === "pages" && {
    name: "firmscope-public-entry",
    transformIndexHtml: {
      order: "pre",
      handler: (html: string) => html.replace("/src/main.tsx", "/src/pages-entry.tsx")
        .replace(/<link\s+[^>]*href="https:\/\/fonts\.[^>]*>/g, ""),
    },
  }],
  server: {
    port: 5173,
    // 前端只访问 /api，由 Vite 代理到后端；密钥永远留在后端
    // FIRMSCOPE_API_PORT：本机 8000 被占用时，指向另起的后端端口
    proxy: { "/api": `http://127.0.0.1:${apiPort}` },
  },
}));
