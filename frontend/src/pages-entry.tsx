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
import type { CompanyInfo } from "./lib/companyInfo";

type Report = Pick<CompanyInfo, "company" | "cards" | "names" | "financials" | "red_flags" | "sources" | "latest_fiscal_year"> & { through: string };
const companies = ["MSFT", "AAPL", "NVDA", "CHTR"];
const sections = ["财务指标", "三年报表", "风险检查"];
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

function Dashboard({ report }: { report: Report }) {
  const tr = useTranslation();
  const [section, select] = useState(0);
  return <NamesContext.Provider value={report.names}>
    <div className="fs-hero my-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl px-5 py-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight sm:text-2xl">{report.company.name}</h1>
        <p className="mt-2 text-xs text-muted">FY{report.latest_fiscal_year} {tr("· GAAP · SEC XBRL · 样本最新申报")} {report.through}</p>
      </div>
      <a href={"https://www.sec.gov/edgar/browse/?CIK=" + report.company.cik} className="text-sm text-good hover:underline" target="_blank" rel="noreferrer">{tr("SEC 申报 ↗")}</a>
    </div>
    <nav className="mb-4 flex gap-5 border-b border-line" aria-label={tr("财报分析")}>
      {sections.map((s, i) => <button key={s} onClick={() => select(i)} aria-pressed={section === i}
        className="border-b-2 border-transparent pb-3 text-sm font-medium text-muted aria-pressed:border-good aria-pressed:text-good">{tr(s)}</button>)}
    </nav>
    {section === 0 && <Metrics key={report.company.ticker} report={report} />}
    {section === 1 && report.financials && <>
      <p className="mb-3 text-xs text-muted">{tr("点击科目查看公式与 SEC 出处，左右滑动查看各年数据。")}</p>
      <FinancialTable key={report.company.ticker} data={report.financials} sources={report.sources} />
    </>}
    {section === 2 && <RedFlags key={report.company.ticker} flags={report.red_flags} sources={report.sources} />}
  </NamesContext.Provider>;
}

function currentTicker() {
  const hash = location.hash.slice(1).toUpperCase();
  return companies.includes(hash) ? hash : companies[0];
}

function Pages() {
  const tr = useTranslation();
  const [ticker, setTicker] = useState(currentTicker);
  const [reports, setReports] = useState<Record<string, Report>>({});
  const [error, setError] = useState("");
  useEffect(() => {
    const onChange = () => setTicker(currentTicker());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    Promise.all(companies.map(async code => {
      const res = await fetch(import.meta.env.BASE_URL + code + ".json", { signal: controller.signal });
      if (!res.ok) throw Error();
      const data: Report = await res.json();
      setReports(prev => ({ ...prev, [code]: data }));
    })).catch(() => { if (!controller.signal.aborted) setError("部分数据加载失败，请联网后刷新。"); });
    return () => controller.abort();
  }, []);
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
      <nav className="fs-tabs grid grid-cols-4 gap-1 rounded-xl p-1 sm:max-w-md" aria-label={tr("选择公司")}>
        {companies.map(code => <a key={code} href={"#" + code} aria-current={ticker === code ? "page" : undefined}
          className={"fs-tab rounded-lg py-2 text-center text-sm font-semibold " + (code === ticker ? "fs-tab-on" : "text-muted")}>{code}</a>)}
      </nav>
      {error && <p className="mt-5 text-bad" role="alert">{tr(error)} <button onClick={() => location.reload()}>{tr("重试")}</button></p>}
      {reports[ticker] ? <Dashboard report={reports[ticker]} /> : !error && <p className="py-6 text-muted">{tr("加载中…")}</p>}
      <footer className="mt-8 border-t border-line py-5 text-xs leading-6 text-muted">
        {tr("公开版使用四家公司的历史财报样本，数据不会实时更新。点击 ⓘ 查看指标解释与计算公式。")}<br />
        {tr("如需导入其他公司、估值、AI 对话和私人笔记，请使用")} <a className="text-good underline" href={repo + "#local-setup"}>{tr("本机完整版")}</a>{tr("。")}
      </footer>
    </main>
  </>;
}

initTheme();
createRoot(document.getElementById("root")!).render(<Pages />);
if ("serviceWorker" in navigator) {
  void navigator.serviceWorker.register(import.meta.env.BASE_URL + "sw.js");
}
