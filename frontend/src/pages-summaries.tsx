import { addsDetail } from "./pages-mix";
import { useLanguage, useTranslation } from "./i18n/language";
import topics from "./i18n/risk-topics.json";
import { useState } from "react";
import { Expandable, ExpandScope } from "./components/research/Expand";
import { FinancialSummaryModule } from "./components/research/SummaryModules";
import { formatValue } from "./lib/format";
import { hint, pct, useLabels } from "./pages-common";
import type { Translations } from "./pages-review";
import type { Report } from "./pages-research";
import type { SummaryPoint } from "./lib/research";

export function FilingRisks({form="10-K",titles,headings,year,translations={},loading,excerpts={},url}:{form?:string;titles?:Map<string,string>;url:string;excerpts?:Record<string,string[]>;headings:string[];year:number|null;translations?:Translations;loading:boolean}){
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
    const detail=translated?translations[original]:original;
    const title=topic?String(topic[translated?2:1]):titles?.get(original)??t("Risk factor ","风险因素 ")+(i+1);
    const lines=(excerpts[original]??[]).map(line=>translated?translations[line]:line);
    const extra=lines.filter((s,i)=>s&&s!==detail&&addsDetail(title,s)&&lines.indexOf(s)===i);
    return {group,title,original,detail,lines:extra,showHeading:!extra.length&&addsDetail(title,detail)&&(!topic&&!titles?.get(original)||/\d|because|due to|such as|例如|由于|包括|依赖|其中/i.test(detail??""))};
  });
  return <ExpandScope>{(toggle,expanded)=><div className="space-y-3 rounded-lg border border-line bg-card p-4">
    <div className={"flex flex-wrap justify-between gap-2 "+hint}>
      <span>{form} {year?"FY"+year:""} · {t("Risk factors","风险因素")} · {headings.length}</span>{rows.some(r=>r.showHeading||r.lines.length>0)&&toggle}
    </div>
    {translated && rows.some(row=>!row.detail) && <p className={hint}>{loading?"正在翻译风险披露…":"部分译文暂不可用，请查阅风险披露原文。"}</p>}
    <div className="grid grid-cols-1 gap-x-6 gap-y-3 md:grid-cols-2">
      {groups.map((group,index)=>{
        const items=rows.filter(x=>x.group===index);
        if(!items.length)return null;
        return <div key={index} className={index===6?"md:col-span-2":""}>
          <h4 className="border-b border-line pb-1 text-xs font-bold">{group}</h4>
          <ul className={index===6?"grid gap-x-6 md:grid-cols-2":""}>
            {items.map(({original,title,detail,lines,showHeading},i)=><li key={original} hidden={!expanded && !all && i>=(index===6?8:3)} className="py-1 text-sm">
              <Expandable head={()=><span className="font-medium">{title}</span>}
                body={!lines.length&&!showHeading?null:<div className="mt-2 space-y-2 border-l-2 border-line pl-3">
                  {showHeading && detail && <p>{detail}</p>}
                  {lines.map((line,j)=>line?<p key={j}>{line}</p>:null)}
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

export function ReportSummary({report,text,loading,retry}:{report:Report;text?:string;loading:boolean;retry:()=>void}){
  const t=useLabels(),tr=useTranslation();
  const fy=report.latest_fiscal_year;
  if(fy==null) return <p className={hint}>{t("Annual figures unavailable.","暂无年度数据。")}</p>;
  const metric=(id:string)=>report.cards.find(c=>c.metric_id===id)?.current.value;
  const row=(id:string)=>report.financials?.rows.find(c=>c.metric_id===id);
  const amount=(id:string)=>row(id)?.cells.at(-1)?.value;
  const point=(metricId:string,title:string,text:string):SummaryPoint & {metricId:string}=>({metricId,title,text,refs:[]});
  const history=(id:string)=>{
    const r=row(id);
    return r?.cells.map(c=>"FY"+c.fiscal_year+" · "+tr(formatValue(c.value,r.unit))).join("  /  ")||"—";
  };
  const growth=metric("revenue_yoy");
  const meta={model:"SEC XBRL"};
  const stats={fiscal_year:fy,values:{},meta};
  const line=(id:string)=>tr(row(id)?.name_en??"")+" "+formatValue(amount(id)??null,"USD");
  const headline="FY"+fy+" · "+[line("revenue"),line("net_income"),line("free_cash_flow")].join(" · ");
  const status=!text && <p role="status" className={hint}>
    {loading?t("Preparing the summary…","正在生成小结…"):t("Summary unavailable. Showing reported figures.","小结暂不可用，以下为财报数据。")}
    {!loading && <button type="button" className="ml-2 text-good" onClick={retry}>{t("Retry","重试")}</button>}
  </p>;
  return <>{status}<FinancialSummaryModule summary={{...stats,headline:text??headline,points:[
    point("revenue_yoy",t("Revenue growth","营收增长")+" "+pct(growth),history("revenue")),
    point("operating_margin",t("Operating margin","营业利润率")+" "+pct(metric("operating_margin")),history("operating_income")),
    point("net_margin",t("Net margin","净利率")+" "+pct(metric("net_margin")),history("net_income")),
    point("operating_cash_flow",line("operating_cash_flow"),history("operating_cash_flow")),
    point("fcf_margin",t("FCF margin","自由现金流率")+" "+pct(metric("fcf_margin")),history("free_cash_flow")),
    point("roic",tr("ROIC")+" "+pct(metric("roic")),tr(report.cards.find(c=>c.metric_id==="roic")?.formula??"—"))
  ]}}/></>;
}
