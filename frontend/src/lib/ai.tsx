import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

// AI 功能是否可用（分发给朋友，用户 2026-12-15）。后端 GET /api/llm/auth：
// 优先本机官方 Claude Code 的订阅登录；没有时用 backend/.env 里自己的 ANTHROPIC_API_KEY（按用量计费）；都没有则锁住 AI。
// 页面只拿到状态字段，拿不到任何凭据。

export type AiStatus = {
  ready: boolean;
  mode: "subscription" | "api_key" | null;
  reason: "no_cli" | "not_logged_in" | "not_subscription" | "check_failed" | null;
  reason_text: string | null;
  cli_found: boolean;
  cli_path: string | null;
  logged_in: boolean;
  auth_method: string | null;
  subscription: boolean;
  api_key_configured: boolean;
  message: string | null;
  host_os: "windows" | "mac" | "linux";
};

type Ctx = {
  status: AiStatus | null;
  checking: boolean;
  guideOpen: boolean;
  recheck: () => Promise<AiStatus | null>;
  openGuide: () => void;
  closeGuide: () => void;
  /** AI 按钮点击前调用：已就绪返回 true；未就绪打开引导并返回 false（状态未知时放行，由后端兜底） */
  ensure: () => boolean;
};

const AiContext = createContext<Ctx | null>(null);
const NOT_READY_EVENT = "firmscope:ai-not-ready";

export function useAi(): Ctx {
  const c = useContext(AiContext);
  if (!c) throw new Error("useAi 必须在 AiStatusProvider 内使用");
  return c;
}

async function fetchStatus(refresh: boolean): Promise<AiStatus> {
  const res = await fetch(`/api/llm/auth${refresh ? "?refresh=true" : ""}`);
  if (!res.ok) throw new Error(`${res.status}`);
  return (await res.json()) as AiStatus;
}

let hooked = false;

/** 任何 /api 请求返回 503 + code=ai_not_ready（后端兜底拦截）时，弹出登录引导。
 *  各模块有自己的 fetch 封装，这里统一在 fetch 层识别，不改各模块。 */
function installNotReadyHook() {
  if (hooked || typeof window === "undefined") return;
  hooked = true;
  const orig = window.fetch.bind(window);
  window.fetch = async (...args: Parameters<typeof fetch>) => {
    const res = await orig(...args);
    if (res.status === 503) {
      const url = typeof args[0] === "string" ? args[0] : args[0] instanceof URL ? args[0].href : args[0].url;
      if (url.includes("/api/")) {
        res
          .clone()
          .json()
          .then((b: { code?: unknown }) => {
            if (b && b.code === "ai_not_ready") window.dispatchEvent(new Event(NOT_READY_EVENT));
          })
          .catch(() => undefined);
      }
    }
    return res;
  };
}

export function AiStatusProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [checking, setChecking] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);

  const recheck = useCallback(async () => {
    setChecking(true);
    try {
      const s = await fetchStatus(true);
      setStatus(s);
      return s;
    } catch {
      return null;
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    installNotReadyHook();
    fetchStatus(false).then(setStatus, () => undefined);
    const onNotReady = () => {
      setGuideOpen(true);
      void recheck();
    };
    window.addEventListener(NOT_READY_EVENT, onNotReady);
    return () => window.removeEventListener(NOT_READY_EVENT, onNotReady);
  }, [recheck]);

  const value = useMemo<Ctx>(
    () => ({
      status,
      checking,
      guideOpen,
      recheck,
      openGuide: () => setGuideOpen(true),
      closeGuide: () => setGuideOpen(false),
      ensure: () => {
        if (status && !status.ready) {
          setGuideOpen(true);
          return false;
        }
        return true;
      },
    }),
    [status, checking, guideOpen, recheck],
  );
  return <AiContext.Provider value={value}>{children}</AiContext.Provider>;
}

/** 当前页面是否在运行 FirmScope 的这台电脑上打开（只有这时“打开登录窗口”才有意义） */
export function isLocalPage(): boolean {
  return ["localhost", "127.0.0.1", "::1", "[::1]"].includes(window.location.hostname);
}
