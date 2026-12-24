import { useState } from "react";
import { useLanguage, useTranslation } from "./i18n/language";
import { businessProfile } from "./pages-business";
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

import { FilingRisks, ReportSummary } from "./pages-summaries";
import StrategyModule from "./components/research/StrategyModule";

type Props={entry:Entry;report?:Report;data?:Filings;profile?:NonNullable<Directory["profiles"]>[string]};
export function Research({entry,report:r,data,profile}:Props){
  const tr=useTranslation(),t=useLabels(),language=useLanguage();
  const [symbol,,cik]=entry;
  const detail=data?.detail;
  const business=businessProfile(data,language);
  const annual=data?.filings.filter(f=>f.form==="10-K")??[];
  const filing=annual[0];
  const url=filing?.document||filing?.url||edgar(cik);
  const source=<a className="text-xs text-good hover:underline" href={url} target="_blank" rel="noreferrer">
    {filing?"SEC 10-K · "+filing.filing_date:"SEC EDGAR"} ↗</a>;
  const quarter=data?.filings.find(f=>f.form==="10-Q");
  const base=filing??quarter;
  const ref=base?{accession:base.accession_number,form:base.form!,filing_date:base.filing_date!,url:base.document||base.url,
    report_date:detail?.end??null,fiscal_year:r?.latest_fiscal_year??null,fiscal_period:filing?"FY":null}:undefined;
  const table=r?.financials;
  const groups=Array.from(new Set(r?.cards.map(c=>c.group)));
  const number=(key:string)=>{const v=amount(r,key);return Number.isFinite(v)?formatValue(v,"USD"):"—";};
  const metric=(key:string)=>pct(r?.cards.find(c=>c.metric_id===key)?.current.value);
  const assets=amount(r,"total_assets"),liabilities=amount(r,"total_liabilities"),equity=amount(r,"equity");
  const gap=assets-liabilities-equity;
  return <div className="space-y-8">
    <Module index={1} title={tr("公司画像")} source={["SEC",filing&&"10-K · Item 1",quarter&&"10-Q · Part I Item 2",tr(profile?.location),"CIK "+cik].filter(Boolean).join(" · ")}>
      {business && ref?<ProfileModule profile={{...business.profile,filing:ref}} extra={business.extra}/>:<Overview profile={profile} report={r}/>}
      <div className="mt-2 flex flex-wrap gap-x-4 text-xs text-good">
        {filing && source}
        {quarter && <a className="hover:underline" href={quarter.document||quarter.url} target="_blank" rel="noreferrer">SEC 10-Q · {quarter.filing_date} ↗</a>}
      </div>
    </Module>
    {r && <Module index={2} title={tr("业务板块")} source={tr("XBRL 维度数据")}>
      {detail?.segments?.primary?<SegmentsModule segments={detail.segments}/>:
        <p className={hint}>{t("No standardized segment breakdown is available here. See the segment note in the annual filing.",
          "当前数据未提供标准化的分部明细，请查阅年报中的分部附注。")} {source}</p>}
    </Module>}
    {!r?<><p className={hint}>{tr("此公司缺少可用的标准年度财务数据，请查看 SEC 原始申报。")}</p><FilingList data={data} cik={cik}/></>:<>
    <Module index={3} title={tr("关键财务")} source={"SEC XBRL · FY"+r.latest_fiscal_year}>
      {groups.map(group=><div key={group}>
        <h3 className="mb-1.5 text-[11px] font-medium tracking-wide text-muted">{tr(group)}</h3>
        <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {r.cards.filter(c=>c.group===group).map(c=><MetricCard key={c.metric_id} card={c} showBenchmark={false}/>)}
        </div></div>)}
    {table && <section className="space-y-3 pt-2">
      <div className="flex justify-between"><h3 className="text-sm font-bold">{tr("三年核心财务")}</h3>
        <button className="text-xs text-good" onClick={()=>csv(symbol+"-statements",[
          [t("Item","科目"),t("Unit","单位"),...table.years],...table.rows.map(row=>[tr(row.name_en),tr(row.unit),...row.cells.map(c=>c.value)])])}>{t("Export CSV","导出 CSV")} ↓</button></div>
      <FinancialTable data={table} sources={r.sources}/>
      <details className="text-sm"><summary className="cursor-pointer font-medium">{tr("数据复核")}</summary>
        <p className={hint+" mt-2"}>{t("Assets less liabilities and equity","资产减负债及权益")} · {Number.isFinite(gap)?formatValue(gap,"USD"):"—"}</p>
        <p className={hint}>{t("Check for minority interests, temporary equity and rounding differences in the filing.","请在财报中核对少数股东权益、临时权益和舍入差异。")}</p>
      </details>
    </section>}
    </Module>
    <Module index={4} title={tr("财务小结")} source={"SEC · FY"+r.latest_fiscal_year}>
      <ReportSummary report={r}/>
    </Module>
    <Module index={5} title={tr("风险因素")} source="10-K · Item 1A">
      {detail?.risks?.length?<FilingRisks headings={detail.risks} year={r.latest_fiscal_year}/>:
        <p className={hint}>{t("See Item 1A in the annual report for management’s risk disclosures.","请查阅年报第 1A 项披露的风险。")}</p>}
      {source}
    </Module>
    <Module index={6} title={tr("红旗检测")} source="SEC XBRL"><RedFlags flags={r.red_flags} sources={r.sources}/></Module>
    <Module index={7} title={tr("未来战略")} source="10-K · Item 1 / Item 7">
      {business && ref && (business.profile.growth_focus.length+business.profile.key_dependencies.length)>0 && <StrategyModule strategy={{filing:ref,
        priorities:business.profile.growth_focus.map((x,seq)=>({...x,seq,title:x.text})),
        outlook:business.profile.key_dependencies.map((x,seq)=>({...x,seq,statement:x.text}))}}
        outlookTitle={t("Dependencies to monitor","需跟踪的关键依赖")}/>}
      <div className={panel+" space-y-3"}>
        <Stats items={[[t("Capital spending","资本开支"),number("capex")],[tr("Capex / Revenue"),metric("capex_to_revenue")],
          [t("R&D","研发支出"),number("research_and_development")],[tr("R&D / Revenue"),metric("rd_to_revenue")]]}/>
        <p className={hint}>{t("Review investment priorities in management’s discussion, Item 7.","请查阅年报第 7 项管理层讨论中的投资计划。")} {source}</p>
      </div>
    </Module>
    <Module index={8} title={tr("综合总结")} source="SEC XBRL">
      <ReportSummary report={r} overall/>
      <div className="flex flex-wrap gap-4 text-sm text-good"><ClaudeExport entry={entry} report={r}/><a href={"#"+symbol+"/filings"}>{tr("申报文件")} →</a></div>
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
