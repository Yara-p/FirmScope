import { useTranslation } from "../../i18n/language";
import { SIGNAL_CLS, usd, type RangeBar, type ValuationPage } from "../../lib/valuation";

// 4 估值区间汇总（用户 2026-12-06：加结论和每行判断）：每种方法换算成“每股值多少钱”，放在同一条价格轴上；
// 红色竖线 = 当前股价。股价在条形左边 = 低估，在右边 = 高估。

type Range = NonNullable<ValuationPage["range"]>;

export default function RangeChart({ range }: { range: Range }) {
  const tr = useTranslation();
  const { bars, price, conclusion } = range;
  const vals = bars.flatMap((b) => [b.low, b.high, b.mid]).filter((v): v is number => v !== null);
  if (price !== null) vals.push(price);
  if (vals.length === 0) return <div className="text-sm text-muted">{tr("暂无数据")}</div>;
  const min = Math.min(0, ...vals);
  // 刻度取整：步长为 1 / 2 / 5 × 10^n
  const raw = (Math.max(...vals) * 1.05 - min) / 5;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((k) => k * mag).find((s) => s >= raw) ?? raw;
  const ticks = Math.ceil((Math.max(...vals) * 1.05 - min) / step);
  const max = min + ticks * step;
  const pos = (v: number) => ((v - min) / (max - min)) * 100;
  const grid = "grid grid-cols-[7.5rem_1fr] items-center gap-2 sm:grid-cols-[11rem_1fr_9.5rem]";

  const Track = ({ b }: { b: RangeBar }) => (
    <div className="relative h-6">
      {price !== null && <div className="absolute inset-y-0 w-0.5 bg-down/70" style={{ left: `${pos(price)}%` }} />}
      {b.low === null || b.high === null ? (
        <span className="absolute inset-y-0 left-0 flex items-center text-[11px] text-muted">{tr("暂无：")}{tr(b.unavailable_reason)}</span>
      ) : b.point ? (
        <div className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rotate-45 bg-good" style={{ left: `${pos(b.low)}%` }} />
      ) : (
        <>
          <div
            className={`absolute top-1/2 h-3 -translate-y-1/2 rounded ${b.reference ? "bg-neutral/20 ring-1 ring-neutral/30" : "bg-good-soft ring-1 ring-good/40"}`}
            style={{ left: `${pos(Math.min(b.low, b.high))}%`, width: `${Math.max(Math.abs(pos(b.high) - pos(b.low)), 0.5)}%` }}
          />
          {b.mid !== null && (
            <div className="absolute top-1/2 h-4 w-0.5 -translate-y-1/2 bg-good" style={{ left: `${pos(b.mid)}%` }} title={b.mid_label} />
          )}
        </>
      )}
    </div>
  );

  return (
    <div className="space-y-2">
      {conclusion && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-card px-3 py-2 text-sm">
          <span className={`rounded px-1.5 py-0.5 text-xs ${SIGNAL_CLS.cheap}`}>{tr("低估")} {conclusion.cheap}</span>
          <span className={`rounded px-1.5 py-0.5 text-xs ${SIGNAL_CLS.fair}`}>{tr("合理")} {conclusion.fair}</span>
          <span className={`rounded px-1.5 py-0.5 text-xs ${SIGNAL_CLS.expensive}`}>{tr("高估")} {conclusion.expensive}</span>
          <span>{conclusion.text.split("→")[1]?.trim() ?? conclusion.text}</span>
        </div>
      )}
      <div className="rounded-xl border border-line bg-card p-3">
        <div className={`${grid} mb-1`}>
          <div />
          <div className="relative h-4 text-[11px]">
            {price !== null && (
              <span className="num absolute -translate-x-1/2 whitespace-nowrap font-medium text-down" style={{ left: `${pos(price)}%` }}>
                {tr("股价")} {usd(price)}
              </span>
            )}
          </div>
          <div className="hidden text-[11px] text-muted sm:block">{tr("相对股价")}</div>
        </div>
        <div className="space-y-2">
          {bars.map((b) => (
            <div key={b.key} className={grid} title={b.how}>
              <div className="text-xs leading-tight">
                <div>{tr(b.label)}</div>
                {b.low !== null && b.high !== null && (
                  <div className="num text-[10px] text-muted">
                    {b.point ? usd(b.low) : `${usd(Math.min(b.low, b.high))} – ${usd(Math.max(b.low, b.high))}`}
                    {b.multiples?.value !== undefined && ` · ${b.multiples.value.toFixed(1)}x`}
                    {b.multiples?.low !== undefined && ` · ${b.multiples.low.toFixed(1)}–${b.multiples.high?.toFixed(1)}x`}
                  </div>
                )}
              </div>
              <Track b={b} />
              <div className="col-span-2 text-[11px] sm:col-span-1">
                {b.verdict && <span className={`rounded px-1.5 py-0.5 ${SIGNAL_CLS[b.verdict.signal]}`}>{b.verdict.text}</span>}
              </div>
            </div>
          ))}
          <div className={grid}>
            <div />
            <div className="num relative h-4 border-t border-line text-[10px] text-muted">
              {Array.from({ length: ticks + 1 }, (_, i) => min + i * step).map((t, i) => (
                <span key={i} className="absolute -translate-x-1/2" style={{ left: `${pos(t)}%` }}>
                  ${t.toFixed(0)}
                </span>
              ))}
            </div>
          </div>
        </div>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
          <span>
            <span className="mr-1 inline-block h-2.5 w-4 rounded bg-good-soft align-middle ring-1 ring-good/40" />
            {tr("每股价值区间")}
          </span>
          <span>
            <span className="mr-1 inline-block h-3 w-0.5 bg-good align-middle" />
            {tr("中位数")}
          </span>
          <span>
            <span className="mr-1 inline-block h-2 w-2 rotate-45 bg-good align-middle" />
            {tr("按行业倍数")}
          </span>
          <span>{tr("鼠标停在每行上看换算方法")}</span>
        </div>
      </div>
    </div>
  );
}
