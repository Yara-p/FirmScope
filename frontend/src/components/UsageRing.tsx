import { useTranslation } from "../i18n/language";
import { useCallback, useEffect, useRef, useState } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  fetchAuth,
  fetchLLMSettings,
  fetchUsage,
  fmtTokens,
  refreshSubscription,
  saveLLMSettings,
  startLogin,
  type AuthStatus,
  type LLMSettings,
  type SubWindow,
  type Usage,
  type UsageSum,
} from "../lib/usage";

// 右上角用量圆环（SPEC 6.5）。用户 2026-12-03：显示 Claude 订阅 5 小时窗口的已用百分比（与 claude.ai 一致）。
// 数据来自最近一次调用的 rate_limit_event（官方文档未写明，取不到时退回显示本 App 的 tokens）；
// 只在调用时更新，面板里可“刷新额度”。参考金额是 API 标价估算，订阅用户不按此扣费。

const R = 9;
const C = 2 * Math.PI * R;

/** 当前有效的 5 小时窗口（窗口已重置则视为未知） */
function fiveHour(usage: Usage | null): SubWindow | null {
  const w = usage?.subscription?.windows.find((x) => x.name === "five_hour");
  return w && !w.expired && w.used_ratio !== null ? w : null;
}

function Ring({ usage }: { usage: Usage | null }) {
  const w = fiveHour(usage);
  const used = w?.used_ratio ?? null;
  const paused = !!usage?.pause;
  const warn = paused || (used !== null && used >= (usage?.warn_ratio ?? 0.8));
  const fill = used === null ? 0 : Math.max(0, Math.min(used, 1));
  const color = warn ? "var(--color-bad)" : "var(--color-neutral)";
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden className={usage?.inflight ? "animate-pulse" : ""}>
      <circle cx="12" cy="12" r={R} fill="none" stroke="var(--color-line)" strokeWidth="3" />
      <circle
        cx="12" cy="12" r={R} fill="none" stroke={color} strokeWidth="3" strokeLinecap="round"
        strokeDasharray={`${fill * C} ${C}`} transform="rotate(-90 12 12)"
      />
    </svg>
  );
}

function label(usage: Usage | null): string {
  if (!usage) return "用量";
  if (usage.pause) return "已限流";
  const w = fiveHour(usage);
  if (w) return `${Math.round((w.used_ratio ?? 0) * 100)}%`;
  if (usage.subscription) return "额度待刷新";
  return fmtTokens(usage.window_5h.total_tokens);
}

const fmtTime = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");

function SubscriptionBox({ usage, onRefreshed }: { usage: Usage; onRefreshed: () => void }) {
  const tr = useTranslation();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const sub = usage.subscription;
  const refresh = () => {
    setBusy(true);
    setErr(null);
    refreshSubscription()
      .then(onRefreshed)
      .catch((e: Error) => setErr(e.message))
      .finally(() => setBusy(false));
  };
  return (
    <div className="space-y-1.5 rounded border border-line p-2 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-medium">{tr("Claude 订阅额度")}</span>
        <button type="button" disabled={busy} onClick={refresh} className="text-good hover:underline disabled:opacity-50">
          {tr(busy ? "刷新中…" : "刷新额度")}
        </button>
      </div>
      {!sub ? (
        <div className="text-muted">{tr("还没有额度快照：点“刷新额度”发一次极小调用读取。")}</div>
      ) : (
        <>
          {sub.windows.map((w) => (
            <div key={w.name}>
              <div className="flex justify-between">
                <span>{tr(w.label)}{tr("窗口")}</span>
                <span className="num">
                  {tr(w.expired || w.used_ratio === null ? "已重置，待刷新" : `已用 ${Math.round(w.used_ratio * 100)}%`)}
                </span>
              </div>
              {!w.expired && w.used_ratio !== null && (
                <div className="mt-0.5 h-1.5 rounded bg-neutral-soft">
                  <div
                    className={`h-1.5 rounded ${w.used_ratio >= 0.8 ? "bg-bad" : "bg-good"}`}
                    style={{ width: `${Math.min(100, w.used_ratio * 100)}%` }}
                  />
                </div>
              )}
              <div className="text-[11px] text-muted">{tr("重置时间")} {fmtTime(w.resets_at)}</div>
            </div>
          ))}
          <div className="text-[11px] text-muted">
            {tr("快照时间")} {fmtTime(sub.observed_at)}{tr("（只在调用时更新，含你在 claude.ai 等其他地方的用量）")}
            {tr(sub.overage.status === "rejected" && " · 额外用量（extra usage）未开启，超出额度不会另外扣费")}
            {tr(sub.overage.in_use && " · 正在使用额外用量（会另外扣费）")}
          </div>
        </>
      )}
      {err && <div className="text-bad">{tr("刷新失败：")}{err}</div>}
    </div>
  );
}

