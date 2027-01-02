import {useInvestmentReview,useLatestFilings} from "./pages-ai";
import {Term} from "./components/MetricInfo";
import {Strategies} from "./pages-strategies";
import { QuoteField, type QuoteState } from "./pages-quote";
import { FilingPrices, Multiples, Simulations, useScenarios, ValuationSummary } from "./pages-scenarios";
import Module from "./components/Module";
import { useState } from "react";
import { useTranslation } from "./i18n/language";
import { bond, dcf, impliedGrowth, median, ytm } from "./pages-models";
import { amount, csv, field, fmt, hint, panel, pct, Stats, usd, useLabels } from "./pages-common";
import type { MarketDefaults, Report } from "./pages-research";
import { formatValue } from "./lib/format";

const parse = (v:string) => v.trim() ? Number(v) : NaN;
const initial = (v:number) => Number.isFinite(v) ? String(+v.toPrecision(8)) : "";

function useFields<T extends Record<string,string>>(defaults:T) {
  const [edits,update]=useState<Partial<T>>({});
  const values={...defaults,...edits};
  const set=(patch:Partial<T>)=>update(previous=>({...previous,...patch}));
  function input(key:keyof T,label:string,placeholder="") {
    return <div className={hint}><Term label={label} id={({sales:"revenue",shares:"diluted_shares",debt:"net_debt",margin:"fcf_margin"} as Record<string,string>)[String(key)]??String(key)}/>
      <input aria-label={label} type="number" step="any" className={field+" num"} value={values[key]} placeholder={placeholder}
        onChange={e=>set({[key]:e.target.value} as Partial<T>)}/>
    </div>;
  }
  return {values,input,reset:()=>update({}),set};
}

export const percentInput=(value?:number)=>value==null?"":initial(value*100);
type Assumptions={market?:MarketDefaults; benchmark?:Record<string,number>; year?:string};

function CapitalCost({apply,market,benchmark,year}:Assumptions & {apply:(rate:string)=>void}) {
  const t=useLabels(),tr=useTranslation();
  const {values:v,input}=useFields({
    rf:percentInput(market?.treasury?.value),beta:initial(benchmark?.beta??NaN),erp:percentInput(market?.erp?.value),
    cost:percentInput(benchmark?.cost_of_debt),tax:percentInput(benchmark?.effective_tax_rate),
    weight:percentInput(benchmark?.debt_to_capital)
  });
  const equity=parse(v.rf)+parse(v.beta)*parse(v.erp);
  const tax=parse(v.tax)/100,weight=parse(v.weight)/100;
  const debt=parse(v.cost)*(1-tax);
  const rate=equity*(1-weight)+debt*weight;
  const valid=Number.isFinite(rate) && rate>0 && tax>=0 && tax<=1 && weight>=0 && weight<=1;
  return <details className="rounded-lg border border-line px-3 py-2 text-sm">
    <summary className="cursor-pointer font-medium text-good">{t("Estimate discount rate with WACC","计算加权平均资本成本 (WACC)")}</summary>
    <p className={hint+" my-2"}>{t("Review the editable defaults. Cost of equity equals the risk-free rate plus beta times the equity premium. Weight equity and after-tax debt by market value.",
      "请核对默认假设，可自行修改。权益成本为无风险利率加上贝塔系数乘以股权风险溢价。按市值对权益成本与税后债务成本加权。")}
      {benchmark && " · "+t("Industry inputs","行业参数")+" · Damodaran "+year}
      {market?.treasury && <a className="text-good" href={market.treasury.url} target="_blank" rel="noreferrer"> · {t("US 10Y","美国十年期国债")} {market.treasury.asOf}</a>}
      {market?.erp && <a className="text-good" href={market.erp.url} target="_blank" rel="noreferrer"> · {t("NYU premium","纽约大学股权溢价")} {market.erp.asOf}</a>}</p>
    <div className="mb-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
      {input("rf",t("Risk-free rate (%)","无风险利率 (%)"))}{input("beta",t("Equity beta","权益贝塔"))}
      {input("erp",t("Equity premium (%)","股权溢价 (%)"))}{input("cost",t("Pre-tax debt cost (%)","税前债务成本 (%)"))}
      {input("tax",t("Tax rate (%)","税率 (%)"))}{input("weight",t("Debt weight (%)","债务占比 (%)"))}
    </div>
    <Stats ids={["cost_equity","after_tax","wacc"]} items={[[t("Cost of equity","权益成本"),pct(equity/100)],[t("After-tax cost","税后债务成本"),pct(debt/100)],[tr("WACC"),valid?pct(rate/100):"—"]]}/>
    <button disabled={!valid} className="mt-3 text-good disabled:text-muted" onClick={()=>apply(String(+rate.toFixed(3)))}>
      {t("Use WACC in DCF","将 WACC 用于现金流折现")}</button>
  </details>;
}

