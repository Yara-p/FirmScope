import { useProfileSummary } from "./pages-ai";
import { useState } from "react";
import { useLanguage, useTranslation } from "./i18n/language";
import Contributions from "./pages-contributions";
import { synopsis } from "./pages-synopses";
import { businessProfile } from "./pages-business";
import { amount, csv, field, hint, panel, pct, Stats, useLabels } from "./pages-common";
import { ClaudeExport, edgar, type Directory, type Entry, type Filings, type Report } from "./pages-research";
import { Overview } from "./pages-profile";
import { formatValue } from "./lib/format";
import Module from "./components/Module";
import MetricCard from "./components/MetricCard";
import FinancialTable from "./components/FinancialTable";
import RedFlags from "./components/RedFlags";
import ProfileModule from "./components/research/ProfileModule";
import SegmentsModule from "./components/research/SegmentsModule";

import { FilingRisks, ReportSummary, profileRisks } from "./pages-summaries";
import StrategyModule from "./components/research/StrategyModule";

type Props={entry:Entry;report?:Report;data?:Filings;profile?:NonNullable<Directory["profiles"]>[string]};
export function Research({entry,report:r,data,profile}:Props){
  const tr=useTranslation(),t=useLabels(),language=useLanguage();
  const [symbol,,cik]=entry;
  const detail=data?.detail;
  const annual=data?.filings.filter(f=>f.form==="10-K")??[];
  const filing=annual[0];
  const summary=filing?synopsis(filing.accession_number,language):undefined;
  const ai=useProfileSummary(cik,summary?undefined:data,language);
  const business=businessProfile(data,language,summary,ai.summary);
  const excerpts=business?.evidence??[];
  const risks=detail?.risks?.length?detail.risks:business?.risks;
  const cards=business?.cards.map((card,i)=>i===0&&!ai.summary?.rows.some(row=>row.topic==="risks")&&detail?.risks?.length
    ?{...card,items:profileRisks(detail.risks,language)}:card);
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
    <Module index={1} title={tr("公司画像")} source={["SEC",filing&&"10-K",business?.hasQuarterText&&"10-Q",tr(profile?.location),"CIK "+cik].filter(Boolean).join(" · ")}>
      {business && ref?<div className="space-y-3" data-testid="business-profile">
        {!business.hasDescription&&<Overview profile={profile} report={r}/>}
        <ProfileModule profile={{...business.profile,filing:ref}} extra={cards} offerings={business.offeringCard}/>
        <Contributions groups={business.groups}/>
        {!business.groups.length&&r&&<div className={panel+" space-y-2"}>
          <h3 className="text-sm font-semibold">{t("Company totals","公司合计")} · FY{r.latest_fiscal_year}</h3>
          <Stats items={[[t("Revenue","营收"),number("revenue")],[t("Gross profit","毛利润"),number("gross_profit")],
            [t("Operating income","营业利润"),number("operating_income")],[t("Operating margin","营业利润率"),metric("operating_margin")]]}/>
          <p className={hint}>{t("No verified product or segment breakdown is available in this profile.","此画像暂无可核实的产品或业务分部明细。")}</p>
        </div>}
        {!!excerpts.length&&<details className="rounded-lg border border-line bg-card p-4">
          <summary className="cursor-pointer text-sm font-medium text-good">{t("Business details and quarterly developments","业务详情及季度动态")}</summary>
          <div className="mt-3 grid gap-4 text-sm leading-6 md:grid-cols-2">
            {excerpts.map(section=><section key={section.label}>
              <h4 className="mb-2 font-semibold">{section.label}</h4>
              <ul className="list-disc space-y-2 pl-4">{section.items.map((x,i)=><li key={i}>{x.detail}</li>)}</ul>
            </section>)}
          </div>
        </details>}
        <div className={"flex flex-wrap items-center gap-x-3 "+hint}>
          {ai.status==="loading"?<span>{t("Summarizing filing excerpts…","正在生成报告摘要…")}</span>:ai.status==="ready"?<span>{t("AI summaries may contain errors. Expand rows to check the filing text.","AI 摘要可能有误，请展开条目核对原文。")}</span>:ai.status==="fallback"?<span>{t("AI unavailable · Showing saved research","AI 暂不可用 · 显示已有资料")}</span>:business.editorial&&<span>{t("FirmScope summary","FirmScope 摘要")}</span>}
          <span>{t("Source text in English","披露原文为英文")}</span>
          {filing&&<a className="text-good hover:underline" href={url} target="_blank" rel="noreferrer">10-K · {filing.filing_date?.slice(0,4)} ↗</a>}
          {business.hasQuarterText&&quarter&&<a className="text-good hover:underline" href={quarter.document||quarter.url} target="_blank" rel="noreferrer">10-Q · {quarter.filing_date?.slice(0,4)} ↗</a>}
        </div>
      </div>:<><Overview profile={profile} report={r}/>
        <p className={hint}>{data?t("A business description could not be extracted from the indexed report.","暂时无法从收录的报告中提取业务介绍。"):t("No 10-K or 10-Q is indexed for this company. Its business profile is unavailable.","此公司暂无收录的 10-K 或 10-Q，无法提供业务画像。")} <a href={edgar(cik)} className="text-good" target="_blank" rel="noreferrer">SEC EDGAR ↗</a></p></>}

    </Module>
    {r && <Module index={2} title={tr("业务板块")} source={tr("XBRL 维度数据")}>
      {detail?.segments?.primary?<SegmentsModule segments={detail.segments}/>:business?.groups.length?<button type="button" onClick={()=>document.getElementById("profile-contributions")?.scrollIntoView({block:"center"})} className="text-sm text-good">{t("View the breakdown in Company profile","查看公司画像中的业务明细")} ↑</button>:
        <p className={hint}>{t("No standardized segment breakdown is available here. See the segment note in the annual filing.",
          "当前数据未提供标准化的分部明细，请查阅年报中的分部附注。")} {source}</p>}
    </Module>}
    {r&&<>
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
      {risks?.length?<FilingRisks headings={risks} year={r.latest_fiscal_year}/>:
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
      <div className="flex flex-wrap gap-4 text-sm text-good"><ClaudeExport entry={entry} report={r}/></div>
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
  </section>;
}
