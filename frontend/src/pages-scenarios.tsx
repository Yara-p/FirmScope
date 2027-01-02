import type {Review} from "./pages-review";
import {Walkthrough} from "./pages-dcf-walkthrough";
import {assess,screenFacts} from "./pages-screen";
import {Points,type PointRow} from "./pages-points";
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
      {quote&&<p className="text-[15px] font-semibold leading-7">{result.dist.p50<quote*.95?t("Even when the assumptions vary, most results stay below today’s price.","就算假设有高有低，多数结果仍低于现在的股价。"):
        result.dist.p50>quote*1.05?t("Even when the assumptions vary, most results stay above today’s price.","就算假设有高有低，多数结果仍高于现在的股价。"):t("When the assumptions vary, results fall about evenly on both sides of today’s price.","假设有高有低时，结果大致平均分布在股价两边。")}</p>}
      <p className={hint}>{t("The midpoint of 10,000 simulated values is ","一万次模拟的每股估值中位数为 ")}<b>{usd(result.dist.p50)}</b>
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
    {!loading&&<p className="text-[15px] font-semibold leading-7" data-testid="multiple-trend">{multipleTrend(past,current,t)}</p>}
    <HistorySource ticker={ticker} prices={prices}/>
    <div className="overflow-x-auto rounded-xl border border-line bg-card">
      <table className="fs-data min-w-[720px] [&_td]:!px-3 [&_th]:!px-3">
        {[
          {title:t("Price against profit","相对利润"),indices:[0,8,10]},
          {title:t("Whole company, debt included","整家公司（含债务）"),indices:[7,3,4]},
          {title:t("Price against cash and assets","相对现金与资产"),indices:[6,5,9,1,2]}
        ].map(({title,indices},group)=><tbody key={indices[0]}>
          <tr className="bg-neutral-soft text-xs text-muted"><th>{title}</th>{table.years.map(y=><th key={y}>FY{y}</th>)}<th>{t("Current","当前")}</th>
            <th>{t("Change over 3 years","近三年变化")}</th><th>{t("Reference","参考值")}</th></tr>
          {indices.map(i=>{
            const name=names[i];
            const series=past.map(row=>row[i]),xs=series.filter(Number.isFinite),mid=median(xs);
            const peer=benchmark?.[["pe","ps","pb","ev_ebitda","ev_ebit","","","ev_sales",""][i]];
            const higher=isYield(i);
            const historyValid=xs.length>=2&&mid!=null&&mid>0;
            const ref=historyValid?mid:peer;
            const signal=relativeSignal(current[i],xs.length>=2?mid:null,peer,higher);
            const explanation=signal==null?
              t("Cannot be compared. The price, a positive profit or cash figure, or a reference is missing.","无法比较。缺少股价、为正的利润或现金，或者缺少参考值。"):
              display(current[i],i)+t(" now vs. "," 对 ")+(historyValid?t("company median ","公司历史中位数 "):t("industry ","行业参考 "))+display(ref!,i)+t(". ","。")+
              (signal?t("Cheaper than or equal to the reference on this measure.","按这个指标，现在不比参考值贵。"):t("More expensive than the reference on this measure.","按这个指标，现在比参考值贵。"));
            const tone=signal==null?"text-muted":signal?"text-up":"text-down";
            const first=series.findIndex(Number.isFinite);
            return <tr key={i}><th><Term id={ids[i]} label={tr(name)} tip={explanation}/></th>
              {series.map((v,j)=><td key={j}><span className="block">{loading?"…":display(v,i)}</span><Move from={series[j-1]} to={v} rate={higher}/></td>)}
              <td className={"whitespace-nowrap font-bold "+tone}><span className="block text-base">{display(current[i],i)}</span><Move from={series.at(-1)} to={current[i]} rate={higher}/></td>
              <td>{first<0?"—":<><b className="block"><Move from={series[first]} to={current[i]} rate={higher} large/></b><span className="block text-[11px] text-muted">{t("since FY","自 FY")}{table.years[first]}</span></>}</td>
              <td className="text-[11px] text-muted">{historyValid&&<span className="block">{t("Own median","自身中位数")} {display(mid!,i)}</span>}{peer!=null&&<span className="block">{t("Industry","行业")} {display(peer,i)}</span>}{!historyValid&&peer==null&&"—"}</td>
            </tr>;
          })}
          {group===2&&<tr><td colSpan={table.years.length+4} className="!text-left text-[11px] leading-5 text-muted">{t("Small figures show the change from the column before. Multiples change in percent, yields in percentage points. Green means no more expensive than the reference, red means more expensive, gray cannot be compared. The reference is the company’s own median, or the industry when its history is too short.",
            "小字为相对前一列的变化，倍数用百分比，收益率用百分点。绿色表示不比参考值贵，红色表示更贵，灰色无法比较。参考值优先用公司自身中位数，历史不足时用行业水平。")}{benchmark?" Damodaran "+year:""}</td></tr>}
        </tbody>)}
      </table>
    </div>
  </div>;
}

