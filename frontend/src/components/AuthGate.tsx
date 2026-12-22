import { useTranslation } from "../i18n/language";
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { LogoMark } from "./Logo";
import LanguageSwitch from "./LanguageSwitch";

type Phase = "checking" | "login" | "ok";

// 任何 /api 请求返回 401（登录过期或口令更换）→ 回到登录页；/api/auth/* 自己处理
const nativeFetch = window.fetch.bind(window);
window.fetch = async (input, init) => {
  const res = await nativeFetch(input, init);
  const url = typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
  if (res.status === 401 && url.startsWith("/api") && !url.startsWith("/api/auth/")) {
    window.dispatchEvent(new Event("firmscope-unauthorized"));
  }
  return res;
};

/** 后端启用口令（FIRMSCOPE_PASSWORD）时，先登录再显示应用；未启用则直接放行。 */
export default function AuthGate({ children }: { children: ReactNode }) {
  const tr = useTranslation();
  const [phase, setPhase] = useState<Phase>("checking");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const check = useCallback(async () => {
    try {
      const r = await nativeFetch("/api/auth/status");
      const b = (await r.json()) as { required: boolean; authenticated: boolean };
      setPhase(b.authenticated ? "ok" : "login");
    } catch {
      setPhase("ok"); // 后端不可达：交给各页面自己的错误提示
    }
  }, []);

  useEffect(() => {
    void check();
    const onUnauthorized = () => setPhase("login");
    window.addEventListener("firmscope-unauthorized", onUnauthorized);
    return () => window.removeEventListener("firmscope-unauthorized", onUnauthorized);
  }, [check]);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const password = String(new FormData(e.currentTarget).get("password") ?? "");
    setBusy(true);
    setError(null);
    try {
      const r = await nativeFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });
      if (r.ok) setPhase("ok");
      else setError(((await r.json().catch(() => null)) as { detail?: string } | null)?.detail ?? "登录失败");
    } catch {
      setError("无法连接后端");
    } finally {
      setBusy(false);
    }
  }

  if (phase === "ok") return <>{children}</>;
  if (phase === "checking") return null;
  return (
    <div className="flex min-h-screen items-center justify-center bg-page px-4">
      <div className="absolute right-4 top-4"><LanguageSwitch /></div>
      <form onSubmit={submit} className="w-full max-w-xs space-y-4 rounded-xl border border-line bg-card p-6">
        <div className="flex items-center gap-2 text-ink">
          <LogoMark size={28} />
          <span className="text-lg font-semibold">FirmScope</span>
        </div>
        <input
          name="password"
          type="password"
          autoFocus
          autoComplete="current-password"
          placeholder={tr("口令")}
          className="w-full rounded-md border border-line bg-page px-3 py-2 text-sm text-ink outline-none focus:border-good"
        />
        {error && <div className="text-sm text-bad">{tr(error)}</div>}
        <button
          type="submit"
          disabled={busy}
          className="w-full rounded-md bg-good px-3 py-2 text-sm font-medium text-white disabled:opacity-60"
        >
          {tr("登录")}
        </button>
      </form>
    </div>
  );
}
