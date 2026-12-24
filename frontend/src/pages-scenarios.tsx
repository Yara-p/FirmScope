import { useTranslation } from "./i18n/language";
import { useMemo, useState } from "react";
import { Histogram,Tornado } from "./components/valuation/DcfPanel";
import { median, simulate, type Inputs } from "./pages-models";
import { field,fmt,hint,panel,pct,usd,useLabels } from "./pages-common";
import type { MarketDefaults, Report } from "./pages-research";
import { useSaved } from "./pages-profile";

export function Simulations({model,price}:{model:Inputs;price:number}){
  const t=useLabels();
  const [widths,set]=useState(["3","2","1","0.5"]);
  const {sales,growth,margin,rate,terminal,debt,shares}=model;
  const result=useMemo(()=>simulate({sales,growth,margin,rate,terminal,debt,shares},widths.map(w=>w?Number(w)/100:NaN)),
    [sales,growth,margin,rate,terminal,debt,shares,widths]);
  const quote=price>0?price:null;
  return <div className="space-y-3">
    {result?<><div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {[result.bear,result.base,result.bull,result.dist.p50].map((val,i)=>
        <div key={i} className={"rounded-xl border bg-card p-3 "+(i===1?"border-good":"border-line")}>
          <div className={hint}>{[t("Bear","悲观"),t("Base","基准"),t("Bull","乐观"),t("Simulated median P50","模拟中位数 P50")][i]}</div>
          <b className="num text-xl">{usd(val)}</b> {quote && <span className={"text-sm "+(val>=quote?"text-up":"text-down")}>{pct(val/quote-1)}</span>}
          {i===3 && <p className={hint}>80% · {usd(result.dist.p10)} – {usd(result.dist.p90)}</p>}
        </div>)}
    </div>
    <p className={hint}>{t("Bear and bull scenarios combine the extremes of the selected assumptions.","悲观与乐观情景分别组合所选假设的极端值。")}</p>
    <div className="grid gap-3 md:grid-cols-2">
      <div className="rounded-xl border border-line bg-card p-3"><h3 className="mb-2 text-sm font-semibold">{t("Simulation distribution","模拟分布")}</h3>
        <Histogram dist={result.dist} price={quote}/>
        <p className={hint}>{t("10,000 simulations. Illustrative values only.","10,000 次模拟，仅作示例。")}
          {quote && " "+pct(result.values.filter(x=>x>quote).length/result.values.length)+t(" exceed the entered price."," 高于输入的价格。")}</p>
      </div>
      <div className="rounded-xl border border-line bg-card p-3"><h3 className="mb-2 text-sm font-semibold">{t("Most influential assumptions","关键敏感因素")}</h3>
        <Tornado rows={result.rows} base={result.base} price={quote}/></div>
    </div></>:<p role="status" className="text-sm text-bad">{t("Narrow the ranges to keep margins positive and the lowest WACC above the highest terminal growth. Use at least one nonzero range.",
      "请缩小区间以保持现金流率为正且最低折现率高于最高永续增速。至少一个区间需非零。")}</p>}
    <section className="rounded-xl border border-line bg-card p-3 text-xs leading-5">
      <h3 className="mb-1 text-sm font-semibold">{t("About discounted cash flow","什么是现金流折现")}</h3>
      <p>{t("The model discounts ten years of projected free cash flow and a terminal value to today. It then subtracts net debt and divides by diluted shares to estimate a value per share.",
        "模型将未来十年的自由现金流与终值折算为现值，减去净债务，再除以稀释后股数，估算每股价值。")}</p>
      <h3 className="mt-3 mb-1 text-sm font-semibold">{t("How the ranges are set","情景区间的设定")}</h3>
      <ol className="list-decimal space-y-1 pl-5">
        <li>{t("Revenue growth","营收增长")} · {pct(growth)} {t("for years 1–5, fading to","用于前五年，第六至十年逐步过渡至")} {pct(terminal)}{t(" by year 10.","。")}</li>
        <li>{t("FCF margin","自由现金流率")} · {pct(margin)} {t("of revenue converts to free cash flow.","，即每单位营收中转化为自由现金流的比例。")}</li>
        <li>{t("Discount rate","折现率")} · {pct(rate)} · {t("Terminal growth","永续增长率")} · {pct(terminal)}</li>
      </ol>
    </section>
    <details className={panel}>
      <summary className="cursor-pointer text-sm font-medium">{t("Scenario ranges · ± percentage points","情景区间 · ± 百分点")}</summary>
      <div className="my-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[t("Growth","增速"),t("FCF margin","现金流率"),t("WACC","加权平均资本成本","WACC"),t("Terminal growth","永续增长率")].map((label,i)=>
          <label key={i} className={hint}>{label} ±<input className={field} min="0" type="number" step="any" value={widths[i]} onChange={e=>set(widths.map((w,j)=>i===j?e.target.value:w))}/></label>)}
      </div>
      <p className={hint}>{t("Independent triangular distributions centered on your assumptions. Bear combines lower growth, margin and terminal growth with a higher discount rate. Bull reverses these changes. A fixed seed makes repeated runs comparable.",
        "使用以基准假设为中心的独立三角分布。悲观情景采用较低增速、现金流率和永续增速，搭配较高折现率，乐观情景相反。随机种子固定，便于比较。")}</p>
    </details>
  </div>;
}

