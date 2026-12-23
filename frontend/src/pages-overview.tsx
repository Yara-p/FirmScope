import { useEffect, useState } from "react";
import { useLanguage, useTranslation } from "./i18n/language";
import { businesses } from "./pages-business";
import { amount, csv, field, hint, panel, pct, Stats, useLabels } from "./pages-common";
import { ClaudeExport, edgar, FilingList, type Directory, type Entry, type Filings, type Report } from "./pages-research";
import { Overview } from "./pages-profile";
import { formatValue } from "./lib/format";
import Module from "./components/Module";
import MetricCard from "./components/MetricCard";
import FinancialTable from "./components/FinancialTable";
import RedFlags from "./components/RedFlags";
import ProfileModule from "./components/research/ProfileModule";
import SegmentsModule from "./components/research/SegmentsModule";

// Match by verbatim heading, never by position. A new filing falls back to
// the SEC text until its translation has been added to the snapshot.
function RiskHeadings({headings}:{headings:string[]}) {
  const language=useLanguage();
  const [translations,setTranslations]=useState<Record<string,string>>();
  const [failed,setFailed]=useState(false);
  const translated=language!=="en";
  useEffect(()=>{
    if (!translated || translations) return;
    let active=true;
    import("./i18n/risks.zh.json")
      .then(m=>{if(active) setTranslations(m.default);})
      .catch(()=>{if(active) setFailed(true);});
    return ()=>{active=false;};
  },[translated,translations]);
  return <>
    {translated && <p className={hint+" mt-2"}>{translations
      ?"中文为机器翻译，仅供参考。请以英文原文为准。"
      :failed?"暂时无法载入译文，以下为英文原文。":"正在载入译文…"}</p>}
    <ol className="list-decimal space-y-2 pt-3 pl-5 text-sm">{headings.map((text,i)=>{
      const zh=translated && translations?.[text];
      return <li key={i}>{zh ? <>{zh}
        <details className="mt-1 text-xs text-muted"><summary className="cursor-pointer text-good">查看英文原文</summary>
          <p lang="en" className="mt-1 leading-5">{text}</p></details></> : <span lang="en">{text}</span>}</li>;
    })}</ol>
  </>;
}

