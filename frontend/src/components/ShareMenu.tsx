import { useTranslation } from "../i18n/language";
import { useEffect, useRef, useState } from "react";
import { LogoMark } from "./Logo";

// 右上角分享（用户 2026-12-08）：① 创建桌面快捷方式（浏览器“安装为应用”，图标 = 左上角标识）；
// ② 系统分享面板 / 各社交应用 / 邮件 / 复制链接。只拼分享链接，不调用任何外部接口。

type InstallPrompt = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: "accepted" | "dismissed" }> };

// beforeinstallprompt 可能在组件挂载前触发：模块加载时就开始监听
let deferred: InstallPrompt | null = null;
const listeners = new Set<() => void>();
if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferred = e as InstallPrompt;
    listeners.forEach((f) => f());
  });
  window.addEventListener("appinstalled", () => {
    deferred = null;
    listeners.forEach((f) => f());
  });
}

const standalone = () =>
  window.matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;

const isIOS = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

const LOCAL = /^(localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)$/;

type Target = { name: string; color: string; href: (url: string, text: string) => string };
const e = encodeURIComponent;
const TARGETS: Target[] = [
  { name: "微信", color: "#07c160", href: () => "" }, // 微信没有网页分享链接：复制链接后粘贴
  { name: "微博", color: "#e6162d", href: (u, t) => `https://service.weibo.com/share/share.php?url=${e(u)}&title=${e(t)}` },
  { name: "X", color: "var(--color-ink)", href: (u, t) => `https://twitter.com/intent/tweet?url=${e(u)}&text=${e(t)}` },
  { name: "Facebook", color: "#1877f2", href: (u) => `https://www.facebook.com/sharer/sharer.php?u=${e(u)}` },
  { name: "LinkedIn", color: "#0a66c2", href: (u) => `https://www.linkedin.com/sharing/share-offsite/?url=${e(u)}` },
  { name: "WhatsApp", color: "#25d366", href: (u, t) => `https://wa.me/?text=${e(`${t} ${u}`)}` },
  { name: "Telegram", color: "#229ed9", href: (u, t) => `https://t.me/share/url?url=${e(u)}&text=${e(t)}` },
  { name: "Reddit", color: "#ff4500", href: (u, t) => `https://www.reddit.com/submit?url=${e(u)}&title=${e(t)}` },
  { name: "邮件", color: "#667085", href: (u, t) => `mailto:?subject=${e(t)}&body=${e(`${t}\n${u}`)}` },
];

function shareText() {
  const h1 = document.querySelector("main h1")?.textContent?.trim();
  return h1 ? `FirmScope · ${h1}` : "FirmScope";
}