function SumRow({ name, s }: { name: string; s: UsageSum }) {
  return (
    <tr>
      <td className="py-0.5 pr-2 text-muted">{name}</td>
      <td className="num pr-2 text-right">{fmtTokens(s.input_tokens)}</td>
      <td className="num pr-2 text-right">{fmtTokens(s.output_tokens)}</td>
      <td className="num pr-2 text-right">{fmtTokens(s.cache_read_tokens + s.cache_creation_tokens)}</td>
      <td className="num pr-2 text-right">{s.calls}</td>
      <td className="num text-right">{s.cost_usd === null ? "—" : `$${s.cost_usd.toFixed(2)}`}</td>
    </tr>
  );
}

function Summary({ usage }: { usage: Usage }) {
  const tr = useTranslation();
  return (
    <table className="w-full text-xs">
      <thead>
        <tr className="text-[11px] text-muted">
          <th className="text-left font-normal" />
          <th className="pr-2 text-right font-normal">{tr("输入")}</th>
          <th className="pr-2 text-right font-normal">{tr("输出")}</th>
          <th className="pr-2 text-right font-normal">{tr("缓存")}</th>
          <th className="pr-2 text-right font-normal">{tr("调用")}</th>
          <th className="text-right font-normal" title={tr("按 API 标价估算；订阅用户不按此扣费")}>{tr("参考金额")}</th>
        </tr>
      </thead>
      <tbody>
        <SumRow name={tr("最近 5 小时")} s={usage.window_5h} />
        <SumRow name={tr("今日")} s={usage.today} />
        <SumRow name={tr("最近 7 天")} s={usage.window_7d} />
      </tbody>
    </table>
  );
}

function AuthBox({ auth, onRefresh }: { auth: AuthStatus | null; onRefresh: () => void }) {
  const tr = useTranslation();
  const [msg, setMsg] = useState<string | null>(null);
  if (!auth) return null;
  const login = () => {
    setMsg(null);
    startLogin()
      .then(() => setMsg("已打开登录窗口：请在弹出的浏览器页面用 Claude 订阅账号登录，完成后点“刷新状态”。"))
      .catch((e: Error) => setMsg(`无法打开登录：${e.message}`));
  };
  return (
    <div className={`rounded border p-2 text-xs ${auth.subscription ? "border-line" : "border-bad bg-bad-soft"}`}>
      {!auth.cli_found ? (
        <div className="text-bad">{auth.message}</div>
      ) : auth.subscription ? (
        <div>{tr("Claude Code 已用订阅账号登录（claude.ai），批量抽取消耗订阅额度。")}</div>
      ) : (
        <div className="space-y-1">
          <div className="text-bad">
            {tr(auth.logged_in
              ? `Claude Code 当前登录方式是 ${auth.auth_method}，不是订阅账号；批量抽取不会运行。`
              : "Claude Code 尚未登录：LLM 抽取需要用你的 Claude 订阅账号登录一次。")}
          </div>
          <button type="button" onClick={login} className="rounded bg-good px-2 py-1 text-white">
            {tr("登录 Claude（订阅账号）")}
          </button>
        </div>
      )}
      <div className="mt-1 flex items-center gap-2 text-muted">
        {auth.cli_path && <span className="truncate" title={auth.cli_path}>CLI：{auth.cli_path}</span>}
        <button type="button" onClick={onRefresh} className="shrink-0 text-good hover:underline">{tr("刷新状态")}</button>
      </div>
      {msg && <div className="mt-1">{msg}</div>}
    </div>
  );
}