type Props={entry:Entry;report?:Report;data?:Filings;profile?:NonNullable<Directory["profiles"]>[string]};
export function Research({entry,report:r,data,profile}:Props){
  const tr=useTranslation(),t=useLabels(),language=useLanguage();
  const [symbol,,cik]=entry;
  const detail=data?.detail;
  const business=businesses[symbol]?.[language==="en"?0:1];
  const annual=data?.filings.filter(f=>f.form==="10-K")??[];
  const filing=annual[0];
  const url=filing?.document||filing?.url||edgar(cik);
  const source=<a className="text-xs text-good hover:underline" href={url} target="_blank" rel="noreferrer">
    {filing?"SEC 10-K · "+filing.filing_date:"SEC EDGAR"} ↗</a>;
  const list=(s:string)=>s.split("|").map(text=>({text,citations:[]}));
  const table=r?.financials;
  const groups=Array.from(new Set(r?.cards.map(c=>c.group)));
  const number=(key:string)=>{const v=amount(r,key);return Number.isFinite(v)?formatValue(v,"USD"):"—";};
  const riskCount=r?.red_flags.filter(x=>x.status==="alert"||x.status==="watch").length;
  const metric=(key:string)=>pct(r?.cards.find(c=>c.metric_id===key)?.current.value);
  const assets=amount(r,"total_assets"),liabilities=amount(r,"total_liabilities"),equity=amount(r,"equity");
  const gap=assets-liabilities-equity;
  return <div className="space-y-8">
    <Module index={1} title={tr("公司画像")} source="SEC · Form 10-K · Item 1">
      {business && filing?<ProfileModule profile={{
        filing:{accession:filing.accession_number,form:"10-K",filing_date:filing.filing_date!,url,report_date:detail?.end??null,fiscal_year:r?.latest_fiscal_year??null,fiscal_period:"FY"},
        tagline:list(business[0])[0],products:list(business[1]),services:list(business[2]),revenue_model:list(business[3]),
        customers:list(business[4]),channels:list(business[5]),moat:list(business[6]),growth_focus:list(business[7]),key_dependencies:list(business[8]),
        competitors:[],meta:{model:"Editorial",citations_total:0,citations_verified:0}
      }}/>:<Overview profile={profile} report={r}/>}
      <div className={hint}>{source} · {tr(profile?.location)} · CIK {cik} {business && t(" · Editorial overview"," · 业务概述")}</div>
    </Module>
    {detail?.segments?.primary && <Module index={2} title={tr("业务板块")} source={tr("XBRL 维度数据")}>
      <SegmentsModule segments={detail.segments}/>
    </Module>}
    {!r?<><p className={hint}>{tr("此公司缺少可用的标准年度财务数据，请查看 SEC 原始申报。")}</p><FilingList data={data} cik={cik}/></>:<>
    <Module index={3} title={tr("关键财务")} source={"SEC XBRL · FY"+r.latest_fiscal_year}>
      {groups.map(group=><div key={group}>
        <h3 className="mb-1.5 text-[11px] font-medium tracking-wide text-muted">{tr(group)}</h3>
        <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {r.cards.filter(c=>c.group===group).map(c=><MetricCard key={c.metric_id} card={c} showBenchmark={false}/>)}
        </div></div>)}
    </Module>
    {table && <section className="space-y-3">
      <div className="flex justify-between"><h2 className="text-sm font-bold">{tr("三年核心财务")}</h2>
        <button className="text-xs text-good" onClick={()=>csv(symbol+"-statements",[
          [t("Item","科目"),t("Unit","单位"),...table.years],...table.rows.map(row=>[tr(row.name_en),tr(row.unit),...row.cells.map(c=>c.value)])])}>{t("Export CSV","导出 CSV")} ↓</button></div>
      <FinancialTable data={table} sources={r.sources}/>
      <details className="text-sm"><summary className="cursor-pointer font-medium">{tr("数据复核")}</summary>
        <p className={hint+" mt-2"}>{t("Assets less liabilities and equity","资产减负债及权益")} · {Number.isFinite(gap)?formatValue(gap,"USD"):"—"}</p>
        <p className={hint}>{t("Check for minority interests, temporary equity and rounding differences in the filing.","请在财报中核对少数股东权益、临时权益和舍入差异。")}</p>
      </details>
    </section>}
    <Module index={4} title={tr("财务小结")} source={"SEC · FY"+r.latest_fiscal_year}>
      <div className={panel}><Stats items={[[t("Revenue","营收"),number("revenue")],[t("Net income","净利润"),number("net_income")],
        [t("Operating cash flow","经营现金流"),number("operating_cash_flow")],[t("Free cash flow","自由现金流"),number("free_cash_flow")],
        [t("Revenue growth","营收增长"),metric("revenue_yoy")],[t("Operating margin","营业利润率"),metric("operating_margin")],
        [tr("ROIC"),metric("roic")],[t("FCF margin","自由现金流率"),metric("fcf_margin")]]}/></div>
    </Module>
    <Module index={5} title={tr("风险因素")} source="10-K · Item 1A">
      <div className={panel+" space-y-3"}>{detail?.risks?.length?<details>
        <summary className="cursor-pointer text-sm font-medium">{t("Risk headings from the annual report","年报风险标题")} · {detail.risks.length}</summary>
        <RiskHeadings headings={detail.risks}/>
      </details>:<p className={hint}>{t("See Item 1A in the annual report for management’s risk disclosures.","请查阅年报第 1A 项披露的风险。")}</p>}
        {source}
      </div>
    </Module>
    <Module index={6} title={tr("红旗检测")} source="SEC XBRL"><RedFlags flags={r.red_flags} sources={r.sources}/></Module>
    <Module index={7} title={tr("未来战略")} source="10-K · Item 7">
      <div className={panel+" space-y-3"}>
        {business && <p className="text-sm">{business[7].split("|").join(" · ")}</p>}
        <Stats items={[[t("Capital spending","资本开支"),number("capex")],[tr("Capex / Revenue"),metric("capex_to_revenue")],
          [t("R&D","研发支出"),number("research_and_development")],[tr("R&D / Revenue"),metric("rd_to_revenue")]]}/>
        <p className={hint}>{t("Review investment priorities in management’s discussion, Item 7.","请查阅年报第 7 项管理层讨论中的投资计划。")} {source}</p>
      </div>
    </Module>
    <Module index={8} title={tr("综合总结")} source="SEC XBRL">
      <div className={panel+" space-y-3 text-sm"}>
        <p>{symbol} · FY{r.latest_fiscal_year} · {t("Net margin","净利率")} {metric("net_margin")} · {t("Net debt","净债务")} {number("net_debt")} · {riskCount} {t("checks flagged for review","项需复核")}</p>
        <div className="flex flex-wrap gap-4 text-good"><ClaudeExport entry={entry} report={r}/><a href={"#"+symbol+"/filings"}>{tr("申报文件")} →</a></div>
      </div>
    </Module>
    </>}
  </div>;
}

export function Questions({entry,report}:Props){
  const t=useLabels(),tr=useTranslation();
  const [query,ask]=useState("");
  const q=query.trim().toLowerCase();
  const rows=[...report?.cards.map(c=>({label:c.name_en,zh:c.name,value:c.current.value,unit:c.unit,formula:c.formula}))??[],
    ...report?.financials?.rows.map(c=>({label:c.name_en,zh:c.name,value:c.cells.at(-1)?.value??null,unit:c.unit,formula:c.formula}))??[]];
  return <section className={panel+" space-y-4"}>
    <h2 className="font-bold">{entry[0]} · {t("Research assistant","研究助手")}</h2>
    {report && <>
      <p className={hint}>{t("Look up financial metrics on this device or copy the report into your own Claude chat. This site does not run Claude or send your data automatically.",
        "可在本机查找财务指标，或复制报告到自己的 Claude 对话。本站不运行 Claude，也不会自动发送数据。")}</p>
      <input type="search" className={field} value={query} onChange={e=>ask(e.target.value)} placeholder={t("Find a metric or formula","搜索指标或公式")}/>
      <div className="flex flex-wrap gap-3 text-sm text-good">{["Revenue","FCF","Debt","ROIC","EPS"].map(x=><button key={x} onClick={()=>ask(x)}>{tr(x)}</button>)}</div>
      {q && rows.filter(r=>(r.label+" "+r.zh+" "+r.formula+" "+tr(r.label)+" "+tr(r.formula)).toLowerCase().includes(q)).slice(0,10).map(r=>
        <div className="border-t border-line pt-2 text-sm" key={r.label}>{tr(r.label)} · FY{report.latest_fiscal_year} · <b>{tr(formatValue(r.value,r.unit))}</b><p className={hint}>{tr(r.formula)}</p></div>)}
      <ClaudeExport entry={entry} report={report}/>
    </>}
    <a href={"#"+entry[0]+"/filings"} className="block text-sm text-good">{tr("申报文件")} →</a>
  </section>;
}