export default function ShareMenu() {
  const tr = useTranslation();
  const [open, setOpen] = useState(false);
  const [, force] = useState(0);
  const [copied, setCopied] = useState<string | null>(null);
  const [hint, setHint] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const f = () => force((n) => n + 1);
    listeners.add(f);
    return () => void listeners.delete(f);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onDown = (ev: PointerEvent) => !box.current?.contains(ev.target as Node) && setOpen(false);
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && setOpen(false);
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const url = typeof window !== "undefined" ? window.location.href : "";
  const local = typeof window !== "undefined" && LOCAL.test(window.location.hostname);
  const canNative = typeof navigator !== "undefined" && typeof navigator.share === "function";
  const installed = typeof window !== "undefined" && standalone();

  const input = useRef<HTMLInputElement>(null);
  const copy = async (label: string) => {
    let ok = false;
    try {
      await navigator.clipboard.writeText(url);
      ok = true;
    } catch {
      // http 局域网/Tailscale 地址不是安全上下文，没有 clipboard API：退回选中输入框 + execCommand
      const el = input.current;
      if (el) {
        el.focus();
        el.select();
        ok = document.execCommand("copy");
      }
    }
    setCopied(ok ? label : "复制失败，请手动复制上面的链接");
    window.setTimeout(() => setCopied(null), 2000);
  };

  const install = async () => {
    if (!deferred) return setHint(true);
    await deferred.prompt();
    await deferred.userChoice.catch(() => null);
    deferred = null;
    force((n) => n + 1);
  };

  const native = async () => {
    try {
      await navigator.share({ title: shareText(), text: shareText(), url });
    } catch {
      /* 用户取消 */
    }
  };

  return (
    <div ref={box} className="relative">
      <button
        type="button"
        onClick={() => {
          setOpen((v) => !v);
          setHint(false);
        }}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={tr("分享")}
        title={tr("分享 / 创建桌面快捷方式")}
        className={`grid h-8 w-8 place-items-center rounded-lg border border-line bg-card text-muted shadow-[var(--sh-1)] transition-colors hover:text-ink ${
          open ? "text-ink" : ""
        }`}
      >
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M12 3v12M7 8l5-5 5 5" />
          <path d="M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6" />
        </svg>
      </button>

      {open && (
        <div
          role="dialog"
          aria-label={tr("分享")}
          className="absolute right-0 top-[calc(100%+0.5rem)] z-50 w-[min(20rem,calc(100vw-2rem))] rounded-xl border border-line bg-card p-3 text-sm shadow-[var(--sh-2)]"
        >
          {/* 桌面快捷方式 */}
          <div className="text-[11px] text-muted">{tr("桌面快捷方式")}</div>
          <div className="mt-1.5 flex items-center gap-3 rounded-lg bg-neutral-soft p-2.5">
            <LogoMark size={36} />
            <div className="min-w-0 flex-1">
              <div className="font-medium">FirmScope</div>
              <div className="text-[11px] text-muted">{tr(installed ? "已安装" : "独立窗口打开，图标同左上角")}</div>
            </div>
            {!installed && (
              <button type="button" onClick={install} className="fs-tab-on shrink-0 rounded-lg px-3 py-1.5 text-xs font-semibold">
                {tr("创建")}
              </button>
            )}
          </div>
          {hint && (
            <div className="mt-1.5 text-[11px] leading-relaxed text-muted">
              {tr(isIOS()
                ? "Safari：分享按钮 → 添加到主屏幕。"
                : "浏览器菜单 → “将此站点作为应用安装 / 安装 FirmScope”。Windows 也可运行 scripts\\create-shortcut.ps1。")}
            </div>
          )}

          {/* 分享 */}
          <div className="mt-3 flex items-baseline justify-between">
            <span className="text-[11px] text-muted">{tr("分享")}</span>
            {local && <span className="text-[11px] text-bad">{tr("本机地址，他人无法打开")}</span>}
          </div>
          {canNative && (
            <button
              type="button"
              onClick={native}
              className="mt-1.5 w-full rounded-lg border border-line px-3 py-1.5 text-left text-xs hover:bg-neutral-soft"
            >
              {tr("系统分享…")}<span className="ml-1 text-muted">{tr("（信息、邮件、已装应用）")}</span>
            </button>
          )}
          <div className="mt-1.5 grid grid-cols-3 gap-1.5">
            {TARGETS.map((t) => {
              const cls = "flex items-center gap-1.5 rounded-lg border border-line px-2 py-1.5 text-xs hover:bg-neutral-soft";
              const dot = <span aria-hidden className="h-2 w-2 shrink-0 rounded-full" style={{ background: t.color }} />;
              return t.name === "微信" ? (
                <button key={t.name} type="button" onClick={() => copy("已复制，打开微信粘贴")} className={cls}>
                  {dot}
                  {tr(t.name)}
                </button>
              ) : (
                <a key={t.name} href={t.href(url, shareText())} target="_blank" rel="noreferrer noopener" className={cls}>
                  {dot}
                  {tr(t.name)}
                </a>
              );
            })}
          </div>
          <div className="mt-2 flex items-center gap-1.5">
            <input
              ref={input}
              readOnly
              value={url}
              onFocus={(ev) => ev.currentTarget.select()}
              aria-label={tr("页面链接")}
              className="num min-w-0 flex-1 rounded-lg border border-line bg-page px-2 py-1 text-[11px] text-muted outline-none"
            />
            <button type="button" onClick={() => copy("已复制链接")} className="shrink-0 rounded-lg border border-line px-2.5 py-1 text-xs hover:bg-neutral-soft">
              {tr("复制")}
            </button>
          </div>
          {copied && <div className="mt-1.5 text-[11px] text-good">{copied}</div>}
        </div>
      )}
    </div>
  );
}
