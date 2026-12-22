import { useTranslation } from "../../i18n/language";
import { Fragment, useState } from "react";
import { useInfoSet } from "../InfoExpand";
import { formatShort, formatValue, upDown } from "../../lib/format";
import { SIGNAL_CLS, type HistWindow, type ValMetric } from "../../lib/valuation";
import { InfoButton } from "./Section";

// 1 估值指标（用户 2026-12-06 重新设计）：按组排成表格，每行 = 当前值 | 自身历史位置 | 行业对比；
// 期间、公式、怎么看都收进每行的 ⓘ。颜色：蓝 = 对买入有利（相对便宜），灰 = 正常，橙 = 不利。

type Win = "5y" | "3y";

function Chip({ s }: { s: { signal: keyof typeof SIGNAL_CLS; text: string } | null | undefined }) {
  if (!s) return null;
  return <span className={`whitespace-nowrap rounded px-1.5 py-0.5 text-[11px] ${SIGNAL_CLS[s.signal]}`}>{s.text}</span>;
}

/** 自身历史区间条：按数值大小从左到右（Min → Max）；浅色 = 10–90 分位，竖线 = 中位数，圆点 = 当前（颜色：蓝 = 对买入有利，橙 = 不利） */
function HistBar({ m, w }: { m: ValMetric; w: HistWindow }) {
  const tr = useTranslation();
  const v = m.current.value;
  const s = w.stats;
  if (!s || v === null) return <span className="text-[11px] text-muted">{tr(w.unavailable_reason ?? "无历史")}</span>;
  const lo = Math.min(s.min, v);
  const hi = Math.max(s.max, v);
  const pos = (x: number) => (hi === lo ? 50 : ((x - lo) / (hi - lo)) * 100);
  const a = pos(s.low);
  const b = pos(s.high);
  const dot = w.signal?.signal === "cheap" ? "bg-good" : w.signal?.signal === "expensive" ? "bg-bad" : "bg-neutral";
  return (
    <div className="min-w-0">
      <div className="relative h-1.5 rounded-full bg-neutral-soft" aria-hidden>
        <div className="absolute h-1.5 rounded-full bg-neutral/25" style={{ left: `${a}%`, width: `${Math.max(b - a, 1)}%` }} />
        <div className="absolute -top-0.5 h-2.5 w-px bg-muted" style={{ left: `${pos(s.median)}%` }} />
        <div className={`absolute -top-1 h-3.5 w-3.5 -translate-x-1/2 rounded-full border-2 border-card shadow ${dot}`} style={{ left: `${pos(v)}%` }} />
      </div>
      <div className="num mt-1 flex justify-between text-[10px] text-muted">
        <span>Min {tr(formatShort(s.min, m.unit))}</span>
        <span>Median {tr(formatShort(s.median, m.unit))}</span>
        <span>Max {tr(formatShort(s.max, m.unit))}</span>
      </div>
    </div>
  );
}

/** ⓘ：是什么 → 公式 → 高 / 低说明什么 → 现在的值 → 意味着什么 */
function Detail({ m, win }: { m: ValMetric; win: Win }) {
  const tr = useTranslation();
  const ex = m.explain;
  const r = m.reading?.[win];
  return (
    <div className="space-y-1.5 text-xs leading-relaxed">
      {ex && (
        <>
          <div>
            <span className="font-medium">{tr("是什么：")}</span>
            {ex.meaning}
          </div>
          <div>
            <span className="font-medium">{tr("公式：")}</span>
            <span className="num">{tr(m.formula)}</span>
          </div>
          <div>
            <span className="font-medium">{tr("数值高：")}</span>
            {ex.high}
          </div>
          <div>
            <span className="font-medium">{tr("数值低：")}</span>
            {ex.low}
          </div>
        </>
      )}
      {r && (
        <div className="rounded bg-card px-2 py-1.5">
          <div>
            <span className="font-medium">{tr("现在：")}</span>
            {r.now}
          </div>
          {r.implies && (
            <div>
              <span className="font-medium">{tr("意味着：")}</span>
              {r.implies}
            </div>
          )}
        </div>
      )}
      {!ex && <div className="num text-[11px] text-muted">{tr("公式：")}{tr(m.formula)}</div>}
    </div>
  );
}

