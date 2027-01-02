import type {Review} from "./pages-review";
import {Walkthrough} from "./pages-dcf-walkthrough";
import {screenFacts} from "./pages-screen";
import MetricInfo,{Term} from "./components/MetricInfo";
import {relativeSignal} from "./pages-screen";
import { useTranslation } from "./i18n/language";
import { useEffect,useMemo, useState } from "react";
import { Histogram,Tornado } from "./components/valuation/DcfPanel";
import { median, simulate, priceBands, projectedShareValue, type dcf, type Inputs } from "./pages-models";
import { field,fmt,hint,panel,pct,usd,useLabels } from "./pages-common";
import type { Report } from "./pages-research";
import { useFiscalCloses } from "./pages-history";

export function useScenarios(model:Inputs){
  const [widths,set]=useState(["3","2","1","0.5"]);
  const {sales,growth,margin,rate,terminal,debt,shares}=model;
  const result=useMemo(()=>simulate({sales,growth,margin,rate,terminal,debt,shares},widths.map(w=>w?Number(w)/100:NaN)),
    [sales,growth,margin,rate,terminal,debt,shares,widths]);
  return {widths,set,result};
}

export function Simulations({price,scenarios}:{price:number;scenarios:ReturnType<typeof useScenarios>}){
  const t=useLabels();

  const {widths,set,result}=scenarios;
  const quote=price>0?price:null;
  return <div className="space-y-3">
    {result?<><Walkthrough run={result} price={price}/>
    <div className={panel+" space-y-2"}>
      <Term id="dist" label={t("What if the inputs move together?","如果多个假设同时变化呢？")}/>
      <p className="text-sm leading-6">{t("The midpoint of 10,000 simulated values is ","一万次模拟的每股估值中位数为 ")}<b>{usd(result.dist.p50)}</b>
        {t(". The middle 80% range from ","，中间 80% 的结果落在 ")}{usd(result.dist.p10)} – {usd(result.dist.p90)}{t(". These describe the inputs you chose and cannot predict market prices.","。这个范围只反映假设的不确定性，不能据此推断股价有八成概率落在区间内。")}</p>
    </div>
    <div className="grid gap-3 md:grid-cols-2">
      <div className="rounded-xl border border-line bg-card p-3"><h3 className="mb-2 text-sm font-semibold"><Term id="dist" label={t("Simulation distribution","模拟分布")}/></h3>
        <Histogram dist={result.dist} price={quote}/>
        <p className={hint}>{t("10,000 simulations. Illustrative values only.","10,000 次模拟，仅作示例。")}
          {quote && " "+pct(result.values.filter(x=>x>quote).length/result.values.length)+t(" exceed the closing price."," 高于收盘价。")}</p>
      </div>
      <div className="rounded-xl border border-line bg-card p-3"><h3 className="mb-2 text-sm font-semibold">{t("Most influential assumptions","关键敏感因素")}</h3>
        <Tornado rows={result.rows} base={result.base} price={quote}/></div>
    </div></>:<p role="status" className="text-sm text-bad">{t("Narrow the ranges to keep margins positive and the lowest WACC above the highest terminal growth. Use at least one nonzero range.",
      "请缩小区间以保持现金流率为正且最低折现率高于最高永续增速。至少一个区间需非零。")}</p>}
    <details className={panel}>
      <summary className="cursor-pointer text-sm font-medium">{t("Scenario ranges · ± percentage points","情景区间 · ± 百分点")}</summary>
      <div className="my-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[t("Growth","增速"),t("FCF margin","现金流率"),t("WACC","加权平均资本成本","WACC"),t("Terminal growth","永续增长率")].map((label,i)=>
          <div key={i} className={hint}><Term label={label+" ±"} id={["growth","fcf_margin","wacc","terminal"][i]}/><input aria-label={label} className={field} min="0" type="number" step="any" value={widths[i]} onChange={e=>set(widths.map((w,j)=>i===j?e.target.value:w))}/></div>)}
      </div>
      <p className={hint}>{t("Independent triangular distributions centered on your assumptions. Bear combines lower growth, margin and terminal growth with a higher discount rate. Bull reverses these changes. A fixed seed makes repeated runs comparable.",
        "使用以基准假设为中心的独立三角分布。悲观情景采用较低增速、现金流率和永续增速，搭配较高折现率，乐观情景相反。随机种子固定，便于比较。")}</p>
    </details>
  </div>;
}

