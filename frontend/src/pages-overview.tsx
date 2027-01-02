import {FinancialBridge} from "./pages-financial-bridge";
import MetricInfo from "./components/MetricInfo";
import { useReportAnalysis, useLatestFilings } from "./pages-ai";
import { useState } from "react";
import { useLanguage, useTranslation } from "./i18n/language";
import SegmentCharts,{ProductMix} from "./pages-contributions";
import { BusinessBrief,Assessment } from "./pages-brief";
import { businessProfile } from "./pages-business";
import { amount, csv, field, hint, panel, pct, Stats, useLabels } from "./pages-common";
import { ClaudeExport, edgar, type Directory, type Entry, type Filings, type Report } from "./pages-research";
import { Overview } from "./pages-profile";
import { formatValue } from "./lib/format";
import Module from "./components/Module";
import MetricCard, { commonPeriods, PeriodLine } from "./components/MetricCard";
import FinancialTable from "./components/FinancialTable";
import RedFlags from "./components/RedFlags";


import { FilingRisks, ReportSummary } from "./pages-summaries";


type Props={entry:Entry;report?:Report;data?:Filings;profile?:NonNullable<Directory["profiles"]>[string]};
export function Research({entry,report:original,data:indexed,profile}:Props){
  const tr=useTranslation(),t=useLabels(),language=useLanguage();
  const [symbol,,cik]=entry;
  const {data,checking,retry:checkAgain}=useLatestFilings(cik,indexed);
  const r=data&&"cards" in data?data as Report:original;
  const detail=data?.detail;
  const annual=data?.filings.filter(f=>f.form==="10-K")??[];
  const filing=annual[0];
  const form=filing?.reportedForm??filing?.form??"10-Q";
  const ai=useReportAnalysis(cik,data,language);
  const business=businessProfile(data,language,ai.summary,ai.translations,ai.translating);
  const assessment=language==="en"?ai.review?.overall:data?.narratives?.["10-K"]?.groups?.flatMap(group=>group.rows)
    .reduce((copy,row)=>copy.replaceAll(row.name,ai.translations?.[row.name]??row.name),ai.review?.overall?.replace("游戏机供应商","游戏供应商")??"")??ai.review?.overall;
  const risks=(detail?.risks?.length?detail.risks:business?.risks)?.filter(line=>!/^Any of (?:the|these) risk factors (?:could|may) /i.test(line));
  const url=filing?.document||filing?.url||data?.filings[0]?.document||edgar(cik);
  const source=<a className="text-xs text-good hover:underline" href={url} target="_blank" rel="noreferrer">
    {filing?"SEC "+form+" · "+filing.filing_date:"SEC EDGAR"} ↗</a>;
  const quarter=data?.filings.find(f=>f.form==="10-Q");
  const base=filing??quarter;
  const table=r?.financials;
  const periods = commonPeriods(r?.cards??[]);
  const groups=Array.from(new Set(r?.cards.map(c=>c.group)));
  const number=(key:string)=>{const v=amount(r,key);return Number.isFinite(v)?formatValue(v,"USD"):"—";};
  const metric=(key:string)=>pct(r?.cards.find(c=>c.metric_id===key)?.current.value);
  const assets=amount(r,"total_assets"),liabilities=amount(r,"total_liabilities"),equity=amount(r,"equity");
  const gap=assets-liabilities-equity;
  return <div className="space-y-8">
    <Module index={1} title={tr("公司画像")} source={["SEC",filing&&form,business?.hasQuarterText&&"10-Q",tr(profile?.location),"CIK "+cik].filter(Boolean).join(" · ")}>
      {checking?<p role="status" className={hint}>{t("Checking the latest SEC filings…","正在核对 SEC 最新财报…")}</p>:business && base?<div className="space-y-3" data-testid="business-profile">
        <BusinessBrief brief={business} loading={ai.profiling} retry={ai.retry}/>
        <div className={"flex flex-wrap items-center gap-x-3 "+hint}>
          {(!data?.checked||data.incomplete) && <button className="text-good" onClick={checkAgain}>{t("Using available filing excerpts · Retry live check","使用可用财报资料 · 重新核对最新申报")}</button>}
          {ai.detailing&&<span role="status">{t("Checking additional details against the filing…","正在核对可展开的年报细节…")}</span>}
          {ai.translating && <span role="status">正在翻译申报内容</span>}
          {ai.incomplete && <button type="button" className="text-good" onClick={ai.retry}>部分译文暂不可用，点击重试</button>}
          {filing&&<a className="text-good hover:underline" href={url} target="_blank" rel="noreferrer">{form} · {filing.filing_date} ↗</a>}
          {business.hasQuarterText&&quarter&&<a className="text-good hover:underline" href={quarter.document||quarter.url} target="_blank" rel="noreferrer">10-Q · {quarter.filing_date} ↗</a>}
        </div>
      </div>:<><Overview profile={profile} report={r}/>
        <p className={hint}>{t("No readable annual or quarterly report available.","暂未取得可供分析的年报或季报正文。")} <button className="text-good" onClick={checkAgain}>{t("Retry","重试")}</button> <a href={edgar(cik)} className="text-good" target="_blank" rel="noreferrer">SEC EDGAR ↗</a></p></>}

    </Module>
    {(r || business) ? <Module index={2} title={tr("业务板块")} source={checking?"SEC":form+" · "+t("Financial statements and disclosures","财务报表及业务披露")}>
      {detail?.segments?.primary || business?.groups.length
        ? <SegmentCharts segments={detail?.segments} groups={business?.groups??[]} form={form}/>
        : business?.mix.length?null:ai.profiling||checking?<p className={hint}>{t("Reading business disclosures…","正在提取业务披露…")}</p>:<p className={hint}>{t("No standardized segment breakdown is available here. See the segment note in the annual filing.",
          "当前数据未提供标准化的分部明细，请查阅年报中的分部附注。")} {source}</p>}
      {!!business?.mix.length&&<ProductMix rows={business.mix} form={form} url={url+"#:~:text="+encodeURIComponent(business.mixSource??"")}/>}
    </Module> : null}
    {r&&<>
    <Module index={3} title={tr("关键财务")} source="SEC XBRL">
      <PeriodLine periods={periods}/>
      {groups.map(group=><div key={group}>
        <h3 className="mb-1.5 text-[11px] font-medium tracking-wide text-muted">{tr(group)}</h3>
        <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {r.cards.filter(c=>c.group===group).map(c=><MetricCard periods={periods} key={c.metric_id} card={c} showBenchmark={false}/>)}
        </div></div>)}
    {table && <section className="space-y-3 pt-2">
      <div className="flex justify-between"><h3 className="text-sm font-bold">{tr("三年核心财务")}</h3>
        <button className="text-xs text-good" onClick={()=>csv(symbol+"-statements",[
          [t("Item","科目"),t("Unit","单位"),...table.years],...table.rows.map(row=>[tr(row.name_en),tr(row.unit),...row.cells.map(c=>c.value)])])}>{t("Export CSV","导出 CSV")} ↓</button></div>
      <FinancialBridge report={r} url={url}/>
      <FinancialTable data={table} sources={r.sources}/>
      <details className="text-sm"><summary className="cursor-pointer font-medium">{tr("数据复核")}</summary>
        <p className={hint+" mt-2"}>{t("Assets less liabilities and equity","资产减负债及权益")}<MetricInfo id="reconciliation" label={tr("数据复核")}/> · {Number.isFinite(gap)?formatValue(gap,"USD"):"—"}</p>
        <p className={hint}>{t("Check for minority interests, temporary equity and rounding differences in the filing.","请在财报中核对少数股东权益、临时权益和舍入差异。")}</p>
      </details>
    </section>}
    </Module>
    <Module index={4} title={tr("财务小结")} source={"SEC · FY"+r.latest_fiscal_year}>
      <ReportSummary report={r} review={ai.review} loading={checking||ai.reviewing} retry={ai.retry}/>
    </Module>
    </>}
    {(r||business)&&<>
    <Module index={r?5:3} title={tr("风险因素")} source={filing?form:"10-Q"}>
      {risks?.length?<FilingRisks titles={business?.riskTitles} url={url} notes={ai.riskNotes} retry={ai.retry} loading={!!ai.readingRisks||checking} headings={risks} year={data?.annualChanged?null:r?.latest_fiscal_year??null} form={filing?form:"10-Q"}/>:
        <p className={hint}>{t("See the risk disclosures in the filing.","请查阅申报文件中的风险披露。")}</p>}
      {source}
    </Module>
    {r&&<Module index={6} title={tr("红旗检测")} source="SEC XBRL"><RedFlags flags={r.red_flags} sources={r.sources}/></Module>}
    <Module index={r?7:4} title={tr("未来战略")} source={filing?form:"10-Q"}>
      {business && <BusinessBrief brief={business} strategy loading={ai.profiling} retry={ai.retry}/>}
      {r&&<div className={panel+" space-y-3"}>
        <h3 className="text-sm font-semibold">{t("Investment in the business","经营投入")} · FY{r.latest_fiscal_year}</h3>
        <Stats ids={["capex","capex_to_revenue","research_and_development","rd_to_revenue"]} items={[[t("Capital spending","资本开支"),number("capex")],[tr("Capex / Revenue"),metric("capex_to_revenue")],
          [t("R&D","研发支出"),number("research_and_development")],[tr("R&D / Revenue"),metric("rd_to_revenue")]]}/>
        <p className={hint}>{t("Company-wide spending. Allocation to individual initiatives is not inferred.","以上为全公司投入，无法据此分配到各项战略。")} {source}</p>
      </div>}
    </Module>
    {!r&&business&&<Module index={5} title={tr("综合总结")} source={"SEC · "+form}>
      <div className={panel+" space-y-3 text-sm leading-7"}>
        <p className={hint}>{t("Business sensitivity based on annual disclosures. Comparable financial statements are unavailable.","依据年报分析收入结构与经营敏感性。暂缺可比财务报表。")}</p>
        {business.sensitivity&&<p>{t("Holding other sales constant, a 10% decline in ","保持其他业务收入不变，若「")}{business.sensitivity[0].name}
          {t(" revenue would reduce total revenue by ","」收入下降 10%，总营收将下降 ")}<b>{pct(business.sensitivity[0].impact)}</b>
          {t(". The same decline in ","。如果换成「")}{business.sensitivity[1].name}{t(" would reduce it by ","」收入单独下降 10%，总营收将下降 ")}<b>{pct(business.sensitivity[1].impact)}</b>{t(". This is a sensitivity test.","。以上为假设情景。")}</p>}
        {ai.review?<><p className="font-semibold">{assessment}</p>
          {[[t("Revenue model","商业模式"),ai.review.business],[t("Execution","战略落地"),ai.review.strategy],[t("Downside","下行情景"),ai.review.exposure],[t("Next report","下期验证"),ai.review.monitor]].map(([title,copy])=>copy&&<p key={title}><b>{title} · </b>{copy}</p>)}</>:
          ai.reviewing?<p role="status">{t("Reading the annual report…","正在分析年报…")}</p>:
          <button className="text-good" onClick={ai.retry}>{t("Retry assessment","重新生成综合分析")}</button>}
        {source}
      </div>
    </Module>}
    {r&&<Module index={8} title={tr("综合总结")} source="SEC XBRL · 10-K / 10-Q">
      <Assessment report={r} review={ai.review} brief={business} translations={ai.translations} url={url} loading={checking||ai.reviewing} retry={ai.retry}/>
      <div className="flex flex-wrap gap-4 text-sm text-good"><ClaudeExport entry={entry} report={r}/></div>
    </Module>}
    </>}
  </div>;
}

