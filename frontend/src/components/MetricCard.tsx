import {example} from "../metric-examples";
import {practice} from "../metric-practice";
import {reading} from "../metric-guide";
import { useLanguage, useTranslation, metricText } from "../i18n/language";
import type { Card } from "../lib/companyInfo";
import { useInfoOpen } from "./InfoExpand";
import { formatChange, formatValue, upDown } from "../lib/format";
import Sparkline from "./Sparkline";
import CheckBadge from "./CheckBadge";
import { BenchmarkDetail, BenchmarkLine } from "./industry/BenchmarkLine";

// Only share a period if all applicable values refer to it. Keep exceptions on the card.
export function commonPeriods(cards:Card[]){
  const annual=cards.filter(c=>c.period_type==="FY");
  function shared<T>(values:T[]){
    return values.length && values.every(x=>x===values[0])?values[0]:null;
  }
  const year=shared(annual.map(c=>c.current.fiscal_year));
  const base=year && shared(annual.filter(c=>c.yoy.value!=null).map(c=>c.yoy.base_fiscal_year));
  const end=shared(annual.flatMap(c=>c.ttm?.value!=null?[c.ttm.period_end]:[]));
  const trend=shared(annual.flatMap(c=>c.trend.length>1?["FY"+c.trend[0].fiscal_year+"–FY"+c.trend.at(-1)!.fiscal_year]:[]));
  return {year,base,end,trend};
}

type Periods=ReturnType<typeof commonPeriods>;
export function PeriodLine({periods:{year,base,end,trend}}:{periods:Periods}){
  const en=useLanguage()==="en";
  if(!year&&!end&&!trend)return null;
  return <p className="num flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs text-muted" data-testid="financial-periods">
    {year && <span><b className="font-semibold text-ink">FY{year}</b>{base && (en?" vs. FY":" 较 FY")+base}</span>}
    {end && <span>{en?"Trailing 12 months (TTM) through ":"近12个月（TTM）截至 "}{end}</span>}
    {trend && <span>{en?"Annual trend ":"财年趋势 "}{trend}</span>}
  </p>;
}

// 指标卡（用户 2026-12-03：简洁美化；涨跌绿涨红跌）。ⓘ 只放：通俗解释 → 公式 → 注意点。
// 折线颜色跟同比方向一致（同比上升绿、下降红）。
export default function MetricCard({ card, periods, showBenchmark = true }: { card: Card; periods:Periods; showBenchmark?: boolean }) {
  const tr = useTranslation();
  const [open, toggleOpen] = useInfoOpen();
  const { current, yoy } = card;
  const ud = upDown(yoy.value);
  const en = useLanguage()==="en";
  const annual=card.period_type==="FY";
  const annualLabel=periods.year || !current.fiscal_year ? (en?"Fiscal year":"财年") : "FY"+current.fiscal_year;
  const ttm=annual && card.ttm?.value!=null?card.ttm:null;
  const changeBase=!periods.base && yoy.base_fiscal_year ? " FY"+yoy.base_fiscal_year : "";

  return (
    <article className="fs-card flex flex-col rounded-xl border border-line bg-card p-4">
      <div className="flex items-start justify-between gap-2">
        <h3 className="text-xs font-medium tracking-wide text-muted">{tr(card.name_en)}</h3>
        <button
          type="button"
          onClick={toggleOpen}
          aria-expanded={open}
          aria-label={(en?"About ":"了解")+tr(card.name_en)} title={tr("指标说明")}
          className="-mr-1 -mt-1 rounded px-1 text-xs text-muted hover:text-good"
        >
          ⓘ
        </button>
      </div>

      <div className="mt-2 flex flex-wrap items-start gap-y-2">
        <div className={ttm?"min-w-fit flex-1 pr-2":""}>
          {annual && <div className="text-[11px] font-medium text-muted">{annualLabel}</div>}
          {current.value === null ? (
            <div className="text-sm text-muted">
              <div className="font-medium text-ink">{tr("暂无数据")}</div>
              <div className="text-xs">{tr(current.unavailable_reason)}</div>
            </div>
          ) : (
            <>
              <div className="flex items-baseline gap-x-1">
                <span className="num whitespace-nowrap text-2xl font-bold tracking-tight">{tr(formatValue(current.value,card.unit))}</span>
                <CheckBadge check={card.check}/>
              </div>
              {yoy.value !== null && (
                <div className="mt-1 flex flex-wrap items-center gap-1 text-[11px] text-muted">
                  <span>{changeBase?(en?"vs.":"较")+changeBase:(en?"YoY":"同比")}</span>
                  <span className={`num rounded-md px-1.5 py-0.5 font-semibold ${ud.soft}`}>
                    {ud.arrow} {tr(formatChange(yoy).replace(/^[+−]/,""))}
                  </span>
                </div>
              )}
            </>
          )}
          {!annual && <div className="num text-xs text-muted">{tr(current.label)}</div>}
        </div>
        {ttm && <div className="min-w-fit flex-1 border-l border-line pl-3" title={tr(ttm.label)}>
          <div className="text-[11px] font-medium text-muted">{en?"Trailing 12 mo.":"近12个月"}</div>
          <div className="num whitespace-nowrap text-xl font-semibold leading-8 tracking-tight">{tr(formatValue(ttm.value,card.unit))}</div>
          {!periods.end && <div className="num mt-1 text-[11px] text-muted">{tr(ttm.label)}</div>}
        </div>}
      </div>

      {card.trend.length > 0 && (
        <div className="mt-2">
          <Sparkline trend={card.trend} unit={card.unit} direction={yoy.value} hideYears={!!periods.trend && card.period_type==="FY" && card.trend.length>1}/>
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
          <div><div className="text-[11px] text-muted">{en?"High and low values":"高低解读"}</div>{reading(card.metric_id,en)}</div>
          {example(card.metric_id,en)&&<div className="rounded-lg bg-page p-2 leading-relaxed"><div className="text-[11px] text-muted">{en?"Worked example · illustrative figures":"示例演算 · 假设数据"}</div>{example(card.metric_id,en)}</div>}
          {practice(card.metric_id,en)&&<div className="leading-relaxed"><div className="text-[11px] text-muted">{en?"What to check next":"如何结合其他数据判断"}</div>{practice(card.metric_id,en)}</div>}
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