function PriceRow({years,result:{loading,prices,retry}}:{years:(number|string)[];result:ReturnType<typeof useFiscalCloses>}){
  const t=useLabels();
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <span className="text-muted">{t("Fiscal year-end closes","财年末收盘价")}<MetricInfo label={t("Fiscal year-end closes","财年末收盘价")} id="close" formula={t("Last available close on or before fiscal year end","财年截止日或此前最近交易日的收盘价")}/></span>
      {years.map((year,i)=><span key={i} className="num rounded-md bg-neutral-soft px-2 py-1">
        FY{year} <b>{loading?"…":usd(prices[i]?.price)}</b>
      </span>)}
      {!loading && prices.some(p=>!p) && <button type="button" className="text-good" onClick={retry}>{t("Retry missing prices","重试缺失行情")} ↻</button>}
    </div>
  );
}

function HistorySource({ticker,prices}:{ticker:string;prices:ReturnType<typeof useFiscalCloses>["prices"]}){
  const t=useLabels();
  const providers=new Set(prices.flatMap(row=>row?[row.provider??"Yahoo Finance"]:[]));
  return <p className={hint+" my-2"}>
    {providers.has("Stock Analysis")&&<a className="mr-2 text-good" target="_blank" rel="noreferrer" href={"https://stockanalysis.com/stocks/"+encodeURIComponent(ticker.toLowerCase())+"/history/"}>Stock Analysis ↗</a>}
    {providers.has("Yahoo Finance")&&<a className="mr-2 text-good" target="_blank" rel="noreferrer" href={"https://finance.yahoo.com/quote/"+encodeURIComponent(ticker)+"/history/"}>Yahoo Finance ↗</a>}
    {t("Last available close on or before each fiscal year-end. Check the share basis after splits.","取各财年末或之前最近交易日的收盘价。发生拆股时请核对每股数据口径。")}
  </p>;
}

export function FilingPrices({ticker,ends}:{ticker:string;ends:string[]}){
  const result=useFiscalCloses(undefined,ticker,ends);
  if(!ends.length)return null;
  return <div><PriceRow years={ends.map(d=>d.slice(0,4))} result={result}/><HistorySource ticker={ticker} prices={result.prices}/></div>;
}