export function Valuation({report:original,cik,ticker,benchmark,year,market,quote}:Assumptions & {cik:string;quote:QuoteState;report?:Report;ticker:string}) {
  const t=useLabels(),tr=useTranslation();
  const {data:latest,checking}=useLatestFilings(cik,original);
  const report=latest&&"cards" in latest?latest as Report:original;
  const metric=(id:string)=>report?.cards.find(c=>c.metric_id===id);
  const mm=(id:string)=>amount(report,id)/1e6;
  const debtCell=report?.financials?.rows.find(row=>row.metric_id==="total_debt")?.cells.at(-1);
  const needsCash=!Number.isFinite(mm("net_debt"))&&debtCell?.value!=null;
  const bridge=latest?.cash;
  const cash=needsCash&&bridge&&bridge.period===debtCell?.period_end&&bridge.accession===latest?.filings.find(d=>d.form==="10-K")?.accession_number
    &&bridge.combined>=bridge.restricted&&bridge.restricted>=0?bridge:undefined;
  const netDebt=cash?mm("total_debt")-(cash.combined-cash.restricted)/1e6:mm("net_debt");
  const growth=metric("revenue_cagr_3y")?.current.value;
  const margin=median(metric("fcf_margin")?.trend.map(c=>c.value)??[]);
  const afterSbc=median(metric("fcf_margin")?.trend.map(c=>{
    const cost=metric("sbc_to_revenue")?.trend.find(s=>s.fiscal_year===c.fiscal_year)?.value;
    return c.value!=null && cost!=null?c.value-cost:null;
  })??[]);
  const {values:v,input,reset,set}=useFields({
    sales:initial(mm("revenue")), shares:initial(mm("diluted_shares")), debt:initial(netDebt),
    growth:growth==null?"":String(+Math.min(25,Math.max(-10,growth*100)).toFixed(3)),
    margin:margin!=null && margin>0?String(+(margin*100).toFixed(3)):"", rate:benchmark?.wacc && benchmark.wacc>0.025?percentInput(benchmark.wacc):"10", terminal:"2.5",
  });
  const price=parse(quote.price);
  const model={sales:parse(v.sales),shares:parse(v.shares),debt:parse(v.debt),growth:parse(v.growth)/100,
    margin:parse(v.margin)/100,rate:parse(v.rate)/100,terminal:parse(v.terminal)/100};
  const result=dcf(model);
  const scenarios=useScenarios(model);
  const [relative,setRelative]=useState("");
  const review=useInvestmentReview(cik,latest,t("en","zh"));
  const [signals,setSignals]=useState("");
  const implied=impliedGrowth(model,price);
  const cap=price>0 && model.shares>0 ? price*model.shares : NaN;
  const ev=cap+model.debt;
  const money=(v:number)=>Number.isFinite(v)?Math.abs(v)>=1000?formatValue(v*1e6,"USD"):usd(v)+"M":"—";
  const rates=[-1,0,1].map(d=>model.rate+d/100);
  const terminals=[-1,0,1].map(d=>model.terminal+d/100);
  return <div className="space-y-8">
    <Module index={1} title={t("Valuation metrics","估值指标")} source="SEC XBRL">
      <section className="space-y-2">
      <div className="flex items-baseline justify-between gap-3"><span className="font-semibold">{ticker} · USD</span>
        <button className="text-sm text-good" onClick={reset}>{t("Reset inputs","重置参数")}</button></div>
      <details className={hint}><summary className="cursor-pointer text-good">{t("Adjust financial inputs","调整财务参数")}</summary><p>{report && "FY"+report.latest_fiscal_year+" · "}{t("Prices are in USD. Annual diluted shares are a proxy. Adjust for splits, share classes and recent changes. Model inputs are editable.",
        "股价以美元计。默认采用年度稀释股数，请按拆股、股类及最新数据调整。模型参数可修改。")}
      </p>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {input("sales",t("Revenue ($M)","营收 (百万美元)"))}
        {input("shares",t("Shares (M)","股数 (百万股)"))}
        {input("debt",t("Net debt ($M)","净债务 (百万美元)"))}
      </div></details>
      <QuoteField state={quote}/>
      {!report?.financials&&<FilingPrices ticker={ticker} ends={latest?.annualEnds??[]}/>}
      {report?.financials && <Multiples onRelative={setRelative} report={report} ticker={ticker} price={price} model={model} benchmark={benchmark} year={year}/>}
      {price>0 && <Stats items={[
        [t("Market cap","市值"),money(cap)],[t("Enterprise value","企业价值"),money(ev)],
      ]} ids={["market_cap","ev"]}/>}
      </section>
    </Module>
    <Module index={2} title={t("Investment strategies","投资策略")} source="SEC XBRL">
      {report && <Strategies report={report} cik={cik} price={price} cap={cap*1e6} ev={ev*1e6} onSignals={setSignals}/>}
      {!report&&<p className={hint}>{t("Strategy screens need standardized annual statements.","暂缺标准化年度财务数据，无法筛选策略。")}</p>}
    </Module>
    <Module index={3} title={t("DCF Scenario Analysis","DCF 情景分析")} source={t("10-year discounted cash flow","十年现金流折现")}>
      <section className={panel+" space-y-4"}>
      <h3 className="font-semibold">{t("Starting assumptions","估值从哪些假设开始")}</h3>
      <p className="text-sm leading-6">{t("How much is the cash the business can generate worth today? Start with the last fiscal year, project ten years, then estimate the value of subsequent cash flows. Edit any assumption to recalculate.","这家公司未来能产生的现金，今天值多少钱？从最近财年出发，先预测十年，再估算之后的现金流价值。修改参数后，测算和投资结论会一起更新。")}</p>
      <Stats ids={["revenue","net_debt","diluted_shares"]} items={[[t("Starting revenue","基期营收"),money(model.sales)],[t("Net debt","净债务"),money(model.debt)],[t("Diluted shares (M)","稀释股数（百万股）"),fmt(model.shares)]]}/>
      {cash&&<p className={hint}>{t("Estimated net debt · USD millions. Total debt less unrestricted cash","净债务估算 · 单位为百万美元。总债务减去可用现金")} ⟶ {fmt(mm("total_debt"),3)} − ({fmt(cash.combined/1e6,3)} − {fmt(cash.restricted/1e6,3)}) ≈ {fmt(netDebt,3)}。
        {t("Restricted cash is excluded. No separate short-term investments are deducted.","括号内为现金合计扣除受限现金，未另扣短期投资。")} <a className="text-good" href={latest?.filings.find(d=>d.form==="10-K")?.document} target="_blank" rel="noreferrer">10-K ↗</a></p>}
      <p className={hint}>{report?.latest_fiscal_year?"FY"+report.latest_fiscal_year+" · ":""}{t("Edit these figures in Valuation metrics → Adjust financial inputs.","如需修改以上三项，请展开「估值指标」下的「调整财务参数」。")}</p>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {input("growth",t("Years 1–5 growth (%)","前五年增长率 (%)"))}
        {input("margin",t("FCF margin (%)","自由现金流率 (%)"))}
        {input("rate",t("Discount rate (%)","折现率 (%)"))}
        {input("terminal",t("Terminal growth (%)","永续增长率 (%)"))}
      </div>
      <p className={hint}>{t("Where available, growth starts at 3-year revenue CAGR capped at −10% to 25%. It fades to terminal growth over years 6–10. Margin starts at the positive median of available FCF margins over five years. Operating cash flow less capex approximates firm cash flow and can include interest. The initial discount rate uses industry WACC when above terminal growth, otherwise an illustrative 10%. Review all assumptions.",
      "默认增长率采用三年营收复合增速，限制在 −10% 至 25%，第六至十年线性过渡至永续增速。利润率默认取近五年可用自由现金流率的中位数（须为正）。经营现金流减资本开支近似企业现金流，可能包含利息。行业 WACC 高于默认永续增速时用作初始折现率，否则采用示例值 10%，请核对假设。")}</p>
      {afterSbc!=null && afterSbc>0 && <button className="mr-4 text-xs text-good" onClick={()=>set({margin:String(+(afterSbc*100).toFixed(3))})}>{t("Use median FCF margin after stock compensation","采用扣除股权激励后的现金流率中位数")} · {pct(afterSbc)}</button>}
      {benchmark?.wacc && <button className="text-xs text-good" onClick={()=>set({rate:String(+(benchmark.wacc*100).toFixed(3))})}>{t("Use industry WACC","使用行业 WACC")} · {pct(benchmark.wacc)} · Damodaran {year}</button>}
      <CapitalCost market={market} benchmark={benchmark} year={year} apply={rate=>set({rate})}/>
      {needsCash&&checking&&!result?<p role="status">{t("Checking the annual cash disclosure…","正在核对年报现金附注…")}</p>:result ? <div className="rounded-lg border border-good/30 p-2"><Stats ids={["dcf","gap","implied","terminal_share","pv","residual","model_ev","model_equity"]} items={[
        [t("Model value / share","模型每股价值"),usd(result.value)],
        [t("Gap to price","相对股价差异"),price>0?pct(result.value/price-1):"—"],
        [t("Implied growth","股价隐含增长率"),pct(implied)],
        [t("Terminal share of EV","终值占企业价值"),pct(result.residual/result.enterprise)],
        [t("PV of cash flows","现金流现值"),money(result.pv)],[t("PV of terminal value","终值现值"),money(result.residual)],
        [t("Model EV","模型企业价值"),money(result.enterprise)],[t("Equity value","股权价值"),money(result.equity)]
      ]}/></div> : <p role="status" className="text-sm text-bad">{t("Fill in all DCF inputs. Revenue, shares, margin and discount rate must be positive. Growth rates must exceed −100% and terminal growth must be below the discount rate.",
        "请填完整参数。收入、股数、现金流率、折现率须为正，增长率须超过 −100%，永续增长率须低于折现率。")}</p>}
      {result && result.equity<0 && <p className={hint}>{t("Modeled enterprise value is below net debt.","模型企业价值低于净债务。")}</p>}
      </section>
      {result && <Simulations price={price} scenarios={scenarios}/>}
      {result&&    <details className={panel+" min-w-0"}>
      <summary className="cursor-pointer text-sm font-medium text-good">{t("Ten-year cash flow forecast","基准情景 · 十年现金流预测明细")}</summary>
      <div className="flex flex-wrap justify-between gap-3"><h3 className="font-semibold">{t("Forecast · USD millions","预测 · 百万美元")}</h3>
      <button className="text-sm text-good" onClick={()=>csv(ticker+"-DCF",[
        [t("Sales ($M)","营收（百万美元）"),t("Shares (M)","股数（百万股）"),t("Net debt ($M)","净债务（百万美元）"),t("Growth","增速"),t("Margin","现金流率"),t("Discount","折现率"),t("Terminal","永续增速"),t("Value per share","每股价值")],
        [model.sales,model.shares,model.debt,model.growth,model.margin,model.rate,model.terminal,result.value],
        [tr("Year"),t("Growth","增速"),t("Revenue ($M)","营收（百万美元）"),t("FCF ($M)","自由现金流（百万美元）"),t("PV ($M)","现值（百万美元）")],...result.years.map(y=>[y.year,y.g,y.revenue,y.cash,y.discounted])
      ])}>{t("Export CSV","导出 CSV")} ↓</button></div>
      <div className="overflow-x-auto"><table className="fs-data"><thead><tr>
        <th>{t("Year","年份")}</th><th><Term id="growth" label={t("Growth","增速")}/></th><th><Term id="revenue" label={t("Revenue","营收")}/></th><th><Term id="free_cash_flow" label={tr("FCF")}/></th><th><Term id="pv" label={t("PV of FCF","现金流现值")}/></th></tr></thead>
        <tbody>{result.years.map(y=><tr key={y.year}><th>+{y.year}</th><td>{pct(y.g)}</td><td>{fmt(y.revenue)}</td><td>{fmt(y.cash)}</td><td>{fmt(y.discounted)}</td></tr>)}</tbody>
      </table></div>
    </details>}
    </Module>
    {result && <>
    <Module index={4} title={t("Valuation ranges","估值区间汇总")} source="DCF">
      <section className={panel}><h3 className="font-semibold"><Term id="dcf" label={t("Sensitivity · value per share","敏感性分析 · 每股价值")}/></h3>
        <table className="fs-data"><thead><tr><th>{t("Rate ↓ / Terminal →","折现率 ↓ / 永续增速 →")}</th>{terminals.map((x,i)=><th key={i}>{pct(x)}</th>)}</tr></thead>
        <tbody>{rates.map((rate,i)=><tr key={i}><th>{pct(rate)}</th>{terminals.map((terminal,j)=>
          <td key={j} className={i===1 && j===1?"bg-good-soft font-bold text-good":""}>{usd(dcf({...model,rate,terminal})?.value)}</td>)}</tr>)}</tbody></table>
      </section>
    </Module>
    <Module index={5} title={t("Implied growth","反推隐含增长")} source="DCF">
      <div className={panel+" space-y-2"}>
        <QuoteField state={quote}/>
        {quote.quote && (implied!=null ? <>
          <div className="text-xs text-muted"><Term id="implied" label={t("Implied annual growth","隐含年均增速")}/></div><strong className="num text-2xl">{pct(implied)}</strong>
          <p className="text-sm leading-6">{t(
            "At the latest available close, this is the annual revenue growth required over the first five years to match the share price, holding other DCF assumptions constant.",
            "按上方收盘价反推，在其他折现假设不变时，未来五年营收需以这一年均增速增长，模型估值才与收盘价相符。")}</p>
          <p className={hint}>{t("Base growth assumption","基准增速假设")} {pct(model.growth)} · {t("Difference","相差")} {fmt((implied-model.growth)*100)} {t("pp","个百分点")}</p>
        </> : <p className={hint}>{t("No solution between −90% and 200% under these assumptions.","按当前假设，在 −90% 至 200% 的增速区间内无解。")}</p>)}
      </div>
    </Module>
    <Module index={6} title={t("Investment conclusion","投资结论")} source={t("Filings · Screens · DCF","财报 · 策略 · 现金流折现")}>
    <ValuationSummary report={report} review={review} relative={relative} signals={signals} implied={implied} model={model} base={result} simulation={scenarios.result} price={price} stamp={quote.quote?.stamp}/>
    </Module></>}
    {!result&&!(needsCash&&checking)&&<Module index={6} title={t("Investment conclusion","投资结论")} source="DCF"><div className={panel+" space-y-3 text-sm leading-6"}>
      <h4 className="font-semibold">{t("Insufficient evidence for a price range","暂缺可靠的估值区间")}</h4>
      <p>{t("No rating or trading range. A positive cash margin, revenue, share count and valid discount rate are required. Check the financial inputs before using this model.","暂不判断是否值得买入，也不生成买卖区间。需先核对营收、净债务、股数、正的现金流率及有效折现率等参数。")}</p>
      {review?.overall&&<p><b>{t("Operating evidence","经营表现")} · </b>{review.overall}</p>}
      {review?.exposure&&<p><b>{t("Downside","风险传导")} · </b>{review.exposure}</p>}
      {review?.monitor&&<p><b>{t("What to verify","下期验证")} · </b>{review.monitor}</p>}
    </div></Module>}
  </div>;
}

