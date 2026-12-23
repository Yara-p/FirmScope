import { instrumentName } from "./i18n/public-data";
import { useState } from "react";
import Module from "./components/Module";
import { useLanguage, useTranslation } from "./i18n/language";
import { formatValue } from "./lib/format";
import { Bonds } from "./pages-analysis";
import { amount, csv, field, fmt, hint, panel, pct, Stats, useLabels } from "./pages-common";
import { bond, ytm } from "./pages-models";
import type { Entry, Report, Instrument } from "./pages-research";
import { useSaved } from "./pages-profile";

const dollar=(n:number)=>Number.isFinite(n)?formatValue(n,"USD"):"—";
const numeric=(s:string)=>s?.trim()?Number(s):NaN;
function Quotes({instruments,asOf,symbol,benchmark}:{instruments:Instrument[];asOf:string;symbol:string;benchmark:number}){
  const t=useLabels(),tr=useTranslation(),language=useLanguage();
  const display=(b:Instrument)=>instrumentName(b.name,language);
  const saved=useSaved("firmscope.public.bonds."+symbol+"."+asOf);
  const [settle,setDate]=useState(new Date().toISOString().slice(0,10));
  const prices=saved.text.split(",");
  const rows=instruments.map((b,i)=>{
    const years=b.maturity_date?(Date.parse(b.maturity_date)-Date.parse(settle))/31557600000:
      b.maturity_year?b.maturity_year-Number(settle.slice(0,4)):NaN;
    const periods=settle?Math.round(years*2):0;
    const fixed=periods>0 && !b.is_loan && b.rate_type!=="floating" && b.coupon!=null &&
      (b.coupon_max==null || b.coupon_max===b.coupon) && (!b.maturity_year_max||b.maturity_year_max===b.maturity_year);
    const price=numeric(prices[i]);
    const y=fixed?ytm(b.coupon!,periods/2,2,price):null;
    const calc=y==null?null:bond(b.coupon!,periods/2,2,y);
    const shock=(n:number)=>y==null?null:(bond(b.coupon!,periods/2,2,y+n)?.price??NaN)/price-1;
    const coupon=pct(b.coupon)+(b.coupon_max!=null && b.coupon_max!==b.coupon?" – "+pct(b.coupon_max):"");
    const maturity=b.maturity_date||String(b.maturity_year??"—")+(b.maturity_year_max && b.maturity_year_max!==b.maturity_year?"–"+b.maturity_year_max:"");
    return {b,fixed,coupon,maturity,y,price,duration:calc?.duration,spread:y==null?NaN:y*10000-benchmark*100,rate:shock(.01),stress:shock(.02)};
  });
  return <div className="space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className={hint}>{asOf} · {instruments.length} {t("reported instruments or groups","项已披露债项或分组")}</p>
      <label className={hint}>{t("Valuation date","估值日期")} <input type="date" value={settle} className="rounded border border-line bg-card px-2 py-1" onChange={e=>setDate(e.target.value)}/></label>
      <button className="text-xs text-good" onClick={()=>csv(symbol+"-bonds",[
        [t("Instrument","债项"),t("Coupon","票息"),t("Maturity","到期"),t("Reported principal","披露本金"),t("Issue currency","发行币种"),t("Price","价格"),tr("YTM"),t("Spread bp","利差（基点）"),t("Modified duration","修正久期"),t("Rate +1%","利率 +1%"),t("Yield +2%","收益率 +2%")],
        ...rows.map(r=>[display(r.b),r.coupon,r.maturity,r.b.principal,r.b.currency,r.price,r.y,r.spread,r.duration??null,r.rate,r.stress])])}>{t("Export CSV","导出 CSV")} ↓</button>
    </div>
    <div className="max-h-[32rem] overflow-auto rounded-lg border border-line bg-card">
      <table className="fs-data min-w-[900px] [&_td]:px-3 [&_th]:px-3">
        <thead className="sticky top-0 bg-card"><tr>{[t("Bonds","债项"),t("Coupon","票息"),t("Maturity","到期"),t("Principal","本金"),t("Quote / 100","每百元报价"),tr("YTM"),t("Spread (bp)","利差 (基点)"),t("Duration","久期"),"+100 bp","+200 bp"].map(x=><th key={x}>{x}</th>)}</tr></thead>
        <tbody>{rows.map(({b,fixed,coupon,maturity,y,spread,duration,rate,stress},i)=><tr key={i}>
          <th className="max-w-52"><div className="pl-2" title={b.name}>{display(b)} {b.currency}</div></th><td>{coupon}</td><td>{maturity}</td><td>{fmt(b.principal/1e6,2)}M</td>
          <td>{fixed?<input type="number" step="any" aria-label={display(b)+" · "+(i+1)} value={prices[i]??""} placeholder={t("Quote","报价")}
            className="w-20 rounded border border-line bg-page px-2 py-1" onChange={e=>{prices[i]=e.target.value;saved.save(prices.join(","));}}/>:"—"}</td>
          <td>{pct(y)}</td><td>{fmt(spread,0)}</td><td>{fmt(duration)}</td><td className="text-down">{pct(rate)}</td><td className="text-down">{pct(stress)}</td>
        </tr>)}</tbody></table>
    </div>
    <p className={hint}>{t("Estimates assume semiannual coupons, par redemption and whole half-years. Year-only maturities use the difference in calendar years. Grouped ranges, expired issues and incomplete terms are excluded from pricing. Verify currency, seniority, calls and current balances in the filing.",
      "估算假设每半年付息、按面值偿还并取整至半年。仅披露年份时使用年份差。区间、已到期或条款不足的项目不估价。请核对币种、优先级、赎回条款和余额。")}</p>
    {saved.failed && <p role="alert">{t("Quotes could not be saved.","无法保存报价。")}</p>}
  </div>;
}

