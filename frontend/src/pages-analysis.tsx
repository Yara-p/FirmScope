import { useState } from "react";
import { useTranslation } from "./i18n/language";
import { bond, dcf, impliedGrowth, median, ytm } from "./pages-models";
import { amount, csv, field, fmt, hint, panel, pct, Stats, usd, useLabels } from "./pages-common";
import type { Report } from "./pages-research";
import { formatValue } from "./lib/format";

const parse = (v:string) => v.trim() ? Number(v) : NaN;
const initial = (v:number) => Number.isFinite(v) ? String(+v.toPrecision(8)) : "";

function useFields<T extends Record<string,string>>(defaults:T) {
  const [values,set] = useState(defaults);
  function input(key:keyof T,label:string,placeholder="") {
    return <label className={hint}>{label}
      <input type="number" step="any" className={field+" num"} value={values[key]} placeholder={placeholder}
        onChange={e=>set({...values,[key]:e.target.value})}/>
    </label>;
  }
  return {values,input,reset:()=>set(defaults),set};
}

function CapitalCost({apply}:{apply:(rate:string)=>void}) {
  const t=useLabels();
  const {values:v,input}=useFields({rf:"",beta:"",erp:"",cost:"",tax:"",weight:""});
  const equity=parse(v.rf)+parse(v.beta)*parse(v.erp);
  const tax=parse(v.tax)/100,weight=parse(v.weight)/100;
  const debt=parse(v.cost)*(1-tax);
  const rate=equity*(1-weight)+debt*weight;
  const valid=Number.isFinite(rate) && rate>0 && tax>=0 && tax<=1 && weight>=0 && weight<=1;
  return <details className="rounded-lg border border-line px-3 py-2 text-sm">
    <summary className="cursor-pointer font-medium text-good">{t("Estimate discount rate with WACC","计算加权平均资本成本 (WACC)")}</summary>
    <p className={hint+" my-2"}>{t("Supply your assumptions. Cost of equity equals the risk-free rate plus beta times the equity premium. Weight equity and after-tax debt by market value.",
      "请自行输入假设。权益成本为无风险利率加上贝塔系数乘以股权风险溢价。按市值对权益成本与税后债务成本加权。")}</p>
    <div className="mb-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
      {input("rf",t("Risk-free rate (%)","无风险利率 (%)"))}{input("beta",t("Equity beta","权益贝塔"))}
      {input("erp",t("Equity premium (%)","股权溢价 (%)"))}{input("cost",t("Pre-tax debt cost (%)","税前债务成本 (%)"))}
      {input("tax",t("Tax rate (%)","税率 (%)"))}{input("weight",t("Debt weight (%)","债务占比 (%)"))}
    </div>
    <Stats items={[[t("Cost of equity","权益成本"),pct(equity/100)],[t("After-tax cost","税后债务成本"),pct(debt/100)],["WACC",valid?pct(rate/100):"—"]]}/>
    <button disabled={!valid} className="mt-3 text-good disabled:text-muted" onClick={()=>apply(String(+rate.toFixed(3)))}>
      {t("Use WACC in DCF","将 WACC 用于现金流折现")}</button>
  </details>;
}

