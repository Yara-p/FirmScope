import { useTranslation } from "./i18n/language";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import Logo from "./components/Logo";
import ThemeToggle from "./components/ThemeToggle";
import LanguageSwitch from "./components/LanguageSwitch";
import MetricCard from "./components/MetricCard";
import FinancialTable from "./components/FinancialTable";
import RedFlags from "./components/RedFlags";
import { NamesContext } from "./lib/names";
import { initTheme } from "./lib/theme";
import { ClaudeExport, CompanySearch, FilingList, edgar } from "./pages-research";
import type { Directory, Entry, Filings, Report } from "./pages-research";

const companies = ["MSFT", "AAPL", "NVDA", "CHTR"];
const sections = ["财务指标", "三年报表", "风险检查", "申报文件"];
const repo = "https://github.com/Yara-p/FirmScope";
const highlights = ["revenue_yoy", "gross_margin", "operating_margin", "net_margin", "roe", "roic", "fcf_margin", "current_ratio"];

function Metrics({ report }: { report: Report }) {
  const tr = useTranslation();
  const [filter, choose] = useState("精选");
  const groups = Array.from(new Set(report.cards.map(c => c.group).filter((g): g is string => !!g)));
  const shown = report.cards.filter(c => filter === "精选" ? highlights.includes(c.metric_id) : filter === "全部" || c.group === filter);
  return <>
    <div className="mb-4 flex gap-1 overflow-x-auto pb-2" aria-label={tr("指标分类")}>
      {["精选", "全部", ...groups].map(group =>
        <button key={group} aria-pressed={filter === group} onClick={() => choose(group)}
          className="shrink-0 rounded-full px-3 py-2 text-xs text-muted hover:text-ink aria-pressed:bg-good-soft aria-pressed:text-good">{tr(group)}</button>)}
    </div>
    <div className="grid items-start gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {shown.map(card => <MetricCard key={card.metric_id} card={card} showBenchmark={false} />)}
    </div>
  </>;
}

function Dashboard({ entry, report }: { entry: Entry; report: Report }) {
  const tr = useTranslation();
  const [section, select] = useState(0);
  return <NamesContext.Provider value={report.names}>
    <nav className="mb-4 flex justify-between gap-1 border-b border-line sm:justify-start sm:gap-6" aria-label={tr("财报分析")}>
      {sections.map((s, i) => <button key={s} onClick={() => select(i)} aria-pressed={section === i}
        className="border-b-2 border-transparent pb-3 text-sm font-medium text-muted aria-pressed:border-good aria-pressed:text-good">{tr(s)}</button>)}
    </nav>
    {section === 0 && <Metrics key={entry[0]} report={report} />}
    {section === 1 && report.financials && <>
      <p className="mb-3 text-xs text-muted">{tr("点击科目查看公式与 SEC 出处，左右滑动查看各年数据。")}</p>
      <FinancialTable key={entry[0]} data={report.financials} sources={report.sources} />
    </>}
    {section === 2 && <RedFlags key={entry[0]} flags={report.red_flags} sources={report.sources} />}
    {section === 3 && <FilingList data={report} cik={entry[2]} />}
  </NamesContext.Provider>;
}

function currentTicker() {
  return location.hash.slice(1).toUpperCase().replaceAll(".", "-") || companies[0];
}

function Company({ entry }: { entry: Entry }) {
  const tr = useTranslation();
  const [ticker, name, cik, coverage] = entry;
  const [data, setData] = useState<Report | Filings>();
  const [error, setError] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    if (!coverage) return;
    const controller = new AbortController();
    const { signal } = controller;
    setError(false);
    async function load() {
      const response = await fetch(import.meta.env.BASE_URL + "reports/" + cik + ".bin", { signal });
      if (!response.ok || !response.body) throw Error();
      // A first visit via a shared ticker link may precede service worker activation.
      if ("serviceWorker" in navigator && !navigator.serviceWorker.controller) {
        void navigator.serviceWorker.ready.then(() => fetch(response.url)).catch(() => {});
      }
      const stream = response.body.pipeThrough(new DecompressionStream("gzip"));
      const result = await new Response(stream).json();
      if (!signal.aborted) setData(result);
    }
    load().catch(() => { if (!signal.aborted) setError(true); });
    return () => controller.abort();
  }, [cik, coverage, attempt]);
  const report = data && "cards" in data ? data : undefined;
  return <>
    <div className="fs-hero my-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl px-5 py-5">
      <div className="min-w-0">
        <h1 className="text-xl font-bold tracking-tight sm:text-2xl"><span className="mr-2 text-good">{ticker}</span>{name}</h1>
        <p className="mt-2 text-xs leading-5 text-muted">
          {report && <>FY{report.latest_fiscal_year} · GAAP · </>}CIK {cik}
          {data && <span className="block sm:inline"> <span className="hidden sm:inline">· </span>{tr("收录至")} {data.through}</span>}
        </p>
      </div>
      <div className="flex items-center gap-5">
        <a href={edgar(cik)} className="text-sm text-good hover:underline" target="_blank" rel="noreferrer">{tr("SEC 申报 ↗")}</a>
        {report && <ClaudeExport entry={entry} report={report} />}
      </div>
    </div>
    {error ? <p role="alert" className="text-sm">{tr("无法加载报告，请联网后重试。")}
      <button className="ml-2 text-good" onClick={() => retry(n => n + 1)}>{tr("重试")}</button></p>
      : !data && coverage ? <p role="status">{tr("加载中…")}</p>
      : report ? <Dashboard entry={entry} report={report} />
      : <>
        <p className="mb-4 text-sm text-muted">{tr("此公司缺少可用的标准年度财务数据，请查看 SEC 原始申报。")}</p>
        <FilingList data={data} cik={cik} />
      </>}
  </>;
}