export function Multiples({report,ticker,price,model,benchmark,year,market}:{market?:MarketDefaults;report:Report;ticker:string;price:number;model:Inputs;benchmark?:Record<string,number>;year?:string}){
  const t=useLabels();
  const history=useSaved("firmscope.public.price-history."+ticker);
  const table=report.financials!;
  const saved=history.text.split(",");
  const shares=table.rows.find(row=>row.metric_id==="diluted_shares")?.cells;
  const defaults=table.years.map((_,i)=>{
    const date=shares?.[i]?.period_end, count=shares?.[i]?.value;
    if(!count || !date || !market?.history) return;
    // Avoid applying unadjusted prices across large changes in the reported share count.
    if(shares.slice(i).some(c=>!c.value || Math.abs(c.value/count-1)>.25)) return;
    return market.history[date];
  });
  const prices=table.years.map((y,i)=>saved.find(s=>s.startsWith(y+"="))?.split("=")[1]??defaults[i]?.value.toString()??"");
  function values(p:number,i:number){
    const at=(key:string)=>table.rows.find(r=>r.metric_id===key)?.cells.at(i)?.value??NaN;
    const cap=p*(i===-1?model.shares*1e6:at("diluted_shares"));
    const ev=cap+(i===-1?model.debt*1e6:at("net_debt"));
    const divide=(n:number,d:number)=>d>0 && p>0?n/d:NaN;
    return [divide(p,at("eps_diluted")),divide(cap,i===-1?model.sales*1e6:at("revenue")),divide(cap,at("equity")),
      divide(ev,at("ebitda")),divide(ev,at("operating_income")),divide(cap,at("free_cash_flow")),divide(at("free_cash_flow"),cap),divide(ev,i===-1?model.sales*1e6:at("revenue")),divide(at("operating_income"),ev)];
  }
  const tr=useTranslation();
  const current=values(price,-1);
  const past=prices.map((p,i)=>values(Number(p),i));
  const names=["P/E","P/S","P/B","EV/EBITDA","EV/EBIT","P/FCF","FCF Yield","EV/Sales","EBIT / EV"];
  const display=(n:number,i:number)=>!Number.isFinite(n)?"—":i===6||i===8?pct(n):fmt(n)+"×";
  return <div className="space-y-3">
    <details><summary className="cursor-pointer text-xs text-good">{t("Compare with historical prices","与历史价格比较")}</summary>
      <p className={hint}>{t("Dated defaults use SEC fund holdings on the fiscal year-end date. Check for stock splits against reported EPS. Edits stay in this browser.","带日期的默认股价来自财年末当天的 SEC 基金持仓。请核对与每股收益的拆股口径。修改保存在本机。")}</p>
      <div className="grid grid-cols-3 gap-2">{table.years.map((y,i)=><label key={y} className={hint}>FY{y} ($)
        {defaults[i] && Number(prices[i])===defaults[i].value && <a href={defaults[i].url} target="_blank" rel="noreferrer" className="text-good"> · {defaults[i].asOf} ↗</a>}
        <input type="number" step="any" className={field} value={prices[i]} onChange={e=>history.save([...saved.filter(s=>s && !s.startsWith(y+"=")),y+"="+e.target.value].join(","))}/></label>)}</div>
      <div className="overflow-x-auto"><table className="fs-data">
        <thead><tr><th>{t("Metric","指标")}</th>{table.years.map(y=><th key={y}>FY{y}</th>)}</tr></thead>
        <tbody>{names.map((name,i)=><tr key={name}><th>{tr(name)}</th>
          {past.map((row,j)=><td key={j}>{display(row[i],i)}</td>)}</tr>)}</tbody>
      </table></div>
    </details>
    <div className="overflow-x-auto rounded-xl border border-line bg-card">
      <table className="fs-data min-w-[540px] [&_td]:px-3 [&_th]:px-3">
        {[
          {title:t("Earnings multiples","盈利倍数"),indices:[0,8]},
          {title:t("Enterprise value multiples","企业价值倍数"),indices:[7,3,4]},
          {title:t("Cash flow and assets","现金流与资产"),indices:[6,5,1,2]}
        ].map(({title,indices})=><tbody key={indices[0]}>
          <tr className="bg-neutral-soft text-xs text-muted"><th>{title}</th><th>{market?.stock && price===market.stock.value?market.stock.asOf:t("Input","输入值")}</th>
            <th className="w-[39%] text-left">{t("Company history","公司历史")} · {table.years.length} {t("years","年")}</th>
            <th className="text-left">{t("Industry comparison","行业对比")}{benchmark?" · "+year:""}</th></tr>
          {indices.map(i=>{
            const name=names[i];
            const xs=past.map(row=>row[i]).filter(Number.isFinite);
            const lo=Math.min(...xs),hi=Math.max(...xs),mid=median(xs);
            const position=(v:number)=>Math.min(100,Math.max(0,hi>lo?(v-lo)/(hi-lo)*100:50))+"%";
            const peer=benchmark?.[["pe","ps","pb","ev_ebitda","ev_ebit","","","ev_sales",""][i]];
            return <tr key={i}><th>{tr(name)}</th><td className="text-base font-bold">{display(current[i],i)}</td>
              <td className="text-left text-[11px] text-muted">{xs.length>=2?<>
                <div className="relative my-1 h-1 rounded bg-neutral-soft">
                  <span className="absolute -top-1 h-3 w-px bg-muted" style={{left:position(mid!)}}/>
                  {Number.isFinite(current[i]) && <span className="absolute -top-1 size-3 -translate-x-1/2 rounded-full bg-good" style={{left:position(current[i])}}/>}
                </div>
                <div className="flex justify-between gap-2"><span>{t("Min","最低")} {display(lo,i)}</span><span>{t("Median","中位数")} {display(mid!,i)}</span><span>{t("Max","最高")} {display(hi,i)}</span></div>
              </>:t("Enter at least two year-end prices","请至少输入两年年末股价")}</td>
              <td className="text-left">{peer!=null?"Damodaran "+display(peer,i):"—"}</td>
            </tr>;
          })}
        </tbody>)}
      </table>
    </div>
  </div>;
}