/** 模型 / effort 选择（用户 2026-12-08）：只作用于解读、总结、聊天；批量抽取按 yaml 路由 */
function ModelBox({ usage }: { usage: Usage }) {
  const tr = useTranslation();
  const [cfg, setCfg] = useState<LLMSettings | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    fetchLLMSettings().then(setCfg).catch((e: Error) => setErr(e.message));
  }, []);
  if (!cfg) return err ? <div className="text-xs text-bad">{tr("模型设置读取失败：")}{err}</div> : null;
  const save = (model: string | null, effort: string | null) => {
    setErr(null);
    saveLLMSettings(model, effort).then(setCfg).catch((e: Error) => setErr(e.message));
  };
  const label = (id: string) => cfg.models.find((m) => m.id === id)?.label ?? id;
  const last = usage.recent.find((r) => !r.cache_hit && !r.error && !r.rate_limited && cfg.tasks.includes(r.task));
  const sel = "rounded border border-line bg-card px-1.5 py-1 text-xs text-ink";
  return (
    <div className="rounded border border-line p-2 text-xs">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <label className="flex items-center gap-1.5">
          <span className="text-muted">Model</span>
          <select className={sel} value={cfg.model ?? ""} onChange={(e) => save(e.target.value || null, cfg.effort)}>
            <option value="">{tr("默认（")}{label(cfg.default.model)}{tr("）")}</option>
            {cfg.models.map((m) => (
              <option key={m.id} value={m.id}>{tr(m.label)}</option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5">
          <span className="text-muted">Effort</span>
          <select className={sel} value={cfg.effort ?? ""} onChange={(e) => save(cfg.model, e.target.value || null)}>
            <option value="">{tr("默认（")}{cfg.default.effort ?? "—"}{tr("）")}</option>
            {cfg.efforts.map((x) => (
              <option key={x} value={x}>{x}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="mt-1.5 text-[11px] text-muted">
        {tr("作用于解读、总结、聊天；批量抽取不变")}
        {tr(last && ` · 最近实际：${label(last.model)}`)}
      </div>
      {err && <div className="mt-1 text-bad">{tr("保存失败：")}{err}</div>}
    </div>
  );
}

function Panel({ usage, auth, onClose, onRefresh }: { usage: Usage; auth: AuthStatus | null; onClose: () => void; onRefresh: () => void }) {
  const tr = useTranslation();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    ref.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div
      ref={ref}
      tabIndex={-1}
      role="dialog"
      aria-label={tr("LLM 用量详情")}
      className="absolute right-0 top-10 z-30 max-h-[80vh] w-[min(560px,calc(100vw-2rem))] max-sm:fixed max-sm:inset-x-4 max-sm:top-[calc(var(--topbar-h)+0.5rem)] max-sm:max-h-[calc(100dvh-var(--topbar-h)-1rem)] max-sm:w-auto space-y-3 overflow-y-auto rounded-lg border border-line bg-card p-4 shadow-lg outline-none"
    >
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-bold">{tr("LLM 用量")}</h2>
        <button type="button" onClick={onClose} className="text-xs text-muted hover:text-ink">{tr("关闭")}</button>
      </div>
      <AuthBox auth={auth} onRefresh={onRefresh} />
      <ModelBox usage={usage} />
      <SubscriptionBox usage={usage} onRefreshed={onRefresh} />
      {usage.pause && (
        <div role="status" className="rounded border border-bad bg-bad-soft p-2 text-xs text-bad">
          {tr("已限流：批处理暂停，预计恢复")} {usage.pause.resets_at_text ?? new Date(usage.pause.paused_until).toLocaleString()}
          {tr("。恢复后重新运行抽取命令，从断点继续。")}
        </div>
      )}
      <p className="text-[11px] text-muted">{usage.note}{tr("。")}</p>
      <Summary usage={usage} />
      <div className="text-[11px] text-muted">
        {tr("软上限（5 小时）：")}{tr(usage.soft_limit_tokens_5h ? fmtTokens(usage.soft_limit_tokens_5h) : "未设置（config/llm_routing.yaml）")}
        {tr(usage.last_rate_limited_at && ` · 最近一次限流：${new Date(usage.last_rate_limited_at).toLocaleString()}`)}
      </div>
      <div>
        <div className="mb-1 text-xs font-medium">{tr("按天（最近 14 天）")}</div>
        <div className="h-32">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={usage.daily} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
              <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(5)} tick={{ fontSize: 10 }} interval={1} />
              <YAxis tickFormatter={(v: number) => fmtTokens(v)} tick={{ fontSize: 10 }} width={40} />
              <Tooltip formatter={(v) => fmtTokens(Number(v))} />
              <Bar dataKey="input_tokens" stackId="t" name={tr("输入")} fill="var(--color-good)" />
              <Bar dataKey="output_tokens" stackId="t" name={tr("输出")} fill="var(--color-good)" fillOpacity={0.45} />
              <Bar dataKey="cache_tokens" stackId="t" name={tr("缓存")} fill="var(--color-muted)" fillOpacity={0.35} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {[["按任务（7 天）", usage.by_task], ["按模型（7 天）", usage.by_model]].map(([t, rows]) => (
          <div key={t as string}>
            <div className="mb-1 text-xs font-medium">{t as string}</div>
            {(rows as Usage["by_task"]).length === 0 ? (
              <div className="text-xs text-muted">{tr("暂无调用")}</div>
            ) : (
              <ul className="space-y-0.5 text-xs">
                {(rows as Usage["by_task"]).map((r) => (
                  <li key={r.key} className="flex justify-between gap-2">
                    <span className="truncate">{r.key}</span>
                    <span className="num text-muted">{r.calls} {tr("次 ·")} {fmtTokens(r.tokens)}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>
      <div>
        <div className="mb-1 text-xs font-medium">{tr("最近 20 次调用")}</div>
        {usage.recent.length === 0 ? (
          <div className="text-xs text-muted">{tr("暂无调用")}</div>
        ) : (
          <table className="w-full text-[11px]">
            <tbody className="divide-y divide-line">
              {usage.recent.map((r, i) => (
                <tr key={i}>
                  <td className="py-0.5 pr-1 text-muted">{new Date(r.created_at).toLocaleString()}</td>
                  <td className="pr-1">{r.task}</td>
                  <td className="pr-1">{r.ticker}</td>
                  <td className="pr-1 text-muted">{r.model}</td>
                  <td className="num pr-1 text-right">
                    {tr(r.cache_hit ? "命中缓存" : r.rate_limited ? "限流" : r.error ? "失败" : `${fmtTokens(r.input_tokens)} / ${fmtTokens(r.output_tokens)}`)}
                  </td>
                  <td className="num text-right">{r.cost_usd ? `$${r.cost_usd.toFixed(3)}` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

export default function UsageRing() {
  const tr = useTranslation();
  const [usage, setUsage] = useState<Usage | null>(null);
  const [auth, setAuth] = useState<AuthStatus | null>(null);
  const [open, setOpen] = useState(false);
  const [hover, setHover] = useState(false);

  const load = useCallback(() => {
    fetchUsage().then(setUsage).catch(() => setUsage(null));
  }, []);
  const loadAuth = useCallback(() => {
    fetchAuth().then(setAuth).catch(() => setAuth(null));
  }, []);

  useEffect(() => {
    load();
    loadAuth();
    const t = window.setInterval(load, usage?.inflight ? 3000 : 20000);
    // 聊天开始 / 结束时立即刷新（lib/chat.ts 发出）
    window.addEventListener("firmscope:usage-changed", load);
    return () => {
      window.clearInterval(t);
      window.removeEventListener("firmscope:usage-changed", load);
    };
  }, [load, loadAuth, usage?.inflight]);

  const fh = fiveHour(usage);
  const warn = usage?.pause || (fh?.used_ratio != null && fh.used_ratio >= (usage?.warn_ratio ?? 0.8));
  const needLogin = auth !== null && !auth.subscription;
  return (
    <div className="relative" onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
      <button
        type="button"
        onClick={() => {
          setOpen((v) => !v);
          load();
          loadAuth();
        }}
        onFocus={() => setHover(true)}
        onBlur={() => setHover(false)}
        aria-expanded={open}
        aria-label={tr(`Claude 订阅额度：${label(usage)}${needLogin ? "；Claude 未登录" : ""}，点击查看详情`)}
        className={`flex items-center gap-1.5 rounded px-1.5 py-1 text-xs hover:bg-neutral-soft ${warn ? "text-bad" : "text-muted"}`}
      >
        <Ring usage={usage} />
        <span className="num hidden sm:inline">{tr(label(usage))}</span>
        {warn && !usage?.pause && <span className="hidden lg:inline">{tr("接近上限")}</span>}
        {needLogin && <span className="hidden rounded bg-bad-soft px-1 text-bad lg:inline">{tr("未登录")}</span>}
      </button>
      {hover && !open && usage && (
        <div role="tooltip" className="absolute right-0 top-10 z-30 w-80 max-sm:fixed max-sm:inset-x-4 max-sm:top-[calc(var(--topbar-h)+0.5rem)] max-sm:w-auto rounded-lg border border-line bg-card p-3 shadow-lg">
          <Summary usage={usage} />
          <div className="mt-1 text-[11px] text-muted">
            {tr("按后端：")}{Object.entries(usage.window_7d.by_provider).map(([k, v]) => `${k} ${fmtTokens(v)}`).join("，") || "暂无"}
            {tr(usage.last_rate_limited_at && ` · 最近限流 ${new Date(usage.last_rate_limited_at).toLocaleString()}`)}
          </div>
          <div className="mt-1 text-[11px] text-muted">
            {tr(fiveHour(usage)
              ? `订阅 5 小时窗口已用 ${Math.round((fiveHour(usage)!.used_ratio ?? 0) * 100)}%（快照 ${fmtTime(usage.subscription!.observed_at)}）。`
              : "订阅额度待刷新。")}
            {tr("上表为本 App 用量，参考金额按 API 标价估算。点击查看详情。")}
          </div>
        </div>
      )}
      {open && usage && <Panel usage={usage} auth={auth} onClose={() => setOpen(false)} onRefresh={() => { load(); loadAuth(); }} />}
    </div>
  );
}