export function Multiples({report,ticker,price,model,benchmark,year,onRelative}:{onRelative:(code:string)=>void;report:Report;ticker:string;price:number;model:Inputs;benchmark?:Record<string,number>;year?:string}){
  const t=useLabels();
  const history=useFiscalCloses(report,ticker);
  const {prices,loading}=history;
  const table=report.financials!;
  function values(p:number,i:number){
    const at=(key:string)=>table.rows.find(r=>r.metric_id===key)?.cells.at(i)?.value??NaN;
    const cap=p*(i===-1?model.shares*1e6:at("diluted_shares"));
    const ev=cap+(i===-1?model.debt*1e6:at("net_debt"));
    const divide=(n:number,d:number)=>d>0 && p>0?n/d:NaN;
    return [divide(p,at("eps_diluted")),divide(cap,i===-1?model.sales*1e6:at("revenue")),divide(cap,at("equity")),
      divide(ev,at("ebitda")),divide(ev,at("operating_income")),divide(cap,at("free_cash_flow")),divide(at("free_cash_flow"),cap),divide(ev,i===-1?model.sales*1e6:at("revenue")),divide(at("operating_income"),ev),divide(at("dividends_paid"),cap),divide(at("eps_diluted"),p)];
  }
  const tr=useTranslation();
  const current=values(price,-1);
  const past=prices.map((p,i)=>values(p?.price??NaN,i));
  const names=["P/E","P/S","P/B","EV/EBITDA","EV/EBIT","P/FCF","FCF Yield","EV/Sales","EBIT / EV",t("Dividend yield","股息率"),t("Earnings yield","盈利收益率")];
  const ids=["pe","ps","pb","ev_ebitda","ev_ebit","pfcf","fcf_yield","ev_sales","ebit_ev","dividend_yield","earnings_yield"];
  const relative=[0,3,5].map(i=>{
    const xs=past.map(row=>row[i]).filter(Number.isFinite);
    const peer=i===5?undefined:benchmark?.[ids[i]];
    const signal=relativeSignal(current[i],xs.length>=2?median(xs):null,peer,false);
    return signal==null?"x":signal?"p":"f";
  }).join("");
  useEffect(()=>onRelative(loading?"":relative),[relative,loading,onRelative]);
  const display=(n:number,i:number)=>!Number.isFinite(n)?"—":i===6||i>=8?pct(n):fmt(n)+"×";
  return <div className="space-y-3">
    <PriceRow years={table.years} result={history}/>
    <details><summary className="cursor-pointer text-xs text-good">{t("Historical multiples and price source","历年估值倍数与行情来源")}</summary>
      <HistorySource ticker={ticker} prices={prices}/>
      <div className="overflow-x-auto"><table className="fs-data">
        <thead><tr><th>{t("Metric","指标")}</th>{table.years.map(y=><th key={y}>FY{y}</th>)}</tr></thead>
        <tbody>{names.map((name,i)=><tr key={name}><th><Term id={ids[i]} label={tr(name)}/></th>
          {past.map((row,j)=><td key={j}>{display(row[i],i)}</td>)}</tr>)}</tbody>
      </table></div>
    </details>
    <p className={hint}>{t("Green supports buying on this metric, red does not. Multiples must be at or below the positive historical median, yields at or above it. When fewer than two years qualify or the median is nonpositive, a positive industry reference is used if available. Gray is unrated.","绿字表示该指标支持买入，红字表示不支持，灰字表示无法判断。倍数不高于历史中位数、收益率不低于历史中位数时达标。可用历史不足两年或中位数非正时，改用可用的正行业基准。单项信号仅供参考。")}</p>
    <div className="overflow-x-auto rounded-xl border border-line bg-card">
      <table className="fs-data min-w-[540px] [&_td]:px-3 [&_th]:px-3">
        {[
          {title:t("Earnings multiples","盈利倍数"),indices:[0,8,10]},
          {title:t("Enterprise value multiples","企业价值倍数"),indices:[7,3,4]},
          {title:t("Cash flow and assets","现金流与资产"),indices:[6,5,9,1,2]}
        ].map(({title,indices})=><tbody key={indices[0]}>
          <tr className="bg-neutral-soft text-xs text-muted"><th>{title}</th><th>{t("Current","当前")}</th>
            <th className="w-[39%] text-left">{t("Company history","公司历史")} · {table.years.length} {t("years","年")}</th>
            <th className="text-left">{t("Industry comparison","行业对比")}{benchmark?" · "+year:""}</th></tr>
          {indices.map(i=>{
            const name=names[i];
            const xs=past.map(row=>row[i]).filter(Number.isFinite);
            const lo=Math.min(...xs),hi=Math.max(...xs),mid=median(xs);
            const position=(v:number)=>Math.min(100,Math.max(0,hi>lo?(v-lo)/(hi-lo)*100:50))+"%";
            const peer=benchmark?.[["pe","ps","pb","ev_ebitda","ev_ebit","","","ev_sales",""][i]];
            const higher=i===6||i>=8;
            const historyValid=xs.length>=2&&mid!=null&&mid>0;
            const ref=historyValid?mid:peer;
            const signal=relativeSignal(current[i],xs.length>=2?mid:null,peer,higher);
            const explanation=signal==null?
              t("No signal. Check the price, a valid denominator and a positive benchmark. A single year cannot set the historical reference.","本项暂未评级。请检查股价、分母和正值基准是否可用。只有一个有效年份时不能建立历史基准。"):
              t("Current ","当前 ")+display(current[i],i)+" · "+(historyValid?t("Company median","公司历史中位数"):t("Industry reference","行业基准"))+" "+display(ref!,i)+t(".","。")+
              (higher?t(" A yield must match or exceed the reference.","收益率达到或高于基准才达标。"):t(" A positive multiple must be at or below the reference.","正估值倍数低于或等于基准才达标。"))+
              (signal?t(" This test passes.","本项达标。"):t(" This test misses.","本项未达标。"));
            const tone=signal==null?"text-muted":signal?"text-up":"text-down";
            return <tr key={i}><th><Term id={ids[i]} label={tr(name)} tip={explanation}/></th><td className={"font-bold whitespace-nowrap "+tone}>
              <span className="text-base">{display(current[i],i)}</span>
              <span className="block text-[11px]">{signal==null?t("Unrated","未评级"):signal?t("Buy signal","支持买入"):t("No buy","不支持买入")}</span>
            </td>
              <td className="text-left text-[11px] text-muted">{xs.length>=2?<>
                <div className="relative my-1 h-1 rounded bg-neutral-soft">
                  <span className="absolute -top-1 h-3 w-px bg-muted" style={{left:position(mid!)}}/>
                  {Number.isFinite(current[i]) && <span className={"absolute -top-1 size-3 -translate-x-1/2 rounded-full bg-current "+tone} style={{left:position(current[i])}}/>}
                </div>
                <div className="flex justify-between gap-2"><span>{t("Min","最低")} {display(lo,i)}</span><span>{t("Median","中位数")} {display(mid!,i)}</span><span>{t("Max","最高")} {display(hi,i)}</span></div>
              </>:loading?"…":xs.length===1?t("One year available","仅一年可用")+" · "+display(xs[0],i):"—"}</td>
              <td className="text-left">{peer!=null?"Damodaran "+display(peer,i):"—"}</td>
            </tr>;
          })}
        </tbody>)}
      </table>
    </div>
  </div>;
}