const isYield=(i:number)=>i===6||i>=8;
function Move({from,to,rate,large=false}:{from?:number;to:number;rate:boolean;large?:boolean}){
  const t=useLabels();
  if(from==null||!Number.isFinite(from)||!Number.isFinite(to)||(!rate&&from<=0))return large?<>—</>:null;
  const d=Math.round((rate?to-from:to/from-1)*1000)/10;
  return <span className={large?"num":"num block text-[11px] font-normal text-muted"}>{d>0?"+":d<0?"−":""}{fmt(Math.abs(d),1)}{rate?t(" pp"," 个百分点"):"%"}</span>;
}

// One sentence on where the multiples went, using only measures with a valid start and end.
export function multipleTrend(past:number[][],current:number[],t:(en:string,zh:string)=>string){
  const moves=current.flatMap((now,i)=>{
    const start=past.map(row=>row[i]).find(Number.isFinite);
    return start!=null&&start>0&&Number.isFinite(now)?[(isYield(i)?start/now:now/start)-1]:[];
  }).filter(Number.isFinite);
  if(moves.length<3)return t("There is too little history to say how the valuation has moved.","历史数据不足，暂时看不出估值的变化方向。");
  const up=moves.filter(v=>v>.05).length,down=moves.filter(v=>v<-.05).length;
  return up>moves.length*.6?t("The shares have become more expensive over three years. The price rose faster than profit, cash or assets.","近三年股票变贵了：股价涨得比利润、现金和资产都快。"):
    down>moves.length*.6?t("The shares have become cheaper over three years. Profit, cash or assets grew faster than the price.","近三年股票变便宜了：利润、现金和资产的增长跑赢了股价。"):
    up&&down?t("The measures disagree. Profit, cash and assets moved at different speeds, so check which one the business depends on.","各指标方向不一致：利润、现金和资产的变化快慢不同，要看哪一个对这门生意最关键。"):
      t("The valuation is close to where it was three years ago. The price roughly followed the business.","估值和三年前差不多，股价大体跟着业绩走。");
}

