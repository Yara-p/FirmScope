import {annualReading} from "./pages-annual-reading";
import type {RiskNotes} from "./pages-insights";
import type {Review} from "./pages-review";
import {Term} from "./components/MetricInfo";
import { useLanguage, useTranslation } from "./i18n/language";
import topics from "./i18n/risk-topics.json";
import { useState } from "react";
import { Expandable, ExpandScope } from "./components/research/Expand";
import { formatValue } from "./lib/format";
import { hint, panel, useLabels } from "./pages-common";
import type { Translations } from "./pages-review";
import type { Report } from "./pages-research";

export function FilingRisks({notes={},retry,form="10-K",titles,headings,year,loading,url}:{notes?:RiskNotes;retry:()=>void;form?:string;titles?:Map<string,string>;url:string;excerpts?:Record<string,string[]>;headings:string[];year:number|null;translations?:Translations;loading:boolean}){
  const t=useLabels(), language=useLanguage(), translated=language!=="en";
  const [all,setAll]=useState(false);
  // Both topics and translations are keyed by exact SEC text so a new
  // filing cannot pick up a different year's labels based on row order.
  const groups=[
    t("Business and competition","业务与竞争"),t("Security and privacy","安全与隐私"),
    t("Operations and supply","运营与供应"),t("Legal and regulatory","法律与监管"),
    t("Economic and external risks","经济与外部风险"),t("Financial risks","财务风险"),
    t("Annual report disclosures","年报风险披露")
  ];
  const rows=headings.map((original,i)=>{
    const topic=(topics as Record<string,(string|number)[]>)[original];
    const group=topic?Number(topic[0]):6;
    const note=notes[original];
    const title=note?.title??(topic?String(topic[translated?2:1]):titles?.get(original)??t("Risk factor ","风险因素 ")+(i+1));
    return {group,title,original,note};
  });
  return <ExpandScope>{(toggle,expanded)=><div className="space-y-3 rounded-lg border border-line bg-card p-4">
    <div className={"flex flex-wrap justify-between gap-2 "+hint}>
      <span>{form} {year?"FY"+year:""} · {t("Risk factors","风险因素")} · {headings.length}</span>{toggle}
    </div>
    {rows.some(row=>!row.note)&&<p className={hint} role="status">{loading?t("Reviewing the supporting paragraphs…","正在逐项核对风险披露正文…"):<>
      {t("Some items only have a filing link.","部分条目暂时仅提供申报依据。")} <button type="button" className="text-good" onClick={retry}>{t("Retry analysis","重试分析")}</button></>}</p>}
    <div className="grid grid-cols-1 gap-x-6 gap-y-3 md:grid-cols-2">
      {groups.map((group,index)=>{
        const items=rows.filter(x=>x.group===index);
        if(!items.length)return null;
        return <div key={index} className={index===6?"md:col-span-2":""}>
          <h4 className="border-b border-line pb-1 text-xs font-bold">{group}</h4>
          <ul className={index===6?"grid gap-x-6 md:grid-cols-2":""}>
            {items.map(({original,title,note},i)=><li key={original} hidden={!expanded && !all && i>=(index===6?8:3)} className="py-1 text-sm">
              <Expandable head={()=><span className="font-medium">{title}</span>}
                body={<div className="mt-2 space-y-2 border-l-2 border-line pl-3">
                  {note&&<dl className="space-y-2 leading-6">
                    {[[t("Exposure","具体敞口"),note.exposure],[t("Potential impact","影响路径"),note.impact],[t("What to track","下期观察"),note.monitor]].map(([key,line])=><div key={key}>
                      <dt className="text-xs font-semibold text-muted">{key}</dt><dd>{line}</dd></div>)}
                  </dl>}
                    <a className="text-xs text-good hover:underline" href={url+"#:~:text="+encodeURIComponent(original)} target="_blank" rel="noreferrer">
                    {t("Read the risk disclosure","查阅风险披露原文")} ↗
                  </a>
                </div>}/>
            </li>)}
          </ul>
        </div>;
      })}
    </div>
    {!expanded && groups.some((_,i)=>rows.filter(row=>row.group===i).length>(i===6?8:3)) &&
      <button onClick={()=>setAll(!all)} className="text-xs text-good">{all?t("Show fewer","收起部分条目"):t("Show all risks","显示全部风险")}</button>}
  </div>}</ExpandScope>;
}

export function ReportSummary({report,review,loading,retry}:{report:Report;review?:Review;loading:boolean;retry:()=>void}){
  const t=useLabels(),tr=useTranslation();
  const fy=report.latest_fiscal_year;
  if(fy==null) return <p className={hint}>{t("Annual figures unavailable.","暂无年度数据。")}</p>;
  const text=review?.financial;
  const facts=annualReading(report,t("en","zh")==="en");
  const sections=[
    [t("Growth and profit bridge","营收与利润变化"),review?.profit,facts.profit,["revenue","gross_profit","operating_income","net_income"]],
    [t("Cash conversion and reinvestment","回款与再投入"),review?.cash,facts.cash,["operating_cash_flow","capex","free_cash_flow"]],
    [t("Funding and debt service","融资与偿债能力"),review?.balance,facts.balance,["net_debt","total_debt","interest_expense"]]
  ] as const;
  const status=!text && <p role="status" className={hint}>
    {loading?t("Preparing the summary…","正在生成小结…"):t("Summary unavailable. Showing reported figures.","小结暂不可用，以下为财报数据。")}
    {!loading && <button type="button" className="ml-2 text-good" onClick={retry}>{t("Retry","重试")}</button>}
  </p>;
  return <div className={panel+" space-y-4"} data-testid="financial-review">
    {status}{text&&<p className="text-[15px] font-semibold leading-7">{text}</p>}
    {sections.map(([title,analysis,summary,ids])=>{
      const rows=ids.flatMap(id=>report.financials?.rows.filter(r=>r.metric_id===id&&r.cells.some(c=>c.value!=null))??[]);
      if(!rows.length&&!analysis)return null;
      return <section className="space-y-2 border-t border-line pt-3" key={title}>
        <h4 className="text-sm font-semibold">{title}</h4>
        {summary&&<p className="text-sm leading-6">{summary}</p>}
        {analysis&&<p className="text-sm leading-7">{analysis}</p>}
        {!!rows.length&&<div className="overflow-auto"><table className="w-full text-right text-xs leading-6">
          <thead className="text-muted"><tr><th className="text-left font-normal">USD</th>{report.financials!.years.map(y=><th key={y}>FY{y}</th>)}</tr></thead>
          <tbody>{rows.map(row=><tr key={row.metric_id} className="border-t border-line">
            <th className="min-w-32 pr-2 text-left font-normal"><Term id={row.metric_id} label={tr(row.name_en)}/></th>
            {row.cells.map(c=><td key={c.fiscal_year} className="num pl-2">{tr(formatValue(c.value,row.unit))}</td>)}</tr>)}</tbody></table></div>}
      </section>;
    })}
  </div>;
}