export function Valuation({report,ticker}:{report?:Report;ticker:string}) {
  const t=useLabels();
  const metric=(id:string)=>report?.cards.find(c=>c.metric_id===id);
  const mm=(id:string)=>amount(report,id)/1e6;
  const growth=metric("revenue_cagr_3y")?.current.value;
  const margin=median(metric("fcf_margin")?.trend.map(c=>c.value)??[]);
  const {values:v,input,reset,set}=useFields({
    price:"", sales:initial(mm("revenue")), shares:initial(mm("diluted_shares")), debt:initial(mm("net_debt")),
    growth:growth==null?"":String(+Math.min(25,Math.max(-10,growth*100)).toFixed(3)),
    margin:margin!=null && margin>0?String(+(margin*100).toFixed(3)):"", rate:"10", terminal:"2.5",
  });
  const price=parse(v.price);
  const model={sales:parse(v.sales),shares:parse(v.shares),debt:parse(v.debt),growth:parse(v.growth)/100,
    margin:parse(v.margin)/100,rate:parse(v.rate)/100,terminal:parse(v.terminal)/100};
  const result=dcf(model);
  const cap=price>0 && model.shares>0 ? price*model.shares : NaN;
  const ev=cap+model.debt;
  const multiple=(num:number,den:number)=>den>0 && Number.isFinite(num)?fmt(num/den)+"×":"—";
  const money=(v:number)=>Number.isFinite(v)?Math.abs(v)>=1000?formatValue(v*1e6,"USD"):usd(v)+"M":"—";
  const scenarios:[string,number,number][]=[[t("Bear","悲观"),-3,-2],[t("Base","基准"),0,0],[t("Bull","乐观"),3,2]];
  const rates=[-1,0,1].map(d=>model.rate+d/100);
  const terminals=[-1,0,1].map(d=>model.terminal+d/100);
  return <div className="space-y-4">
    <section className={panel+" space-y-4"}>
      <div className="flex justify-between gap-3"><h2 className="font-semibold">{t("Valuation & DCF","估值与现金流折现","估值与 DCF")}</h2>
        <button className="text-sm text-good" onClick={reset}>{t("Reset inputs","重置参数")}</button></div>
      <p className={hint}>{report && "FY"+report.latest_fiscal_year+" · "}{t("Enter a price in USD. Annual diluted shares are a proxy. Adjust for splits, share classes and recent changes. All fields are editable.",
        "请输入美元股价。默认采用年度稀释股数，请按拆股、股类及最新数据调整。所有参数均可修改。")}</p>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {input("price",t("Share price ($)","每股价格 ($)"),t("Your quote","手动输入"))}
        {input("sales",t("Revenue ($M)","营收 (百万美元)"))}
        {input("shares",t("Shares (M)","股数 (百万股)"))}
        {input("debt",t("Net debt ($M)","净债务 (百万美元)"))}
      </div>
      {price>0 && <Stats items={[
        [t("Market cap","市值"),money(cap)],[t("Enterprise value","企业价值"),money(ev)],
        ["P/E",multiple(price,amount(report,"eps_diluted"))],["P/S",multiple(cap,model.sales)],
        ["P/B",multiple(cap,mm("equity"))],["P/FCF",multiple(cap,mm("free_cash_flow"))],
        ["EV/EBITDA",multiple(ev,mm("ebitda"))],["EV/Sales",multiple(ev,model.sales)],
        ["EV/EBIT",multiple(ev,mm("operating_income"))],[t("FCF yield","自由现金流收益率"),pct(mm("free_cash_flow")/cap)],
        [t("Dividend yield","股息率"),pct(mm("dividends_paid")/cap)],[t("Earnings yield","盈利收益率"),pct(amount(report,"eps_diluted")/price)]
      ]}/>}
      <h3 className="border-t border-line pt-4 font-semibold">{t("10-year discounted cash flow","十年现金流折现")}</h3>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {input("growth",t("Years 1–5 growth (%)","前五年增长率 (%)"))}
        {input("margin",t("FCF margin (%)","自由现金流率 (%)"))}
        {input("rate",t("Discount rate (%)","折现率 (%)"))}
        {input("terminal",t("Terminal growth (%)","永续增长率 (%)"))}
      </div>
      <p className={hint}>{t("Where available, growth starts at 3-year revenue CAGR capped at −10% to 25%. It fades to terminal growth over years 6–10. Margin starts at the positive median of available FCF margins over five years. Operating cash flow less capex approximates firm cash flow and can include interest. Rates are illustrative. Review all assumptions.",
      "默认增长率采用三年营收复合增速，限制在 −10% 至 25%，第六至十年线性过渡至永续增速。利润率默认取近五年可用自由现金流率的中位数（须为正）。经营现金流减资本开支近似企业现金流，可能包含利息。折现率与永续增速仅为示例，请核对假设。")}</p>
      <CapitalCost apply={rate=>set({...v,rate})}/>
      {result ? <div className="rounded-lg border border-good/30 p-2"><Stats items={[
        [t("Model value / share","模型每股价值"),usd(result.value)],
        [t("Gap to price","相对股价差异"),price>0?pct(result.value/price-1):"—"],
        [t("Implied growth","股价隐含增长率"),pct(impliedGrowth(model,price))],
        [t("Terminal share of EV","终值占企业价值"),pct(result.residual/result.enterprise)],
        [t("PV of cash flows","现金流现值"),money(result.pv)],[t("PV of terminal value","终值现值"),money(result.residual)],
        [t("Model EV","模型企业价值"),money(result.enterprise)],[t("Equity value","股权价值"),money(result.equity)]
      ]}/></div> : <p role="status" className="text-sm text-bad">{t("Fill in all DCF inputs. Revenue, shares, margin and discount rate must be positive. Growth rates must exceed −100% and terminal growth must be below the discount rate.",
        "请填完整参数。收入、股数、现金流率、折现率须为正，增长率须超过 −100%，永续增长率须低于折现率。")}</p>}
      {result && <p className={hint}>{t("Implied growth solves for the first five years at your price between −90% and 200%. A dash indicates missing inputs or no solution in range. Negative equity means modeled EV falls short of net debt.",
        "隐含增长率按输入股价反推前五年增速，范围 −90% 至 200%。横线表示缺失数据或区间内无解。负股权价值表示模型企业价值低于净债务。")}</p>}
    </section>
    {result && <>
    <div className="grid gap-4 md:grid-cols-2">
      <section className={panel}><h3 className="font-semibold">{t("Scenarios","情景分析")}</h3>
        <table className="fs-data"><thead><tr><th></th><th>{t("Growth","增速")}</th><th>{t("Margin","现金流率")}</th><th>{t("Per share","每股")}</th></tr></thead>
        <tbody>{scenarios.map(([label,g,m])=>{
          const growth=model.growth+g/100,margin=model.margin+m/100;
          return <tr key={label}><th>{label}</th><td>{pct(growth)}</td><td>{pct(margin)}</td><td>{usd(dcf({...model,growth,margin})?.value)}</td></tr>;
        })}</tbody></table>
      </section>
      <section className={panel}><h3 className="font-semibold">{t("Sensitivity · value per share","敏感性分析 · 每股价值")}</h3>
        <table className="fs-data"><thead><tr><th>{t("Rate ↓ / Terminal →","折现率 ↓ / 永续增速 →")}</th>{terminals.map((x,i)=><th key={i}>{pct(x)}</th>)}</tr></thead>
        <tbody>{rates.map((rate,i)=><tr key={i}><th>{pct(rate)}</th>{terminals.map((terminal,j)=>
          <td key={j} className={i===1 && j===1?"bg-good-soft font-bold text-good":""}>{usd(dcf({...model,rate,terminal})?.value)}</td>)}</tr>)}</tbody></table>
      </section>
    </div>
    <section className={panel+" min-w-0"}>
      <div className="flex flex-wrap justify-between gap-3"><h3 className="font-semibold">{t("Forecast · USD millions","预测 · 百万美元")}</h3>
      <button className="text-sm text-good" onClick={()=>csv(ticker+"-DCF",[
        ["Sales ($M)","Shares (M)","Net debt ($M)","Growth","Margin","Discount","Terminal","Value per share"],
        [model.sales,model.shares,model.debt,model.growth,model.margin,model.rate,model.terminal,result.value],
        ["Year","Growth","Revenue ($M)","FCF ($M)","PV ($M)"],...result.years.map(y=>[y.year,y.g,y.revenue,y.cash,y.discounted])
      ])}>{t("Export CSV","导出 CSV")} ↓</button></div>
      <div className="overflow-x-auto"><table className="fs-data"><thead><tr>
        <th>{t("Year","年份")}</th><th>{t("Growth","增速")}</th><th>{t("Revenue","营收")}</th><th>FCF</th><th>{t("PV of FCF","现金流现值")}</th></tr></thead>
        <tbody>{result.years.map(y=><tr key={y.year}><th>+{y.year}</th><td>{pct(y.g)}</td><td>{fmt(y.revenue)}</td><td>{fmt(y.cash)}</td><td>{fmt(y.discounted)}</td></tr>)}</tbody>
      </table></div>
    </section></>}
  </div>;
}