function Pages() {
  const tr = useTranslation();
  const [ticker, setTicker] = useState(currentTicker);
  const [directory, setDirectory] = useState<Directory>();
  const [error, setError] = useState(false);
  useEffect(() => {
    const onChange = () => setTicker(currentTicker());
    window.addEventListener("hashchange", onChange);
    const controller = new AbortController();
    fetch(import.meta.env.BASE_URL + "directory.json", { signal: controller.signal })
      .then(res => res.json()).then(setDirectory)
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => {
      controller.abort();
      window.removeEventListener("hashchange", onChange);
    };
  }, []);
  const entry = directory?.entries.find(item => item[0] === ticker);
  return <>
    <div className="fs-bg" aria-hidden />
    <header className="fs-topbar border-b border-line">
      <div className="mx-auto flex max-w-[1180px] items-center gap-1.5 px-3 py-3 sm:gap-3 sm:px-4">
        <Logo />
        <span className="hidden rounded border border-line px-2 py-1 text-xs text-muted sm:inline">{tr("公开版")}</span>
        <a href={repo} className="ml-auto whitespace-nowrap text-xs text-muted hover:text-good max-[350px]:text-[0px]" aria-label="GitHub">GitHub <span className="text-xs">↗</span></a>
        <ThemeToggle />
        <LanguageSwitch />
      </div>
    </header>
    <main className="mx-auto max-w-[1180px] px-4 py-6">
      {error ? <p role="alert">{tr("部分数据加载失败，请联网后刷新。")} <button onClick={() => location.reload()}>{tr("重试")}</button></p>
        : !directory ? <p role="status">{tr("加载中…")}</p>
        : <>
          <div className="flex flex-col gap-3 md:flex-row md:items-center md:gap-5">
            <CompanySearch directory={directory} />
            <nav className="grid grid-cols-4 gap-1 rounded-xl border border-line bg-card p-1 md:w-80" aria-label={tr("选择公司")}>
              {companies.map(code => <a key={code} href={"#" + code} aria-current={ticker === code ? "page" : undefined}
                className={"fs-tab rounded-lg py-2 text-center text-sm font-semibold " + (code === ticker ? "fs-tab-on" : "text-muted")}>{code}</a>)}
            </nav>
          </div>
          <p className="mt-3 text-xs leading-5 text-muted">
            {directory.entries.length.toLocaleString("en-US")} {tr("个股票代码")} · {directory.reports.toLocaleString("en-US")} {tr("份财务报告")} · {tr("非实时数据")}
          </p>
          {entry ? <Company key={ticker} entry={entry} /> :
            <p className="my-6" role="alert">{tr("没有匹配的公司。请尝试其他代码或名称。")}</p>}
        </>}
      <footer className="mt-8 border-t border-line py-5 text-xs leading-6 text-muted">
        {tr("数据来自 SEC 公开申报。通用指标可能不适用于银行、保险等行业，请核对原始文件。")}
        {" "}<a className="text-good underline" href={repo + "#local-setup"}>{tr("本机完整版")}</a>
      </footer>
    </main>
  </>;
}

initTheme();
createRoot(document.getElementById("root")!).render(<Pages />);
if ("serviceWorker" in navigator) {
  void navigator.serviceWorker.register(import.meta.env.BASE_URL + "sw.js");
}
