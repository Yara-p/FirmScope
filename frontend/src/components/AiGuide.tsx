import { useTranslation } from "../i18n/language";
import { useEffect, useRef, useState } from "react";
import { startLogin } from "../lib/usage";
import { isLocalPage, useAi } from "../lib/ai";

// 首次使用的 Claude 登录引导（用户 2026-12-15）：未登录时 AI 功能锁住，这里说明怎么用自己的账号开启。
// FirmScope 不经手任何凭据：登录在官方 Claude Code / 浏览器里由用户本人完成，这里只读取登录状态。

const INSTALL_DOC = "https://code.claude.com/docs/en/setup";

function Cmd({ children }: { children: string }) {
  const tr = useTranslation();
  const [copied, setCopied] = useState(false);
  return (
    <div className="mt-1 flex items-center gap-2 rounded border border-line bg-page px-2 py-1 font-mono text-xs">
      <code className="min-w-0 flex-1 break-all">{children}</code>
      <button
        type="button"
        className="shrink-0 text-good hover:underline"
        onClick={() =>
          navigator.clipboard?.writeText(children).then(() => {
            setCopied(true);
            window.setTimeout(() => setCopied(false), 1500);
          })
        }
      >
        {tr(copied ? "已复制" : "复制")}
      </button>
    </div>
  );
}

function Guide() {
  const tr = useTranslation();
  const { status, checking, recheck, closeGuide } = useAi();
  const [msg, setMsg] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closeGuide();
    window.addEventListener("keydown", onKey);
    ref.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [closeGuide]);

  const local = isLocalPage();
  const os = status?.host_os ?? (/Mac/i.test(navigator.userAgent) ? "mac" : "windows");
  const mac = os !== "windows";
  const login = () => {
    setMsg(null);
    startLogin()
      .then(() => setMsg("已在电脑上打开登录窗口：按提示在浏览器里登录，完成后点“重新检测”。"))
      .catch((e: Error) => setMsg(`无法打开：${e.message}`));
  };
  const check = () => {
    setMsg(null);
    void recheck().then((s) => {
      if (s?.ready) setMsg(s.mode === "api_key" ? "已开启（API key，按用量计费）" : "已开启");
      else if (s) setMsg(`仍未开启：${s.reason_text ?? "未知原因"}`);
      else setMsg("检测失败：后端没有响应");
    });
  };

  const ready = status?.ready;
  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/40 p-4" onClick={closeGuide}>
      <div
        ref={ref}
        tabIndex={-1}
        role="dialog"
        aria-label={tr("开启 AI 功能")}
        onClick={(e) => e.stopPropagation()}
        className="max-h-[calc(100dvh-2rem)] w-[min(520px,100%)] space-y-3 overflow-y-auto rounded-lg border border-line bg-card p-4 text-sm shadow-lg outline-none"
      >
        <div className="flex items-center justify-between">
          <h2 className="font-bold">{tr("开启 AI 功能")}</h2>
          <button type="button" onClick={closeGuide} className="text-xs text-muted hover:text-ink">
            {tr("关闭")}
          </button>
        </div>

        <div className={`rounded border p-2 text-xs ${ready ? "border-line" : "border-bad bg-bad-soft text-bad"}`}>
          {tr(!status
            ? "正在读取状态…"
            : ready
              ? status.mode === "api_key"
                ? "已开启：使用你在 backend/.env 填的 Anthropic API key，按用量计费"
                : "已开启：使用你的 Claude 订阅"
              : `未开启：${status.reason_text ?? "Claude 未就绪"}`)}
        </div>

        <p className="text-xs text-muted">
          {tr("解读、总结、聊天需要 Claude。用你自己的 Claude 订阅（Pro / Max），在运行 FirmScope 的电脑上登录一次。 SEC 数据、指标、红旗不需要登录。")}
        </p>

        <ol className="space-y-3">
          <li>
            <div className="font-medium">{tr("1. 安装 Claude Code")}</div>
            <div className="text-xs text-muted">
              {tr(!local && "在运行 FirmScope 的电脑上，")}
              {tr(mac ? "打开“终端”，运行：" : "打开 PowerShell，运行：")}
            </div>
            <Cmd>{mac ? "curl -fsSL https://claude.ai/install.sh | bash" : "irm https://claude.ai/install.ps1 | iex"}</Cmd>
            <div className="mt-1 text-xs text-muted">
              {tr(status?.cli_found ? "已检测到 Claude Code ✓" : "未检测到")} ·{" "}
              <a href={INSTALL_DOC} target="_blank" rel="noreferrer" className="text-good hover:underline">
                {tr("官方安装说明")}
              </a>
            </div>
          </li>
          <li>
            <div className="font-medium">{tr("2. 登录你的 Claude 账号")}</div>
            <div className="text-xs text-muted">{tr("在终端运行下面的命令，按提示在浏览器里登录：")}</div>
            <Cmd>claude</Cmd>
            {local && status?.cli_found && !status.subscription && (
              <button type="button" onClick={login} className="mt-2 rounded bg-good px-2 py-1 text-xs text-white">
                {tr("打开登录窗口")}
              </button>
            )}
            {status?.logged_in && !status.subscription && (
              <div className="mt-1 text-xs text-bad">
                {tr("当前登录方式是")} {tr(status.auth_method ?? "未知")}{tr("，不是 Claude 订阅：在终端运行 claude，输入 /login 换成订阅账号。")}
              </div>
            )}
          </li>
          <li>
            <div className="font-medium">{tr("3. 回到这里")}</div>
            <button
              type="button"
              disabled={checking}
              onClick={check}
              className="mt-1 rounded border border-good px-2 py-1 text-xs text-good disabled:opacity-50"
            >
              {tr(checking ? "检测中…" : "重新检测")}
            </button>
          </li>
        </ol>

        {msg && <div className="text-xs">{msg}</div>}

        <details className="text-xs text-muted">
          <summary className="cursor-pointer">{tr("没有 Claude 订阅？")}</summary>
          <div className="mt-1 space-y-1">
            <div>
              {tr("在 FirmScope 文件夹的")} <code>backend/.env</code> {tr("里填自己的 Anthropic API key，然后重启 FirmScope。按用量计费，费用记在你的 API 账户。")}
            </div>
            <Cmd>{tr("ANTHROPIC_API_KEY=你的key")}</Cmd>
          </div>
        </details>

        <p className="text-[11px] text-muted">{tr("FirmScope 只读取登录状态，不接触你的账号密码或令牌。")}</p>
      </div>
    </div>
  );
}

/** 全局：未开启（或在用 API key 计费）时底部居中一个小标签；任何 AI 按钮被拦下时弹出引导 */
export default function AiGuide() {
  const tr = useTranslation();
  const { status, guideOpen, openGuide } = useAi();
  const showPill = status && (!status.ready || status.mode === "api_key");
  return (
    <>
      {showPill && !guideOpen && (
        <button
          type="button"
          onClick={openGuide}
          className={`fixed bottom-[calc(env(safe-area-inset-bottom)+0.75rem)] left-1/2 z-[45] -translate-x-1/2 flex items-center gap-1.5 rounded-full border bg-card px-3 py-1 text-xs shadow ${
            status.ready ? "border-line text-muted" : "border-bad text-bad"
          }`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${status.ready ? "bg-muted" : "bg-bad"}`} />
          {tr(status.ready ? "AI · API key 计费" : "AI 未开启")}
        </button>
      )}
      {guideOpen && <Guide />}
    </>
  );
}
