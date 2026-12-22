import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import "./index.css";
import { initTheme } from "./lib/theme";
import AuthGate from "./components/AuthGate";
import AiGuide from "./components/AiGuide";
import { AiStatusProvider } from "./lib/ai";
import Layout from "./components/Layout";
import HomePage from "./pages/HomePage";
import CompanyPage from "./pages/CompanyPage";

// 阶段 8 性能：独立行业页按需加载
const IndustryPage = lazy(() => import("./pages/IndustryPage"));

initTheme();

// PWA：仅生产构建注册（开发时 Vite 不需要）
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  window.addEventListener("load", () => void navigator.serviceWorker.register("/sw.js"));
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthGate>
    <AiStatusProvider>
    <AiGuide />
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<HomePage />} />
          <Route path="company/:ticker" element={<CompanyPage />} />
          <Route path="company/:ticker/:tab" element={<CompanyPage />} />
          <Route
            path="industry/:industryId"
            element={
              <Suspense fallback={<div className="text-sm text-muted">加载中…</div>}>
                <IndustryPage />
              </Suspense>
            }
          />
        </Route>
      </Routes>
    </BrowserRouter>
    </AiStatusProvider>
    </AuthGate>
  </StrictMode>,
);
