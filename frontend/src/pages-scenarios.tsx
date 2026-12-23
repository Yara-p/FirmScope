import { useTranslation } from "./i18n/language";
import { useMemo, useState } from "react";
import { Histogram,Tornado } from "./components/valuation/DcfPanel";
import { simulate, type Inputs } from "./pages-models";
import { field,fmt,hint,panel,pct,usd,useLabels } from "./pages-common";
import type { Report } from "./pages-research";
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
        <div key={i} className={"rounded-xl border bg-card p-4 "+(i===1?"border-good":"border-line")}>
          <div className={hint}>{[t("Bear","悲观"),t("Base","基准"),t("Bull","乐观"),t("Simulated median P50","模拟中位数 P50")][i]}</div>
          <b className="num text-xl">{usd(val)}</b> {quote && <span className={"text-sm "+(val>=quote?"text-up":"text-down")}>{pct(val/quote-1)}</span>}
          {i===3 && <p className={hint}>80% · {usd(result.dist.p10)} – {usd(result.dist.p90)}</p>}
        </div>)}
    </div>
    <div className="grid gap-3 md:grid-cols-2">
      <div className={panel}><h3 className="mb-3 text-sm font-medium">{t("Simulation distribution","模拟分布")}</h3>
        <Histogram dist={result.dist} price={quote}/>
        <p className={hint}>{t("10,000 simulations. Illustrative values only.","10,000 次模拟，仅作示例。")}
          {quote && " "+pct(result.values.filter(x=>x>quote).length/result.values.length)+t(" exceed the entered price."," 高于输入的价格。")}</p>
      </div>
      <div className={panel}><h3 className="mb-3 text-sm font-medium">{t("Most influential assumptions","关键敏感因素")}</h3>
        <Tornado rows={result.rows} base={result.base} price={quote}/></div>
    </div></>:<p role="status" className="text-sm text-bad">{t("Narrow the ranges to keep margins positive and the lowest WACC above the highest terminal growth. Use at least one nonzero range.",
      "请缩小区间以保持现金流率为正且最低折现率高于最高永续增速。至少一个区间需非零。")}</p>}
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

export function Multiples({report,ticker,price,model,benchmark,year}:{report:Report;ticker:string;price:number;model:Inputs;benchmark?:Record<string,number>;year?:string}){
  const t=useLabels();
  const history=useSaved("firmscope.public.price-history."+ticker);
  const table=report.financials!;
  const saved=history.text.split(",");
  const prices=table.years.map(y=>saved.find(s=>s.startsWith(y+"="))?.split("=")[1]??"");
  function values(p:number,i:number){
    const at=(key:string)=>table.rows.find(r=>r.metric_id===key)?.cells.at(i)?.value??NaN;
    const cap=p*(i===-1?model.shares*1e6:at("diluted_shares"));
    const ev=cap+(i===-1?model.debt*1e6:at("net_debt"));
    const divide=(n:number,d:number)=>d>0 && p>0?n/d:NaN;
    return [divide(p,at("eps_diluted")),divide(cap,i===-1?model.sales*1e6:at("revenue")),divide(cap,at("equity")),
      divide(ev,at("ebitda")),divide(ev,at("operating_income")),divide(cap,at("free_cash_flow")),divide(at("free_cash_flow"),cap)];
  }
  const tr=useTranslation();
  const current=values(price,-1);
  const past=prices.map((p,i)=>values(Number(p),i));
  return <div className="space-y-3">
    <details><summary className="cursor-pointer text-xs text-good">{t("Compare with historical prices","与历史价格比较")}</summary>
      <p className={hint}>{t("Enter fiscal year-end prices on the same split basis as each year’s reported EPS. Saved in your browser.","请按各年每股收益相同的拆股口径输入财年末股价。保存在本机。")}</p>
      <div className="grid grid-cols-3 gap-2">{table.years.map((y,i)=><label key={y} className={hint}>FY{y} ($)
        <input type="number" step="any" className={field} value={prices[i]} onChange={e=>history.save(table.years.map((yr,j)=>yr+"="+(j===i?e.target.value:prices[j])).join(","))}/></label>)}</div>
    </details>
    <div className="overflow-x-auto rounded-xl border border-line bg-card px-3">
      <table className="fs-data"><thead><tr><th>{t("Metric","指标")}</th><th>{t("Current","当前")}</th>
        {benchmark && <th>Damodaran {year}</th>}{table.years.map(y=><th key={y}>FY{y}</th>)}<th className="hidden md:table-cell">{t("Historical range","历史区间")}</th></tr></thead>
        <tbody>{["P/E","P/S","P/B","EV/EBITDA","EV/EBIT","P/FCF","FCF Yield"].map((name,i)=>{
          const xs=past.map(row=>row[i]).filter(Number.isFinite);
          const display=(n:number)=>!Number.isFinite(n)?"—":i===6?pct(n):fmt(n)+"×";
          const lo=Math.min(...xs,current[i]),hi=Math.max(...xs,current[i]);
          return <tr key={i}><th>{tr(name)}</th><td className="font-bold text-good">{display(current[i])}</td>
            {benchmark && <td>{display(benchmark[["pe","ps","pb","ev_ebitda","ev_ebit","",""][i]])}</td>}
            {past.map((row,j)=><td key={j}>{display(row[i])}</td>)}
            <td className="hidden w-1/4 md:table-cell">{xs.length>=2 && Number.isFinite(current[i])?<div className="relative mx-2 h-1.5 rounded bg-neutral-soft">
              <div className="absolute -top-1 size-3.5 -translate-x-1/2 rounded-full border border-card bg-good" style={{left:(hi>lo?(current[i]-lo)/(hi-lo)*100:50)+"%"}}/>
            </div>:"—"}</td></tr>;
        })}</tbody></table>
    </div>
  </div>;
}