export function Bonds({report}:{report?:Report}) {
  const t=useLabels(),tr=useTranslation();
  const [solvePrice,toggle]=useState(false);
  const {input,values:v}=useFields({coupon:"5",years:"10",freq:"2",price:"100",yield:"5",shock:"100",benchmark:""});
  const coupon=parse(v.coupon)/100,years=parse(v.years),freq=parse(v.freq);
  const y=solvePrice?parse(v.yield)/100:ytm(coupon,years,freq,parse(v.price));
  const base=y==null?null:bond(coupon,years,freq,y);
  const shock=parse(v.shock);
  const maturities=["y1","y2","y3","y4","y5","after5"].map(k=>amount(report,"debt_principal_maturing_"+k));
  const max=Math.max(1,...maturities.filter(Number.isFinite));
  const cards=report?.cards.filter(c=>["net_debt_to_ebitda","debt_to_ebitda","interest_coverage","ebitda_to_interest","fcf_to_debt","current_ratio","debt_to_assets"].includes(c.metric_id))??[];
  return <div className="space-y-4">
    {report && <section className={panel+" space-y-3"}>
      <h2 className="font-semibold">{t("Issuer credit","发行人信用")} · FY{report.latest_fiscal_year}</h2>
      <Stats items={["total_debt","net_debt","cash_and_short_term_investments","free_cash_flow"].map(id=>
        [tr(report.names[id]),Number.isFinite(amount(report,id))?formatValue(amount(report,id),"USD"):"—"])}/>
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="min-w-0 overflow-auto"><table className="fs-data">
          <thead><tr><th>{t("Credit ratios","信用比率")}</th>{cards[0]?.trend.slice(-3).map(c=><th key={c.fiscal_year}>FY{c.fiscal_year}</th>)}</tr></thead>
          <tbody>{cards.map(c=><tr key={c.metric_id}><th>{tr(c.name_en)}</th>{c.trend.slice(-3).map(x=><td key={x.fiscal_year}>{formatValue(x.value,c.unit)}</td>)}</tr>)}</tbody>
        </table></div>
        <div><h3 className="my-3 text-sm font-semibold">{t("Principal due after fiscal year-end","财年末后到期本金")}</h3>
          {maturities.some(Number.isFinite)?maturities.map((n,i)=><div key={i} className="flex items-center gap-3 py-2 text-xs">
            <span className="w-16">{i===5?t("After 5y","五年后"):t("Year ","第 ")+(i+1)+t(""," 年")}</span>
            <div className="h-2 flex-1 rounded bg-page"><div className="h-2 rounded bg-good" style={{width:(Number.isFinite(n)?Math.max(n/max,0)*100:0)+"%"}}/></div>
            <span className="num w-20 text-right">{Number.isFinite(n)?formatValue(n,"USD"):"—"}</span></div>)
            : <p className={hint}>{t("No standardized maturity schedule. See the debt notes in the annual filing.","缺少标准化的到期表，请查阅年报债务附注。")}</p>}
          <p className={hint}>{t("Missing disclosures appear as dashes. Check the statements for sources and the filing for terms.","缺失披露以横线表示。请在报表中查看来源，在原文中核实条款。")}</p>
        </div>
      </div>
    </section>}
    <section className={panel+" space-y-4"}>
      <h2 className="font-semibold">{t("Bond calculator","债券计算器")}</h2>
      <p className={hint}>{t("Illustrative inputs. Enter your own bond terms. Fixed coupons, redemption at 100, settlement on a coupon date, no calls or defaults.",
        "以下为示例，请填入实际债券条款。假设固定息票、面值 100、付息日结算、无赎回或违约。")}</p>
      <div className="flex gap-2">{[t("Solve for yield","求到期收益率"),t("Solve for price","求价格")].map((label,i)=>
        <button key={i} onClick={()=>toggle(!!i)} aria-pressed={solvePrice===!!i} className="rounded-lg border border-line px-3 py-2 text-sm aria-pressed:bg-good-soft aria-pressed:text-good">{label}</button>)}</div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {input("coupon",t("Annual coupon (%)","年票息 (%)"))}{input("years",t("Years left","剩余年限"))}
        {input("freq",t("Payments / year (1, 2, 4)","年付息次数 (1, 2, 4)"))}
        {solvePrice?input("yield",t("Yield (%)","到期收益率 (%)")):input("price",t("Price per 100","每百元价格"))}
        {input("shock",t("Yield shock (bp)","收益率变动 (基点)"))}{input("benchmark",t("Benchmark yield (%)","基准收益率 (%)"),t("Optional","可选"))}
      </div>
      {base && y!=null ? <>
        <Stats items={[[t("Price","价格"),fmt(base.price)],[t("Yield to maturity","到期收益率"),pct(y)],
          [t("Modified duration","修正久期"),fmt(base.duration)],[t("Convexity","凸性"),fmt(base.convexity)],
          [t("Current yield","当期收益率"),pct(coupon*100/base.price)],[t("Spread (bp)","利差 (基点)"),fmt((y-parse(v.benchmark)/100)*10000,0)],
          [t("DV01 per 100","每百元基点价值"),fmt(base.duration*base.price/10000,4)],
          [t("Duration estimate","久期估算变幅"),pct(-base.duration*shock/10000)]]}/>
        <div className="overflow-x-auto"><table className="fs-data"><thead><tr>
          <th>{t("Shift (bp)","变动 (基点)")}</th><th>{t("Yield","收益率")}</th><th>{t("Price","价格")}</th><th>{t("Change","价格变化")}</th></tr></thead>
          <tbody>{[...new Set([-200,-100,0,100,200,shock])].filter(Number.isFinite).sort((a,b)=>a-b).map(s=>{
            const rate=y+s/10000;
            const p=bond(coupon,years,freq,rate)?.price;
            return <tr key={s} className={s===shock?"bg-good-soft text-good":""}><th>{s>0?"+":""}{s}</th><td>{pct(rate)}</td><td>{fmt(p)}</td><td>{pct(p?p/base.price-1:null)}</td></tr>;
          })}</tbody></table></div>
      </>:<p role="status" className="text-sm text-bad">{t("Check price, coupon and term. Use whole coupon periods up to 100 years. Yield search runs from −50% to 150%.","请核对价格、票息及期限。须为完整付息周期，最长 100 年。收益率求解区间 −50% 至 150%。")}</p>}
    </section>
  </div>;
}