export function MaturityWall({report}:{report:Report}){
  const t=useLabels();
  const maturities=["y1","y2","y3","y4","y5","after5"].map(k=>amount(report,"debt_principal_maturing_"+k));
  const max=Math.max(1,...maturities.filter(Number.isFinite));
  return <div className={panel}><h3 className="my-3 text-sm font-semibold"><Term id="maturity_due" label={t("Principal due after fiscal year-end","财年末后到期本金")}/></h3>
          {maturities.some(Number.isFinite)?maturities.map((n,i)=><div key={i} className="flex items-center gap-3 py-2 text-xs">
            <span className="w-16">{i===5?t("After 5y","五年后"):t("Year ","第 ")+(i+1)+t(""," 年")}</span>
            <div className="h-2 flex-1 rounded bg-page"><div className="h-2 rounded bg-good" style={{width:(Number.isFinite(n)?Math.max(n/max,0)*100:0)+"%"}}/></div>
            <span className="num w-20 text-right">{Number.isFinite(n)?formatValue(n,"USD"):"—"}</span></div>)
            : <p className={hint}>{t("No standardized maturity schedule. See the debt notes in the annual filing.","缺少标准化的到期表，请查阅年报债务附注。")}</p>}
          <p className={hint}>{t("Missing disclosures appear as dashes. Check the statements for sources and the filing for terms.","缺失披露以横线表示。请在报表中查看来源，在原文中核实条款。")}</p>
        </div>;
}