export function Questions({entry,report}:Props){
  const t=useLabels(),tr=useTranslation();
  const [query,ask]=useState("");
  const q=query.trim().toLowerCase();
  const rows=[...report?.cards.map(c=>({id:c.metric_id,label:c.name_en,zh:c.name,value:c.current.value,unit:c.unit,formula:c.formula}))??[],
    ...report?.financials?.rows.map(c=>({id:c.metric_id,label:c.name_en,zh:c.name,value:c.cells.at(-1)?.value??null,unit:c.unit,formula:c.formula}))??[]];
  return <section className={panel+" space-y-4"}>
    <h2 className="font-bold">{entry[0]} · {t("Research assistant","研究助手")}</h2>
    {report && <>
      <p className={hint}>{t("Look up financial metrics on this device or copy the report into your own Claude chat. This site does not run Claude or send your data automatically.",
        "可在本机查找财务指标，或复制报告到自己的 Claude 对话。本站不运行 Claude，也不会自动发送数据。")}</p>
      <input type="search" className={field} value={query} onChange={e=>ask(e.target.value)} placeholder={t("Find a metric or formula","搜索指标或公式")}/>
      <div className="flex flex-wrap gap-3 text-sm text-good">{["Revenue","FCF","Debt","ROIC","EPS"].map(x=><button key={x} onClick={()=>ask(x)}>{tr(x)}</button>)}</div>
      {q && rows.filter(r=>(r.label+" "+r.zh+" "+r.formula+" "+tr(r.label)+" "+tr(r.formula)).toLowerCase().includes(q)).slice(0,10).map(r=>
        <div className="border-t border-line pt-2 text-sm" key={r.label}><span className="float-right"><MetricInfo id={r.id} label={tr(r.label)} formula={tr(r.formula)}/></span>{tr(r.label)} · FY{report.latest_fiscal_year} · <b>{tr(formatValue(r.value,r.unit))}</b><p className={hint}>{tr(r.formula)}</p></div>)}
      <ClaudeExport entry={entry} report={report}/>
    </>}
  </section>;
}
