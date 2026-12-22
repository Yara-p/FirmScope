import { useTranslation } from "../i18n/language";
import { useEffect, useState } from "react";
import { fetchChecks, formatCheckValue, formatDiff, rerunChecks, type CheckRow, type ChecksPage } from "../lib/checks";
import ErrorNotice from "./ErrorNotice";

// 阶段 8 数据复核模块（SPEC 5.4）：全部规则判断，不用 LLM。默认只列有差异的条目，全部明细可展开。

const TONE: Record<string, string> = {
  ok: "text-good",
  basis: "text-ink",
  mismatch: "text-bad font-medium",
  not_covered: "text-muted",
  unavailable: "text-muted",
};
const ICON: Record<string, string> = { ok: "✓", basis: "✓", mismatch: "⚠", not_covered: "—", unavailable: "—" };

// 两列数值都写明出处：跨来源 / 股价用各自数据源名；内部勾稽两边都来自 SEC XBRL（报告值 vs 由其他科目推算）。
const srcA = (r: CheckRow) => (r.check_type === "internal" ? "SEC XBRL 报告值" : r.primary_source);
const srcB = (r: CheckRow) => (r.check_type === "internal" ? "SEC XBRL 推算" : (r.compare_source ?? "—"));

function Rows({ rows, a, b }: { rows: CheckRow[]; a?: string; b?: string }) {
  const tr = useTranslation();
  // 不给 a / b（混合列表）时，每格自己标出处
  const mixed = !a || !b;
  return (
    <div className="overflow-x-auto rounded-lg border border-line bg-card">
      <table className="w-full min-w-[640px] text-xs">
        <thead>
          <tr className="border-b border-line text-muted">
            <th className="px-3 py-1.5 text-left font-normal">Item</th>
            <th className="px-3 py-1.5 text-left font-normal">Period</th>
            <th className="px-3 py-1.5 text-right font-normal">{tr(mixed ? "数值" : a)}</th>
            <th className="px-3 py-1.5 text-right font-normal">{tr(mixed ? "对照" : b)}</th>
            <th className="px-3 py-1.5 text-right font-normal">{tr("差异")}</th>
            <th className="px-3 py-1.5 text-left font-normal">{tr("结果")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line align-top last:border-0">
              <td className="px-3 py-1.5">{r.name}</td>
              <td className="num px-3 py-1.5 text-muted">{r.period_label}</td>
              <td className="num px-3 py-1.5 text-right">
                {formatCheckValue(r.primary_value, r.unit)}
                {mixed && <div className="text-[10px] text-muted">{srcA(r)}</div>}
              </td>
              <td className="num px-3 py-1.5 text-right">
                {formatCheckValue(r.compare_value, r.unit)}
                {mixed && <div className="text-[10px] text-muted">{srcB(r)}</div>}
              </td>
              <td className="num px-3 py-1.5 text-right text-muted">{formatDiff(r)}</td>
              <td className={`px-3 py-1.5 ${TONE[r.status]}`}>
                {ICON[r.status]} {tr(r.status_label)}
                {r.status !== "ok" && r.reason && <div className="font-normal text-muted">{r.reason}</div>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Group({ title, rows, a, b, showAll }: { title: string; rows: CheckRow[]; a: string; b: string; showAll: boolean }) {
  const tr = useTranslation();
  const real = rows.filter((r) => r.check_id !== "_coverage");
  if (!real.length) return null;
  const shown = showAll ? real : real.filter((r) => r.status !== "ok");
  const ok = real.filter((r) => r.status === "ok").length;
  return (
    <div className="space-y-1.5">
      <h3 className="text-[11px] font-medium tracking-wide text-muted">
        {title}
        <span className="num ml-2 font-normal">
          {ok}/{real.length} ✓
        </span>
      </h3>
      {shown.length ? <Rows rows={shown} a={a} b={b} /> : <div className="text-xs text-muted">{tr("全部一致")}</div>}
    </div>
  );
}

export default function DataChecksModule({ ticker, onRerun }: { ticker: string; onRerun?: () => void }) {
  const tr = useTranslation();
  const [page, setPage] = useState<ChecksPage | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    let alive = true;
    setPage(null);
    setError(null);
    fetchChecks(ticker)
      .then((p) => alive && setPage(p))
      .catch((e: Error) => alive && setError(e));
    return () => {
      alive = false;
    };
  }, [ticker]);

  const rerun = () => {
    setBusy(true);
    setError(null);
    rerunChecks(ticker)
      .then((p) => {
        setPage(p);
        onRerun?.();
      })
      .catch((e: Error) => setError(e))
      .finally(() => setBusy(false));
  };

  if (error && !page) return <ErrorNotice error={error} onRetry={rerun} />;
  if (!page) return <div className="text-sm text-muted">{tr("复核中…")}</div>;

  const c = page.counts;
  const mism = [...page.cross_source, ...page.price, ...page.internal].filter((r) => r.status === "mismatch");
  const stale = page.freshness.filter((f) => f.status !== "ok");

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        <span className="text-good">{tr("✓ 一致")} {c.ok ?? 0}</span>
        <span>{tr("口径不同")} {c.basis ?? 0}</span>
        <span className={c.mismatch ? "font-medium text-bad" : "text-muted"}>{tr("⚠ 需要核对")} {c.mismatch ?? 0}</span>
        <span className={page.stale_count ? "font-medium text-bad" : "text-muted"}>{tr("过期数据")} {page.stale_count}</span>
        <span className="text-xs text-muted">
          {tr(page.checked_at && `复核于 ${page.checked_at.replace("T", " ")}`)}
          {page.run_filing && (
            <>
              {tr(" · 基于 ")}
              <a href={page.run_filing.url ?? undefined} target="_blank" rel="noreferrer" className="text-good underline">
                {page.run_filing.form} {page.run_filing.filing_date}
              </a>
            </>
          )}
        </span>
        <span className="ml-auto flex gap-2">
          <button
            type="button"
            onClick={() => setShowAll((v) => !v)}
            className="rounded border border-line px-2 py-0.5 text-xs text-muted hover:text-ink"
          >
            {tr(showAll ? "仅看差异" : "显示全部")}
          </button>
          <button
            type="button"
            onClick={rerun}
            disabled={busy}
            title={tr("重新请求 FMP（约 7 次调用，免费档每天 250 次）后重算")}
            className="rounded border border-line px-2 py-0.5 text-xs text-muted hover:text-ink disabled:opacity-50"
          >
            {tr(busy ? "复核中…" : "重跑复核")}
          </button>
        </span>
      </div>
      {error && <ErrorNotice error={error} onRetry={rerun} />}
      {page.coverage && <div className="text-xs text-muted">{page.coverage}{tr("，仅做内部勾稽")}</div>}

      {mism.length > 0 && (
        <div className="space-y-1.5">
          <h3 className="text-[11px] font-medium tracking-wide text-bad">{tr("需要核对")}</h3>
          <Rows rows={mism} />
        </div>
      )}

      <Group title="SEC XBRL vs FMP" rows={page.cross_source} a="SEC XBRL" b="FMP" showAll={showAll} />
      <Group title="Stock Price · Alpha Vantage vs FMP" rows={page.price} a="Alpha Vantage" b="FMP" showAll={showAll} />
      <Group title="Internal Reconciliation" rows={page.internal} a={tr("SEC XBRL 报告值")} b={tr("SEC XBRL 推算")} showAll={showAll} />

      <div className="space-y-1.5">
        <h3 className="text-[11px] font-medium tracking-wide text-muted">
          Data Freshness
          {stale.length === 0 && <span className="ml-2 font-normal">{tr("全部最新")}</span>}
        </h3>
        <ul className="grid gap-x-6 gap-y-0.5 text-xs sm:grid-cols-2">
          {(showAll ? page.freshness : page.freshness.filter((f) => f.status !== "ok" || !f.key.startsWith("damodaran:"))).map(
            (f) => (
              <li key={f.key} className="flex gap-2">
                <span className="min-w-0 flex-1 truncate" title={tr(f.label)}>
                  {f.url ? (
                    <a href={f.url} target="_blank" rel="noreferrer" className="hover:underline">
                      {tr(f.label)}
                    </a>
                  ) : (
                    f.label
                  )}
                </span>
                <span className="num text-muted">{f.as_of ?? "—"}</span>
                <span
                  className={f.status === "stale" ? "font-medium text-bad" : f.status === "ok" ? "text-good" : "text-muted"}
                  title={[f.rule, f.reason, f.note].filter(Boolean).join("；")}
                >
                  {tr(f.status_label)}
                </span>
              </li>
            ),
          )}
        </ul>
        {!showAll && page.freshness.some((f) => f.key.startsWith("damodaran:")) && (
          <div className="text-[11px] text-muted">
            {tr("Damodaran 数据集")} {page.freshness.filter((f) => f.key.startsWith("damodaran:")).length} {tr("个，发布于")}{" "}
            {[...new Set(page.freshness.filter((f) => f.key.startsWith("damodaran:")).map((f) => f.as_of))].join("、")}
          </div>
        )}
      </div>
    </div>
  );
}