export function ValuationSummary({model,base,simulation,price,stamp,signals,implied,relative,report,review}:{
  relative:string;report?:Report;review?:Review;
  signals:string;implied:number|null;
  model:Inputs;base:NonNullable<ReturnType<typeof dcf>>;simulation:ReturnType<typeof simulate>;price:number;stamp?:string
}){
  const t=useLabels();
  const dist=simulation?.dist;
  const bands=dist&&priceBands(dist,price,true);
  const projected=projectedShareValue(model,base);
  const quoted=price>0 && Number.isFinite(price);
  const zones=[t("Buy zone","买入参考区"),t("Watch zone","观望区"),t("Sell zone","卖出参考区")];
  const facts=screenFacts(signals,t("en","zh"));
  const passed=facts?.filter(f=>f.checks.every(([,s])=>s==="pass")).map(f=>f.style)??[];
  const failed=facts?.flatMap(f=>f.checks.filter(([,s])=>s==="fail").map(([name])=>name))??[];
  const risk=facts?.at(-1)?.checks.filter(([,s])=>s==="fail").map(([name])=>name)??[];
  const defensiveMissing=!facts||facts.at(-1)?.checks.some(([,s])=>s==="missing");
  const mults=["P/E","EV/EBITDA","P/FCF"];
  const cheap=mults.filter((_,i)=>relative[i]==="p"),rich=mults.filter((_,i)=>relative[i]==="f");
  const observed=(id:string)=>report?.cards.find(c=>c.metric_id===id)?.current.value;
  const growth=observed("revenue_cagr_3y"),margin=observed("fcf_margin");
  const alerts=report?.red_flags.filter(f=>f.status==="alert"||f.status==="watch")??[];
  const stretched=(implied!=null&&implied>model.growth)||(margin!=null&&model.margin>margin+.0001);
  const caution=risk.length>0||defensiveMissing||alerts.length>0||rich.length>=2||stretched||!passed.length;
  const decision=bands?.zone==null?t("No rating","暂无法判断"):bands.zone===0?
    (caution?t("Discount reached · wait for confirmation","已进入折价区，仍需验证基本面"):t("Discount and operating screens align","达到折价要求，基本面筛选支持进一步研究")):
    bands.zone===1?t("Watch · wait for a larger discount","观望，等待更有吸引力的价格"):t("Above the sell threshold · avoid adding","达到卖出参考线，暂不宜追买");
  const gap=dist && quoted?dist.p50/price-1:null;
  return <section className={panel+" space-y-4"}>
    <div className="space-y-2 border-b border-line pb-4" aria-live="polite">
      <h3 className={"text-lg font-bold "+(bands?.zone===2?"text-down":bands?.zone===0&&!caution?"text-up":"")}>{decision}</h3>
      {bands&&quoted&&<p className="text-sm leading-6">{t("Close ","收盘价 ")}<b>{usd(price)}</b> · {t("Base value ","基准估值 ")}{usd(base.value)}
        {bands.zone===1&&t(". A decline of "+pct(1-bands.buy/price)+" would reach the buy threshold.","。股价还需回落 "+pct(1-bands.buy/price)+" 才达到买入参考线。")}
        {bands.zone===2&&t(". If already invested, reassess the growth assumptions and consider reducing exposure.","。已有持仓可复核增长预期，若基本面不足以支撑当前价格，可考虑减仓。")}
        {bands.zone===0&&t(". The discount meets the margin-of-safety rule. Check whether cash flow is sustainable before acting.","。当前折价符合安全边际要求，买入前仍需确认现金流能否持续。")}</p>}
    </div>
    <div className="space-y-3 text-sm leading-6" data-testid="investment-reasoning">
      <h4 className="font-semibold">{t("Business evidence","经营依据")}</h4>
      {review?.overall&&<p>{review.overall}</p>}
      {review?.drivers&&<p>{review.drivers}</p>}
      {report&&<p>FY{report.latest_fiscal_year} · {t("Revenue growth","营收同比")} {pct(observed("revenue_yoy"))} · {t("Operating margin","营业利润率")} {pct(observed("operating_margin"))} · {t("FCF margin","自由现金流率")} {pct(margin)} · {t("Net debt / EBITDA","净债务 / EBITDA")} {observed("net_debt_to_ebitda")!=null?fmt(observed("net_debt_to_ebitda"))+"×":"—"}</p>}
      <h4 className="border-t border-line pt-3 font-semibold">{t("Relative valuation and screens","相对估值与策略验证")}</h4>
      {relative&&<p>{cheap.length>0&&t("At or below the reference · ","不高于参考倍数 · ")+cheap.join("、")}{rich.length>0&&t(" Above the reference · "," 高于参考倍数 · ")+rich.join("、")}
        {cheap.length+rich.length>0?t(". The reference is the historical median when usable, otherwise the industry benchmark. ","。优先与历史中位数比较，历史不足时参考行业基准。"):t("No comparable positive multiples.","缺少有效可比倍数。")}
        {bands?.zone===0&&rich.length>=2&&t("The DCF discount conflicts with the multiples. Recheck the assumed cash margin.","折现估值显示折价，但多数可比倍数偏高，应先复核现金流率假设。")}
        {bands?.zone===2&&cheap.length>=2&&t("Low multiples alone cannot bridge the gap to cash value.","相对倍数虽低，现金流估值仍不足以支持现价。")}</p>}
      {facts&&<p className="text-sm leading-6">{passed.length?t("All three checks pass in ","三项指标全部达标的策略有 ")+passed.join(t(", ","、"))+t(". ","。"):t("No strategy passes all three checks. ","没有策略同时满足三项筛选条件。")}
        {failed.length>0&&t("Recheck ","重点复核 ")+[...new Set([...risk,...failed])].slice(0,3).join(t(", ","、"))+t(".","。")}
        {defensiveMissing&&t(" Some debt checks are missing.","偿债指标存在缺项。")}
        {t(" Screens add context. Only DCF sets the price bands.","筛选结果用于检查风险，价格区间仅由 DCF 模拟得出。")}</p>}
      <h4 className="border-t border-line pt-3 font-semibold">{t("What the price requires","现价需要怎样的增长")}</h4>
      {implied==null&&<p>{t("No implied growth solution for these inputs.","当前参数下无法反推隐含增速。")}</p>}
      {implied!=null&&<p>{t("The close implies annual sales growth of ","当前收盘价隐含的前五年营收年均增速为 ")}{pct(implied)}{t(" for five years vs. ","，基准假设为 ")}{pct(model.growth)}{t(". Monitor sales growth and cash margins together.","。后续重点看营收增速和自由现金流率能否同时达到假设。")}</p>}
      <p>{growth!=null&&<>{t("Historical three-year sales CAGR","历史营收三年复合增速")} {pct(growth)} · </>}{t("Assumed FCF margin","假设自由现金流率")} {pct(model.margin)}
        {stretched&&t(". The price requires faster growth than the base case or the model relies on a higher cash margin than reported. Recheck both assumptions.","。隐含增速超过基准，或模型采用了高于最近财年的现金流率。应验证销量、售价及资本开支能否支持这些假设。")}</p>
      {review?.interim&&<p><b>{t("Latest interim filing","最新季报")} · </b>{review.interim}</p>}
      <h4 className="border-t border-line pt-3 font-semibold">{t("Risks and decision triggers","风险与判断调整条件")}</h4>
      {review?.exposure&&<p>{review.exposure}</p>}
      {alerts.length>0&&<p>{t("Annual warning checks to review","年报预警待核实")} · {alerts.length}</p>}
      {review?.monitor&&<p>{review.monitor}</p>}
      <p>{risk.length||defensiveMissing?t("Verify cash, interest costs and maturities before relying on a valuation discount.","先核对可动用现金、利息和到期债务，再判断估值折价能否覆盖风险。"):
        t("If growth slows while cash margins weaken, lower both assumptions and recalculate the bands.","若营收放缓且现金流率走弱，需同步调低两项假设，再重算价格区间。")}</p>
      {simulation&&quoted&&<p className={hint}>{t("Bear case","悲观情景")} {usd(simulation.bear)} ({pct(simulation.bear/price-1)}) · {t("Bull case","乐观情景")} {usd(simulation.bull)} ({pct(simulation.bull/price-1)}) {t("relative to close","相对收盘价")}</p>}
    </div>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-sm font-semibold">{t("12-month base value · unchanged assumptions","12 个月后每股估值 · 假设不变")} <MetricInfo id="forecast" label={t("12-month estimate","十二个月估值")}/></h3>
      {quoted && <span className={hint}>{stamp} · {t("Close","收盘价")} {usd(price)}</span>}
    </div>
    <div className="flex flex-wrap items-baseline gap-3">
      <strong className="num text-3xl">{usd(projected)}</strong>
      {projected!=null && quoted && <span className={"num text-sm font-semibold "+(projected>=price?"text-up":"text-down")}>
        {projected>price?"+":""}{pct(projected/price-1)} {t("vs. close","相对收盘价")}
      </span>}
    </div>
    {bands && dist ? <>
      <p className="text-sm leading-6">
        {t("The current DCF median is ","当前 DCF 每股估值中位数为 ")}<b>{usd(dist.p50)}</b>
        {t(". The middle 80% of simulations span ","，中间 80% 的模拟结果落在 ")}{usd(dist.p10)} – {usd(dist.p90)}{t(".","。")}
        {gap!=null && bands.zone!=null && t(
          " The median is "+pct(Math.abs(gap))+(gap>=0?" above":" below")+" the close, which falls in the "+zones[bands.zone].toLowerCase()+".",
          "中位数较收盘价"+(gap>=0?"高 ":"低 ")+pct(Math.abs(gap))+"，当前股价位于"+zones[bands.zone]+"。")}
      </p>
      <div className="grid gap-2 sm:grid-cols-3">
        {["≤ "+usd(bands.buy),"> "+usd(bands.buy)+" "+t("and","且")+" < "+usd(bands.sell),"≥ "+usd(bands.sell)].map((range,i)=>
          <div key={i} className={"rounded-lg border p-3 "+(bands.zone===i?(i===2?"border-down bg-page":"border-good bg-good-soft"):"border-line bg-page")}>
            <div className="flex justify-between gap-2 text-xs text-muted">{zones[i]}
              {bands.zone===i && <b className={i===2?"text-down":"text-good"}>{t("Current","当前")}</b>}<MetricInfo id="band" label={zones[i]}/></div>
            <div className="num mt-1 font-semibold">{range}</div>
          </div>)}
      </div>
      <p className={hint}>{t("The buy threshold is 20% below today's simulated median. The sell threshold is the 90th percentile. These model signals depend on the assumptions above.",
        "买入线为模拟中位数打八折后向下取到美分，留出至少 20% 安全边际。卖出线为模拟估值的第 90 百分位，向上取到美分。区间随上方假设变化，仅供参考。")}</p>
    </> : <p className={hint}>{t("Price bands require a valid simulation with a positive median.","模拟结果缺失或中位数不为正，暂不划分买卖区间。")}</p>}
    <p className={hint}>{t("The 12-month estimate rolls the base DCF forward at the discount rate, subtracts first-year free cash flow and holds net debt and shares constant. Actual trading prices may differ.",
      "12 个月估值以基准情景为基础，将企业价值按折现率推算一年，扣除第一年自由现金流，假设净债务和股数不变。实际交易价格可能偏离模型估值。")}</p>
  </section>;
}
