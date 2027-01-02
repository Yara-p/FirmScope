import {useState} from "react";
import {Term} from "./components/MetricInfo";
import {fmt,hint,panel,pct,usd,useLabels} from "./pages-common";
import type {simulate} from "./pages-models";

type Run=NonNullable<ReturnType<typeof simulate>>;
export function Walkthrough({run,price}:{run:Run;price:number}){
  const t=useLabels();
  const [active,choose]=useState(1);
  const names=[t("Bear","悲观"),t("Base","基准"),t("Bull","乐观")];
  const {inputs:m,result:r}=run.cases[active];
  const one=r.years[0],last=r.years[9],future=last.cash*(1+m.terminal),tv=future/(m.rate-m.terminal);
  const gap=price>0?r.value/price-1:null;
  const rows:[string,string,string[]][]=[
    ["growth",t("Annual sales growth · years 1–5","前五年营收年增速"),run.cases.map(c=>pct(c.inputs.growth))],
    ["fcf_margin",t("Cash retained per sale","自由现金流率"),run.cases.map(c=>pct(c.inputs.margin))],
    ["wacc",t("Discount rate","折现率"),run.cases.map(c=>pct(c.inputs.rate))],
    ["terminal",t("Perpetual growth","永续增长率"),run.cases.map(c=>pct(c.inputs.terminal))],
    ["dcf",t("Value per share today","今日每股估值"),run.cases.map(c=>usd(c.result.value))],
    ["gap",t("Difference vs close","相对收盘价"),run.cases.map(c=>price>0?pct(c.result.value/price-1):"—")]
  ];
  const strongest=run.rows[0];
  const variable=rows[["growth","fcf_margin","wacc","terminal_growth"].indexOf(strongest.param)]?.[1];
  const steps=[
    [t("Project sales","预测营收"),t("Year one starts from the sales input. Growth moves in five equal steps toward the perpetual rate in years 6–10.","第一年从基期营收算起。前五年保持同一增速，第六年起分五步过渡到永续增速。"),
      fmt(m.sales)+" × (1 + "+pct(one.g)+") = "+fmt(one.revenue)],
    [t("Convert sales into cash","估算每年能留下的现金"),t("Apply the same cash margin to each year's sales. Year one gives","每年营收乘以固定的自由现金流率。以第一年为例"),
      fmt(one.revenue)+" × "+pct(m.margin)+" = "+fmt(one.cash)],
    [t("Discount the ten cash flows","折算为今天的价值"),t("Divide each cash flow by (1 + discount rate) raised to its year number. Add all ten present values.","第一年现金流除以折现因子，第十年除以该因子的十次方。把十年现值加总。"),
      t("Year 1 ","第 1 年 ")+fmt(one.cash)+" ÷ (1 + "+pct(m.rate)+") = "+fmt(one.discounted)+"  ·  "+t("Total ","十年合计 ")+fmt(r.pv)],
    [t("Include cash after year ten","计入第十年之后的现金流"),t("Year 11 cash equals year 10 cash grown by the perpetual rate. Divide by the discount rate less growth for the year 10 terminal value, then discount ten years.","第十年现金流再增长一年，得到第十一年现金流。除以折现率与永续增速之差，得到第十年末终值，再折现十年。"),
      fmt(future)+" ÷ ("+pct(m.rate)+" − "+pct(m.terminal)+") = "+fmt(tv)+"  →  "+fmt(tv)+" ÷ (1 + "+pct(m.rate)+")¹⁰ = "+fmt(r.residual)],
    [t("Move from the firm to one share","从企业价值算到每股价值"),t("Add the two present values, subtract net debt and divide by diluted shares. Negative net debt adds cash.","两项现值相加得到企业价值，再扣除净债务、除以稀释股数。净债务为负时，净现金会增加股权价值。"),
      "("+fmt(r.pv)+" + "+fmt(r.residual)+" − ("+fmt(m.debt)+")) ÷ "+fmt(m.shares)+" = "+usd(r.value)]
  ];
  return <div className={panel+" space-y-4"}>
    <header className="space-y-2">
      <h3 className="font-semibold">{t("How the assumptions change today's value","假设变化如何影响今天的估值")}</h3>
      <p className="text-sm leading-6">{t("Bear combines slower sales, less cash per sale and a higher required return. Bull reverses these changes. These are stress cases, not probability bounds.","悲观情景假设销售增长较慢、每笔销售留下的现金更少、投资人要求的回报更高，乐观情景则相反。两端用于压力测试，不代表最可能的价格范围。")}</p>
    </header>
    <div className="overflow-x-auto"><table className="fs-data w-full min-w-[360px]">
      <thead><tr><th>{t("Assumption","假设与结果")}</th>{names.map((name,i)=><th key={i} className={active===i?"bg-good-soft":""}><button type="button" aria-pressed={i===active} className="font-semibold text-good" onClick={()=>choose(i)}>{name}</button></th>)}</tr></thead>
      <tbody>{rows.map(([id,label,values],j)=><tr key={id}><th><Term id={id} label={label}/></th>
        {values.map((v,i)=><td key={i} className={(active===i?"bg-good-soft ":"")+(j===4?"font-bold text-ink":"")}>{v}</td>)}</tr>)}</tbody>
    </table></div>
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">{t("Calculation steps","计算过程")}</h3>
      <div role="group" aria-label={t("Calculation scenario","切换计算情景")} className="inline-flex rounded-lg bg-neutral-soft p-1">
        {names.map((name,i)=><button type="button" key={name} onClick={()=>choose(i)} aria-pressed={active===i} className="rounded-md px-3 py-1 text-xs aria-pressed:bg-card aria-pressed:text-good">{name}</button>)}
      </div></div>
    <p className={hint}>{t("Amounts in USD millions, shares in millions. Calculations use unrounded inputs.","金额单位为百万美元，股数单位为百万股，每股估值单位为美元。计算使用未四舍五入的原值。")}</p>
    <ol className="space-y-4">{steps.map(([title,copy,math],i)=><li key={i} className="flex gap-3">
      <span className="num h-fit rounded-md bg-good-soft px-2 py-1 text-xs text-good">{i+1}</span>
      <div className="min-w-0 flex-1 space-y-1"><b className="text-sm">{title}</b><p className={hint}>{copy}</p><p className="num rounded-lg bg-page px-3 py-2 text-sm leading-6 [overflow-wrap:anywhere]">{math}</p></div>
    </li>)}</ol>
    <div className="space-y-2 border-t border-line pt-3 text-sm leading-6">
      <p className="text-[15px] font-semibold leading-7">{t("The assumption most worth checking is "+variable+". It moves the value more than any other.","最值得核实的假设是"+variable+"，它对估值的影响最大。")}</p>
      <p className={hint}>{names[active]} · {usd(r.value)} {t("per share","/ 股")}</p>
      {gap!=null&&<p className={hint}>{t("The value is "+pct(Math.abs(gap))+(gap>=0?" above":" below")+" the close of "+usd(price)+".","相对收盘价 "+usd(price)+"，该情景估值"+(gap>=0?"高出 ":"低于 ")+pct(Math.abs(gap))+"。")}</p>}
      <p className={hint}>{t("Cash after year ten accounts for "+pct(r.residual/r.enterprise)+" of enterprise value. Moving "+variable+" across its range changes the value by "+usd(strongest.spread)+" per share.",
        "企业价值中有 "+pct(r.residual/r.enterprise)+" 来自第十年之后。其他假设不变，把"+variable+"从区间一端调到另一端，每股估值相差 "+usd(strongest.spread)+"。")}</p>
    </div>
  </div>;
}
