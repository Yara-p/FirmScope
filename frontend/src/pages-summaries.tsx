import { useLanguage, useTranslation } from "./i18n/language";
import topics from "./i18n/risk-topics.json";
import { useEffect, useState } from "react";
import { Expandable, ExpandScope } from "./components/research/Expand";
import { FinancialSummaryModule, OverallSummaryModule } from "./components/research/SummaryModules";
import { formatValue } from "./lib/format";
import { hint, pct, useLabels } from "./pages-common";
import type { Report } from "./pages-research";
import type { SummaryPoint } from "./lib/research";

export function profileRisks(headings:string[],language:string){
  const seen=new Set<number>();
  const candidates=headings.map((line,index)=>{
    const topic=(topics as Record<string,(string|number)[]>)[line];
    const category=topic?Number(topic[0]):index;
    const first=!seen.has(category);
    seen.add(category);
    const words=line.split(" ");
    const lead=words.length>14?words.slice(0,13).join(" ")+"…":line;
    return {text:topic?String(topic[language==="en"?1:2]):lead,detail:"10-K · Item 1A · "+line,citations:[],first};
  });
  return candidates.sort((a,b)=>Number(b.first)-Number(a.first)).slice(0,5);
}

export function FilingRisks({headings,year}:{headings:string[];year:number|null}){
  const t=useLabels(), language=useLanguage(), translated=language!=="en";
  const [translations,setTranslations]=useState<Record<string,string>>();
  const [failed,setFailed]=useState(false);
  const [all,setAll]=useState(false);
  useEffect(()=>{
    if (!translated || translations) return;
    let active=true;
    import("./i18n/risks.zh.json")
      .then(m=>{if(active) setTranslations(m.default);})
      .catch(()=>{if(active) setFailed(true);});
    return ()=>{active=false;};
  },[translated,translations]);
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
    const zh=translated && translations?.[original];
    const title=topic?String(topic[translated?2:1]):t("Risk factor ","风险因素 ")+(i+1);
    return {group,title,original,zh};
  });
  return <ExpandScope>{(toggle,expanded)=><div className="space-y-3 rounded-lg border border-line bg-card p-4">
    <div className={"flex flex-wrap justify-between gap-2 "+hint}>
      <span>10-K {year?"FY"+year:""} · {t("Risk factors","风险因素")} · {headings.length}</span>{toggle}
    </div>
    {translated && <p className={hint}>{translations?"展开后显示机器译文，请以英文原文为准。":failed?"暂时无法载入译文，以下为英文原文。":"正在载入译文…"}</p>}
    <div className="grid grid-cols-1 gap-x-6 gap-y-3 md:grid-cols-2">
      {groups.map((group,index)=>{
        const items=rows.filter(x=>x.group===index);
        if(!items.length)return null;
        return <div key={index} className={index===6?"md:col-span-2":""}>
          <h4 className="border-b border-line pb-1 text-xs font-bold">{group}</h4>
          <ul className={index===6?"grid gap-x-6 md:grid-cols-2":""}>
            {items.map(({original,title,zh},i)=><li key={original} hidden={!expanded && !all && i>=(index===6?8:3)} className="py-1 text-sm">
              <Expandable head={()=><span className="font-medium">{index===6?(zh||original):title}</span>}
                body={index===6&&!zh?null:<>
                  {index!==6 && (zh||<span lang="en">{original}</span>)}
                  {zh && <details className="mt-1 text-xs"><summary className="cursor-pointer text-good">查看英文原文</summary><span lang="en">{original}</span></details>}
                </>}/>
            </li>)}
          </ul>
        </div>;
      })}
    </div>
    {!expanded && groups.some((_,i)=>rows.filter(row=>row.group===i).length>(i===6?8:3)) &&
      <button onClick={()=>setAll(!all)} className="text-xs text-good">{all?t("Show fewer","收起部分条目"):t("Show all risks","显示全部风险")}</button>}
  </div>}</ExpandScope>;
}

export function ReportSummary({report,overall=false}:{report:Report;overall?:boolean}){
  const t=useLabels(),tr=useTranslation();
  const fy=report.latest_fiscal_year;
  if(fy==null) return <p className={hint}>{t("Annual figures unavailable.","暂无年度数据。")}</p>;
  const metric=(id:string)=>report.cards.find(c=>c.metric_id===id)?.current.value;
  const row=(id:string)=>report.financials?.rows.find(c=>c.metric_id===id);
  const amount=(id:string)=>row(id)?.cells.at(-1)?.value;
  const point=(title:string,text:string):SummaryPoint=>({title,text,refs:[]});
  const history=(id:string)=>{
    const r=row(id);
    return r?.cells.map(c=>"FY"+c.fiscal_year+" · "+tr(formatValue(c.value,r.unit))).join("  /  ")||"—";
  };
  const cash=amount("free_cash_flow"),growth=metric("revenue_yoy"),profit=amount("net_income");
  const meta={model:"SEC XBRL"};
  const stats={fiscal_year:fy,values:{},meta};
  const line=(id:string)=>tr(row(id)?.name_en??"")+" "+formatValue(amount(id)??null,"USD");
  const headline="FY"+fy+" · "+[line("revenue"),line("net_income"),line("free_cash_flow")].join(" · ");
  if(!overall) return <FinancialSummaryModule summary={{...stats,headline,points:[
    point(t("Revenue growth","营收增长")+" "+pct(growth),history("revenue")),
    point(t("Operating margin","营业利润率")+" "+pct(metric("operating_margin")),history("operating_income")),
    point(t("Net margin","净利率")+" "+pct(metric("net_margin")),history("net_income")),
    point(line("operating_cash_flow"),history("operating_cash_flow")),
    point(t("FCF margin","自由现金流率")+" "+pct(metric("fcf_margin")),history("free_cash_flow")),
    point(tr("ROIC")+" "+pct(metric("roic")),tr(report.cards.find(c=>c.metric_id==="roic")?.formula??"—"))
  ]}}/>;
  const strengths:SummaryPoint[]=[],concerns:SummaryPoint[]=[],watch:SummaryPoint[]=[];
  for(const [v,title,id] of [
    [growth,t("Revenue growth","营收增长")+" "+pct(growth),"revenue"],
    [profit,line("net_income"),"net_income"],[cash,line("free_cash_flow"),"free_cash_flow"]
  ] as const){
    if(v!=null)(v>0?strengths:v<0?concerns:watch).push(point(title,history(id)));
  }
  const flagged=report.red_flags.filter(x=>x.status==="alert"||x.status==="watch");
  for(const f of flagged) concerns.push(point(tr(f.name),tr(f.summary)));
  watch.push(point(line("net_debt"),history("net_debt")),point(line("capex"),history("capex")));
  return <OverallSummaryModule summary={{...stats,headline,verdict:"neutral",verdict_label:t("FY review","年度回顾"),
    verdict_reason:flagged.length+" "+t("checks flagged for review","项需复核")+" · "+
      t("Positive and negative figures are grouped by sign. Expand each row for the annual figures.",
        "按数值正负归类，展开可查看各年数据。"),strengths,concerns,watch}}/>;
}