export function Bonds({report,treasury}:{report?:Report;treasury?:MarketDefaults["treasury"]}) {
  const t=useLabels(),tr=useTranslation();
  const [solvePrice,toggle]=useState(false);
  const {input,values:v}=useFields({coupon:"5",years:"10",freq:"2",price:"100",yield:"5",shock:"100",benchmark:percentInput(treasury?.value)});
  const coupon=parse(v.coupon)/100,years=parse(v.years),freq=parse(v.freq);
  const y=solvePrice?parse(v.yield)/100:ytm(coupon,years,freq,parse(v.price));
  const base=y==null?null:bond(coupon,years,freq,y);
  const shock=parse(v.shock);
  const cards=report?.cards.filter(c=>["net_debt_to_ebitda","debt_to_ebitda","interest_coverage","ebitda_to_interest","fcf_to_debt","current_ratio","debt_to_assets"].includes(c.metric_id))??[];
  return <div className="space-y-4">
    {report && <section className={panel+" space-y-3"}>
      <h3 className="font-semibold">{t("Issuer credit","发行人信用")} · FY{report.latest_fiscal_year}</h3>
      <Stats ids={["total_debt","net_debt","cash_and_short_term_investments","free_cash_flow"]} items={["total_debt","net_debt","cash_and_short_term_investments","free_cash_flow"].map(id=>
        [tr(report.names[id]),Number.isFinite(amount(report,id))?formatValue(amount(report,id),"USD"):"—"])}/>
      <div className="min-w-0">
        <div className="min-w-0 overflow-auto"><table className="fs-data">
          <thead><tr><th>{t("Credit ratios","信用比率")}</th>{cards[0]?.trend.slice(-3).map(c=><th key={c.fiscal_year}>FY{c.fiscal_year}</th>)}</tr></thead>
          <tbody>{cards.map(c=><tr key={c.metric_id}><th><Term id={c.metric_id} label={tr(c.name_en)}/></th>{c.trend.slice(-3).map(x=><td key={x.fiscal_year}>{formatValue(x.value,c.unit)}</td>)}</tr>)}</tbody>
        </table></div>
      </div>
    </section>}
    <section className={panel+" space-y-4"}>
      <h3 className="font-semibold">{t("Bond calculator","债券计算器")}</h3>
      <p className={hint}>{t("Illustrative inputs. Enter your own bond terms. Fixed coupons, redemption at 100, settlement on a coupon date, no calls or defaults.",
        "以下为示例，请填入实际债券条款。假设固定息票、面值 100、付息日结算、无赎回或违约。")}</p>
      <div className="flex gap-2">{[t("Solve for yield","求到期收益率"),t("Solve for price","求价格")].map((label,i)=>
        <button key={i} onClick={()=>toggle(!!i)} aria-pressed={solvePrice===!!i} className="rounded-lg border border-line px-3 py-2 text-sm aria-pressed:bg-good-soft aria-pressed:text-good">{label}</button>)}</div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {input("coupon",t("Annual coupon (%)","年票息 (%)"))}{input("years",t("Years left","剩余年限"))}
        {input("freq",t("Payments / year (1, 2, 4)","年付息次数 (1, 2, 4)"))}
        {solvePrice?input("yield",t("Yield (%)","到期收益率 (%)")):input("price",t("Price per 100","每百元价格"))}
        {input("shock",t("Yield shock (bp)","收益率变动 (基点)"))}{input("benchmark",t("Benchmark yield (%)","基准收益率 (%)")+(treasury?" · "+t("US 10Y","美国十年期国债")+" "+treasury.asOf:""),t("Optional","可选"))}
      </div>
      {base && y!=null ? <>
        <Stats ids={["price","yield","duration","convexity","current_yield","spread","dv01","duration_change"]} items={[[t("Price","价格"),fmt(base.price)],[t("Yield to maturity","到期收益率"),pct(y)],
          [t("Modified duration","修正久期"),fmt(base.duration)],[t("Convexity","凸性"),fmt(base.convexity)],
          [t("Current yield","当期收益率"),pct(coupon*100/base.price)],[t("Spread (bp)","利差 (基点)"),fmt((y-parse(v.benchmark)/100)*10000,0)],
          [t("DV01 per 100","每百元基点价值"),fmt(base.duration*base.price/10000,4)],
          [t("Duration estimate","久期估算变幅"),pct(-base.duration*shock/10000)]]}/>
        <div className="overflow-x-auto"><table className="fs-data"><thead><tr>
          <th><Term id="shock" label={t("Shift (bp)","变动 (基点)")}/></th><th><Term id="yield" label={t("Yield","收益率")}/></th><th><Term id="price" label={t("Price","价格")}/></th><th><Term id="change" label={t("Change","价格变化")}/></th></tr></thead>
          <tbody>{[...new Set([-200,-100,0,100,200,shock])].filter(Number.isFinite).sort((a,b)=>a-b).map(s=>{
            const rate=y+s/10000;
            const p=bond(coupon,years,freq,rate)?.price;
            return <tr key={s} className={s===shock?"bg-good-soft text-good":""}><th>{s>0?"+":""}{s}</th><td>{pct(rate)}</td><td>{fmt(p)}</td><td>{pct(p?p/base.price-1:null)}</td></tr>;
          })}</tbody></table></div>
      </>:<p role="status" className="text-sm text-bad">{t("Check price, coupon and term. Use whole coupon periods up to 100 years. Yield search runs from −50% to 150%.","请核对价格、票息及期限。须为完整付息周期，最长 100 年。收益率求解区间 −50% 至 150%。")}</p>}
    </section>
  </div>;
}