export function Credit({report:r,entry}: {report?:Report;entry:Entry}){
  const t=useLabels(),tr=useTranslation();
  const d=r?.detail,issues=d?.instruments??[];
  const [benchmark,change]=useState("");
  const [pool,setPool]=useState("");
  const [prior,setPrior]=useState("");
  const [claims,setClaims]=useState("");
  const [price,setPrice]=useState("");
  const [yieldRate,setYield]=useState("");
  const total=amount(r,"total_debt");
  const cash=amount(r,"cash_and_short_term_investments");
  const fields=[["total_debt",t("Total debt","总债务")],["net_debt",t("Net debt","净债务")],["cash_and_short_term_investments",t("Cash & investments","现金及投资")],["free_cash_flow",t("Free cash flow","自由现金流")],["interest_expense",t("Interest expense","利息费用")],["revolver_available",t("Available credit","可用授信")],["long_term_debt_fair_value",t("Long-term debt fair value","长期债务公允价值")]];
  const source=d?<a href={d.url} target="_blank" rel="noreferrer" className="text-xs text-good">10-K · {d.end} ↗</a>:<a className="text-xs text-good" href={"#"+entry[0]+"/filings"}>{tr("申报文件")} →</a>;
  const money=(label:string,v:string,set:(s:string)=>void)=><label className={hint}>{label}<input className={field} type="number" step="any" value={v} onChange={e=>set(e.target.value)}/></label>;
  const available=numeric(pool)-numeric(prior);
  const rate=numeric(yieldRate)/100;
  const equityPrice=numeric(price);
  const fcfYield=equityPrice>0 && amount(r,"diluted_shares")>0?amount(r,"free_cash_flow")/amount(r,"diluted_shares")/equityPrice:NaN;
  const short=amount(r,"debt_principal_maturing_y1");
  return <div className="space-y-6">
    {r && <>
    <Module index={1} title={t("Debt overview","债务全景")} source={"SEC XBRL · FY"+r.latest_fiscal_year}>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{fields.map(([key,label])=>{
        const row=r.financials?.rows.find(row=>row.metric_id===key);
        if(!row?.cells.some(c=>c.value!==null)) return null;
        const max=Math.max(1,...row.cells.map(c=>Math.abs(c.value??0)));
        return <article className="fs-card rounded-xl border border-line bg-card p-4" key={key}>
          <h3 className={hint}>{label}</h3><div className="num text-xl font-bold">{dollar(amount(r,key))}</div>
          <span className={hint}>FY{r.latest_fiscal_year}</span>
          <div className="mt-2 flex h-8 items-end gap-1">{row.cells.map(c=><span key={c.fiscal_year} title={"FY"+c.fiscal_year+" · "+formatValue(c.value,"USD")}
            className={"flex-1 rounded-sm "+((c.value??0)<0?"bg-down/70":"bg-good/60")} style={{height:Math.abs(c.value??0)/max*100+"%"}}/>)}</div>
        </article>;
      })}</div>{source}
    </Module>
    <Module index={2} title={t("Recovery","回收率")} source={t("Illustrative priority waterfall in USD millions","简化偿付顺序，单位百万美元")}>
      <div className={panel+" space-y-3"}>
        <p className={hint}>{t("Enter proceeds after costs, claims paid first and claims of equal priority including your bond. The remainder is shared pro rata. All figures in USD millions.","输入扣除费用后的可分配金额、优先债权及含本债券的同级债权。同级按比例分配。单位为百万美元。")}</p>
        <div className="grid gap-3 sm:grid-cols-3">{money(t("Proceeds","可分配金额"),pool,setPool)}{money(t("Senior claims","优先债权"),prior,setPrior)}{money(t("Same-rank claims","同级债权"),claims,setClaims)}</div>
        <b>{t("Recovery rate","回收率")} · {pct(numeric(pool)>=0 && numeric(prior)>=0 && numeric(claims)>0?Math.max(0,Math.min(1,available/numeric(claims))):null)}</b>
      </div>
    </Module>
    <Module index={3} title={t("Ratings & spreads","评级与利差")} source="SEC · 10-K">
      <div className={panel+" space-y-2"}>
        {d?.ratings.length?d.ratings.map((x,i)=><p key={i} className="text-sm"><b>{x.rating}</b> · {tr(x.scope)} · {x.as_of}</p>):<p className={hint}>{t("No standardized credit rating in this snapshot. Check the filing for the instrument and agency.","快照没有标准化评级，请核对原文中的具体债项和机构。")}</p>}
        {money(t("Benchmark yield for the bond list (%)","债券清单基准收益率 (%)"),benchmark,change)}
        {source}
      </div>
    </Module>
    <Module index={4} title={t("Credit summary","信用总结")} source="SEC XBRL">
      <div className={panel}><Stats items={r.cards.filter(c=>["debt_to_ebitda","interest_coverage","fcf_to_debt","current_ratio"].includes(c.metric_id)).map(c=>[tr(c.name_en),formatValue(c.current.value,c.unit)])}/></div>
    </Module>
    <Module index={5} title={t("Stocks or bonds","买股还是买债")} source={t("Annual FCF per diluted share divided by price","年度每股自由现金流除以股价")}>
      <div className={panel+" space-y-3"}>
        <div className="grid gap-3 sm:grid-cols-2">{money(t("Stock price ($)","股票价格 ($)"),price,setPrice)}{money(t("Bond YTM (%)","债券到期收益率 (%)"),yieldRate,setYield)}</div>
        <Stats items={[[t("FCF yield","自由现金流收益率"),pct(fcfYield)],[tr("YTM"),pct(rate)],[t("Difference","差值"),pct(fcfYield-rate)]]}/>
        <p className={hint}>{t("Annual FCF yield and contractual bond yield carry different risks. Neither measures expected total return.","年度自由现金流收益率和债券到期收益率风险不同，均不代表预期总回报。")}</p>
      </div>
    </Module>
    <Module index={6} title={t("Bond list","债券清单")} source={d?.debtSource==="table"?t("Debt table in the filing","申报文件债务表"):d?.debtSource==="xbrl"?"SEC XBRL":"SEC"}>
      {issues.length && d?<Quotes instruments={issues} symbol={entry[0]} asOf={d.end} benchmark={numeric(benchmark)}/>:<p className={hint}>{t("No issue-level list in this snapshot. See the debt footnote for terms and use the calculator below.","未收录逐笔债项，请参考年报债务附注并使用下方计算器。")}</p>}{source}
    </Module>
    <Module index={7} title={t("Maturities","到期墙")} source={"FY"+r.latest_fiscal_year}>
      <Stats items={[[t("Next 12 months","未来十二个月"),dollar(short)],[t("Cash less year 1","现金减一年内到期额"),dollar(cash-short)],
        [t("Due / debt","到期额占总债务"),pct(total>0?short/total:null)]]}/>
    </Module>
    </>}
    <Bonds report={r}/>
  </div>;
}