// What the market price asks for, compared with the growth entered by the reader.
export function ImpliedGrowth({implied,base,value,price,history}:{implied:number|null;base:number;value:number;price:number;history?:number}){
  const t=useLabels();
  if(!(price>0))return <p className={hint}>{t("A share price is needed.","需要先取得股价。")}</p>;
  if(implied==null)return <div className={panel+" text-sm leading-7"}>{t("No growth rate between −90% and 200% explains today’s price with these assumptions. Check the cash margin and discount rate first.",
    "在 −90% 到 200% 之间，找不到能解释现在股价的增速。先检查现金流率和折现率是否合理。")}</div>;
  const d=implied-base,near=Math.abs(d)<.01,high=d>0;
  return <div className={panel+" space-y-4"} data-testid="implied-growth">
    <div><div className="text-xs text-muted"><Term id="implied" label={t("Implied annual growth","隐含年均增速")}/></div><strong className="num text-2xl">{pct(implied)}</strong></div>
    <Points rows={[
      {label:t("What is it?","这是什么"),claim:t("It is the growth the market is already paying for.","它是现在的股价里，已经包含的增长要求。"),
        why:t("A DCF normally starts with growth and ends with a value. Here it runs backwards: start from today’s price and ask how fast sales must grow each year for five years to justify it. Everything else stays as you set it.",
          "DCF 平时是先假设增速，再算出值多少钱。这里倒过来：从现在的股价出发，反问未来五年收入每年要涨多快，这个价格才算合理。其他假设都不变。")},
      {label:t("Compared with your base growth","和基准增速比"),
        claim:near?t("The market and your base case expect about the same growth.","市场的要求和你的基准假设差不多。"):high?t("The market asks for more growth than your base case.","市场要求的增长，比你的基准假设更高。"):t("The market asks for less growth than your base case.","市场要求的增长，比你的基准假设更低。"),
        why:near?t("The price already reflects the base case. A good return needs the company to do better than you assumed.","股价基本反映了基准情况。想赚得更多，公司要做得比你假设的更好。"):
          high?t("Good news is already in the price. If growth only reaches the base case, the shares look too expensive. Either the market is too hopeful or your assumption is too cautious, so look for evidence of faster growth.",
            "好消息已经提前算进股价。如果增长只达到基准水平，股价就偏贵。要么是市场太乐观，要么是你的假设太保守，关键是找到增长能更快的证据。"):
          t("Expectations are low. If growth merely reaches the base case, the shares look too cheap. Before calling it a bargain, find out what the market is worried about.",
            "市场的期待不高。只要增长达到基准水平，股价就显得便宜。但先别急着当成捡便宜，要弄清市场在担心什么。"),
        data:[t("Implied ","隐含 ")+pct(implied),t("Base ","基准 ")+pct(base),t("Gap ","相差 ")+fmt(d*100,1)+t(" pp"," 个百分点"),history!=null&&t("Last three years ","过去三年实际 ")+pct(history)].filter(Boolean).join(" · ")},
      {label:t("Effect on the DCF value","对 DCF 估值的影响"),
        claim:near?t("The DCF value and the price are close.","DCF 估值和股价接近。"):high?t("This is why the DCF value is below the price.","这就是 DCF 估值低于股价的原因。"):t("This is why the DCF value is above the price.","这就是 DCF 估值高于股价的原因。"),
        why:t("Faster growth means more cash in every later year, so the value rises. Raise the base growth to the implied rate and the DCF value equals the price. The wider the gap between the two rates, the further the value sits from the price. A small change in margin or discount rate also moves the implied rate, so read it as a range, not a precise forecast.",
          "增速越高，以后每一年的现金都越多，估值就越高。把基准增速调到隐含增速，DCF 估值就正好等于股价。两个增速差得越多，估值和股价就离得越远。现金流率或折现率稍微一变，隐含增速也会跟着变，所以把它当作大致范围，不要当成精确预测。"),
        data:t("Base value ","基准估值 ")+usd(value)+" · "+t("Share price ","股价 ")+usd(price)}
    ]}/>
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
  const join=(...parts:(string|false|null|undefined)[])=>parts.filter(Boolean).join(" · ");
  const comma=t(", ","、");
  const reading=assess(signals,t("en","zh"));
  const ask=implied==null?null:implied-model.growth;
  // Each point closes one question, so the headline can be traced back to its parts.
  const reasons:PointRow[]=[
    {label:t("Is it a good business?","生意好不好"),claim:review?.overall,why:review?.drivers?.why,
      data:report&&join("FY"+report.latest_fiscal_year,t("Revenue growth ","营收同比 ")+pct(observed("revenue_yoy")),t("Operating margin ","营业利润率 ")+pct(observed("operating_margin")),t("FCF margin ","自由现金流率 ")+pct(margin))},
    {label:t("Is the price attractive?","价格合不合适"),
      claim:gap==null?undefined:bands?.zone===0?t("The price leaves a margin of safety against the estimated value.","现在的价格低于估值，留出了安全边际。"):
        bands?.zone===2?t("The price is above even the optimistic end of the estimates.","现在的价格已经高过偏乐观的估值。"):
        gap>=0?t("The price is a little below the estimated value, but the cushion is too thin.","价格略低于估值，但安全垫还不够厚。"):t("The price is above the estimated value, though still within a normal range.","价格高于估值，但还在合理范围内。"),
      why:cheap.length&&!rich.length?t("Common multiples agree that it costs no more than usual.","常用倍数也显示，它不比平时贵。"):
        rich.length&&!cheap.length?(bands?.zone===0?t("Common multiples disagree and look expensive, so check whether the assumed cash margin is too generous.","但常用倍数偏贵，和估值结果矛盾，先查现金流率是不是假设得太高。"):t("Common multiples also look more expensive than usual.","常用倍数也比平时贵。")):
        cheap.length?t("Against its own history the multiples are split: "+cheap.join(comma)+" look fine, "+rich.join(comma)+" look expensive. Trust the one closest to cash.","和自己的历史比，倍数之间有分歧："+cheap.join(comma)+" 不贵，"+rich.join(comma)+" 偏贵。更该相信贴近现金的那个。"):undefined,
      data:dist&&quoted?join(t("Price ","股价 ")+usd(price),t("DCF median ","DCF 中位数 ")+usd(dist.p50),t("Bear / bull ","悲观 / 乐观 ")+usd(simulation!.bear)+" / "+usd(simulation!.bull)):undefined},
    {label:t("What does the price assume?","股价要求什么"),
      claim:ask==null?undefined:Math.abs(ask)<.01?t("The price assumes about what the base case assumes.","股价的要求和基准假设差不多。"):ask>0?t("The price needs faster growth than the base case, so disappointment would hurt.","股价要求比基准更快的增长，一旦达不到，容易下跌。"):
        t("The price needs less growth than the base case, so the bar is low.","股价要求的增长低于基准，门槛不高。"),
      why:ask==null?undefined:growth!=null&&implied!>growth+.01?t("It is also faster than the company managed in the last three years. Something new has to drive it.","而且比公司过去三年做到的还快，必须有新的增长来源。"):
        growth!=null?t("The company has grown at least that fast in the last three years. The question is whether it can keep going.","公司过去三年达到过这个速度，关键是能不能继续。"):undefined,
      data:ask==null?undefined:join(t("Required ","要求 ")+pct(implied),t("Base ","基准 ")+pct(model.growth),growth!=null&&t("Last three years ","过去三年 ")+pct(growth))},
    {label:t("Which strategy does it fit?","适合哪种策略"),claim:reading?.conclusion,why:reading?.points.find(p=>p.label===t("What does this teach?","对投资的启示"))?.claim},
    {label:t("What could go wrong?","最大的风险"),claim:review?.exposure?.claim??(risk.length?t("Debt and liquidity checks need attention first.","首先要留意偿债和流动性。"):undefined),
      why:join(review?.exposure?.why)||undefined,
      data:join(risk.length>0&&t("Missed debt checks: ","未达标的偿债指标：")+risk.join(comma),defensiveMissing&&t("Some debt data is missing","部分偿债数据缺失"),alerts.length>0&&t("Warning checks to review: ","待核实预警：")+alerts.length)||undefined},
    {label:t("What would change this view?","什么会改变结论"),
      claim:bands?.zone===0?t("The view weakens if cash flow turns out to be temporary.","如果现金流只是暂时的，这个结论就不成立。"):
        bands?.zone===2?t("The view improves if growth proves faster than assumed or the price falls.","如果增长被证明更快，或者股价回落，结论就会变好。"):t("A lower price or stronger cash flow would make it attractive.","价格更低，或者现金流更强，才会变得有吸引力。"),
      why:review?.monitor?.claim,
      data:bands&&quoted&&bands.zone===1?t("Buy zone starts at ","买入参考线 ")+usd(bands.buy)+t(", "+pct(1-bands.buy/price)+" below the price","，比股价低 "+pct(1-bands.buy/price)):undefined}
  ];
  return <section className={panel+" space-y-4"}>
    <div className="space-y-2 border-b border-line pb-4" aria-live="polite">
      <h3 className={"text-lg font-bold "+(bands?.zone===2?"text-down":bands?.zone===0&&!caution?"text-up":"")}>{decision}</h3>
      {bands?.zone!=null&&<p className="text-sm leading-7">{
        bands.zone===0?(caution?t("The price is low enough, but some evidence is still weak. Settle the points marked below before acting.","价格够低了，但有些依据还不够扎实。先把下面的疑点查清楚，再做决定。"):t("The price is low enough and the business checks support it. Confirm that cash flow can last.","价格够低，经营指标也支持。最后确认现金流能不能持续。")):
        bands.zone===1?t("The price is neither cheap nor extreme. Waiting costs little, and a lower price would give you room for error.","价格不算便宜，也不算离谱。等一等代价不大，更低的价格能给你留出犯错的空间。"):
          t("The price already counts on a very good outcome. If you own it, recheck the growth you are relying on. If you do not, there is no need to hurry.","股价已经把很好的结果算进去了。已经持有的，重新检查增长是否靠得住；还没买的，不用着急。")}</p>}
    </div>
    <div data-testid="investment-reasoning"><Points rows={reasons}/></div>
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
      {bands.zone!=null&&<p className="text-[15px] font-semibold leading-7">{t("Today’s price sits in the "+zones[bands.zone].toLowerCase()+".","现在的股价处在"+zones[bands.zone]+"。")}</p>}
      <p className={hint}>
        {t("The current DCF median is ","当前 DCF 每股估值中位数为 ")}<b>{usd(dist.p50)}</b>
        {t(". The middle 80% of simulations span ","，中间 80% 的模拟结果落在 ")}{usd(dist.p10)} – {usd(dist.p90)}{t(".","。")}
        {gap!=null && bands.zone!=null && t(
          " The median is "+pct(Math.abs(gap))+(gap>=0?" above":" below")+" the close.",
          "中位数较收盘价"+(gap>=0?"高 ":"低 ")+pct(Math.abs(gap))+"。")}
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
