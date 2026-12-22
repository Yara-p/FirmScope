import { useTranslation, metricText } from "../i18n/language";
import type { Card } from "../lib/companyInfo";
import { useInfoOpen } from "./InfoExpand";
import { formatChange, formatValue, upDown } from "../lib/format";
import Sparkline from "./Sparkline";
import CheckBadge from "./CheckBadge";
import { BenchmarkDetail, BenchmarkLine } from "./industry/BenchmarkLine";

// 指标卡（用户 2026-12-03：简洁美化；涨跌绿涨红跌）。ⓘ 只放：通俗解释 → 公式 → 注意点。
// 折线颜色跟同比方向一致（同比上升绿、下降红）。
export default function MetricCard({ card, showBenchmark = true }: { card: Card; showBenchmark?: boolean }) {
  const tr = useTranslation();
  const [open, toggleOpen] = useInfoOpen();
  const { current, yoy } = card;
  const ud = upDown(yoy.value);

  return (
    <article className="fs-card flex flex-col rounded-xl border border-line bg-card p-4">
      <div className="flex items-start justify-between gap-2">
        <h3 className="text-xs font-medium tracking-wide text-muted">{tr(card.name_en)}</h3>
        <button
          type="button"
          onClick={toggleOpen}
          aria-expanded={open}
          title={tr("指标说明")}
          className="-mr-1 -mt-1 rounded px-1 text-xs text-muted hover:text-good"
        >
          ⓘ
        </button>
      </div>

      {current.value === null ? (
        <div className="mt-2 text-sm text-muted">
          <div className="font-medium text-ink">{tr("暂无数据")}</div>
          <div className="text-xs">{tr(current.unavailable_reason)}</div>
        </div>
      ) : (
        <div className="mt-1 flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <span className="num text-2xl font-bold tracking-tight">{tr(formatValue(current.value, card.unit))}</span>
          <CheckBadge check={card.check} />
          {yoy.value !== null && (
            <span className={`num rounded-md px-1.5 py-0.5 text-xs font-semibold ${ud.soft}`}>
              {ud.arrow} {tr(formatChange(yoy).replace(/^[+−]/, ""))}
            </span>
          )}
        </div>
      )}
      <div className="num mt-0.5 text-[11px] text-muted">
        {card.period_type === "PRICE" ? (
          current.label
        ) : (
          <>
            FY{current.fiscal_year}
            {tr(yoy.value !== null && ` · 较 FY${yoy.base_fiscal_year}`)}
            {card.ttm?.value != null && tr(` · ${card.ttm.label} ${formatValue(card.ttm.value, card.unit)}`)}
          </>
        )}
      </div>

      {card.trend.length > 0 && (
        <div className="mt-2">
          <Sparkline trend={card.trend} unit={card.unit} direction={yoy.value} />
        </div>
      )}
      {showBenchmark && <div className="mt-1.5">
        <BenchmarkLine b={card.benchmark} unit={card.unit} />
      </div>}

      {open && (
        <div className="mt-2 space-y-2 border-t border-line pt-2 text-xs">
          {card.meaning && <p className="leading-relaxed text-ink">{metricText(card.metric_id, card.meaning, "meaning")}</p>}
          <div>
            <div className="text-[11px] text-muted">{tr("公式")}</div>
            <div className="num">{tr(card.formula)}</div>
          </div>
          {card.caution && (
            <div>
              <div className="text-[11px] text-muted">{tr("注意")}</div>
              <div className="leading-relaxed">{metricText(card.metric_id, card.caution, "caution")}</div>
            </div>
          )}
          {showBenchmark && <BenchmarkDetail b={card.benchmark} unit={card.unit} />}
          {card.check && !card.check.status && card.check.note && (
            <div>
              <div className="text-[11px] text-muted">{tr("复核")}</div>
              <div className="leading-relaxed">{tr("未与 FMP 核对：")}{card.check.note}</div>
            </div>
          )}
        </div>
      )}
    </article>
  );
}