function TrendValue({ m }: { m: ValMetric }) {
  const tr = useTranslation();
  const v = m.current.value;
  if (v === null) return <span className="text-[11px] text-muted">{tr("暂无：")}{tr(m.current.unavailable_reason)}</span>;
  if (m.metric_id === "drawdown_52w") {
    return <span className="text-[11px] text-muted">{tr(v <= 0.05 ? "接近 52 周高点" : `比高点低 ${(v * 100).toFixed(0)}%`)}</span>;
  }
  const ud = upDown(v);
  const text = m.metric_id === "price_vs_sma10" ? (v >= 0 ? "在 10 个月均线上方：上升趋势" : "在 10 个月均线下方：下降趋势") : v >= 0 ? "过去一年上涨" : "过去一年下跌";
  return <span className={`text-[11px] ${ud.cls}`}>{text}</span>;
}

export default function ValuationMetrics({
  metrics,
  groups,
}: {
  metrics: ValMetric[];
  groups: { key: string; title: string }[];
}) {
  const tr = useTranslation();
  const [win, setWin] = useState<Win>("5y");
  const info = useInfoSet();

  return (
    <div className="overflow-hidden rounded-xl border border-line bg-card">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2 text-xs text-muted">
        <span>{tr("自身历史")}</span>
        <div className="flex overflow-hidden rounded border border-line">
          {(["5y", "3y"] as Win[]).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => setWin(k)}
              className={`px-2 py-0.5 ${win === k ? "bg-good text-white" : "hover:text-good"}`}
            >
              {tr(k === "5y" ? "5 年" : "3 年")}
            </button>
          ))}
        </div>
        <span className="ml-auto hidden gap-2 sm:flex">
          <span className={`rounded px-1.5 ${SIGNAL_CLS.cheap}`}>{tr("对买入有利")}</span>
          <span className={`rounded px-1.5 ${SIGNAL_CLS.fair}`}>{tr("正常")}</span>
          <span className={`rounded px-1.5 ${SIGNAL_CLS.expensive}`}>{tr("对买入不利")}</span>
        </span>
      </div>
      <table className="w-full text-sm">
        <tbody>
          {groups.map((g) => {
            const rows = metrics.filter((m) => m.group === g.key);
            if (!rows.length) return null;
            const trend = g.key === "trend";
            return (
              <Fragment key={g.key}>
                <tr className="bg-neutral-soft/60 text-[11px] text-muted">
                  <td className="px-3 py-1 font-medium">{g.title}</td>
                  <td className="px-2 py-1 text-right">{tr("当前")}</td>
                  <td className="hidden px-2 py-1 md:table-cell">{tr(trend ? "" : `自身 ${win === "5y" ? "5" : "3"} 年`)}</td>
                  <td className="px-2 py-1">{tr(trend ? "" : "对比行业")}</td>
                </tr>
                {rows.map((m) => {
                  const w = m.history?.windows[win] ?? null;
                  const isOpen = info.isOpen(m.metric_id);
                  return (
                    <Fragment key={m.metric_id}>
                      <tr className="border-t border-line align-middle">
                        <td className="px-3 py-2">
                          <span className="font-medium">{tr(m.name_en)}</span>
                          <InfoButton open={isOpen} onClick={() => info.toggle(m.metric_id)} title={tr("指标说明")} />
                        </td>
                        <td className="num whitespace-nowrap px-2 py-2 text-right text-base font-semibold">
                          {m.current.value === null ? <span className="text-xs font-normal text-muted">{tr("暂无")}</span> : formatValue(m.current.value, m.unit)}
                        </td>
                        {trend ? (
                          <td colSpan={2} className="px-2 py-2">
                            <TrendValue m={m} />
                          </td>
                        ) : (
                          <>
                            <td className="hidden w-[38%] px-2 py-2 md:table-cell">
                              {m.current.value === null ? (
                                <span className="text-[11px] text-muted">{tr(m.current.unavailable_reason)}</span>
                              ) : w ? (
                                <div className="flex items-center gap-2">
                                  <div className="min-w-0 flex-1">
                                    <HistBar m={m} w={w} />
                                  </div>
                                  <Chip s={w.signal} />
                                </div>
                              ) : (
                                <span className="text-[11px] text-muted">{tr("无历史区间")}</span>
                              )}
                            </td>
                            <td className="px-2 py-2">
                              {m.industry && m.current.value !== null ? (
                                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                                  <span className="num text-[11px] text-muted">{tr("行业")} {tr(formatValue(m.industry.value, m.unit))}</span>
                                  <Chip s={m.industry_signal} />
                                </div>
                              ) : (
                                <span className="text-[11px] text-muted">—</span>
                              )}
                            </td>
                          </>
                        )}
                      </tr>
                      {isOpen && (
                        <tr className="bg-good-soft/20">
                          <td colSpan={4} className="px-3 py-2">
                            <Detail m={m} win={win} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
