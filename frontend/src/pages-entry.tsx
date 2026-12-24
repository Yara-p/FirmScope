import { companyName } from "./i18n/public-data";
import { useTranslation, useLanguage } from "./i18n/language";
import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import "./pages.css";
import AppFrame from "./components/AppFrame";
import Logo from "./components/Logo";
import { TopbarPortal } from "./components/Topbar";
import SectionNav from "./components/SectionNav";
import ErrorBoundary from "./components/ErrorBoundary";
import { NamesContext } from "./lib/names";
import { initTheme } from "./lib/theme";
import { CompanySearch, FilingList, edgar } from "./pages-research";
import type { Directory, Entry, Filings, Report } from "./pages-research";
import { CompanyIcon, QuoteBadge, useQuote } from "./pages-quote";
import { Valuation } from "./pages-analysis";
import { Credit } from "./pages-credit";
import { Industry, Notes, useSaved } from "./pages-profile";
import { Research, Questions } from "./pages-overview";
import { useLabels } from "./pages-common";

const companies=["MSFT","AAPL","NVDA","CHTR","TSLA","AMZN","GOOGL","META"];
const repo="https://github.com/Yara-p/FirmScope";
const route=()=>location.hash.slice(1)||"MSFT";

function Company({entry,directory,saved,toggle,tab}:{
  entry:Entry;directory:Directory;saved:boolean;toggle:()=>void;tab:string;
}) {
  const t=useLabels(),tr=useTranslation();
  const [ticker,name,cik,coverage]=entry;
  const body=useRef<HTMLDivElement>(null);
  const p=directory.profiles?.[cik];
  const market=directory.market;
  const group=directory.benchmarks?.mapping[ticker]?.[0];
  const benchmark=group?directory.benchmarks?.groups[group]:undefined;
  const tabs=[
    ["info",tr("公司信息")],["industry",tr("行业")],["valuation",tr("估值&投资")],["credit",tr("债券与信用")],
    ["chat",tr("AI 对话")],["notes",tr("我的笔记")],["filings",tr("申报文件")]
  ];
  const active=tabs.some(([key])=>key===tab)?tab:"info";
  const quote=useQuote(ticker,p?.exchange);
  const [visited,visit]=useState<string[]>([]);
  useEffect(()=>{
    visit(prev=>prev.includes(active)?prev:[...prev,active]);
    const id=requestAnimationFrame(()=>{
      document.querySelector(".fs-tabs [aria-current=page]")?.scrollIntoView({inline:"nearest",block:"nearest"});
      window.scrollTo(0,0);
    });
    return ()=>cancelAnimationFrame(id);
  },[active,ticker]);
  const [data, setData] = useState<Report | Filings>();
  const [error, setError] = useState(false);
  const [cached,setCached]=useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    if (!coverage) return;
    const controller = new AbortController();
    const { signal } = controller;
    setError(false);
    async function load() {
      const response = await fetch(import.meta.env.BASE_URL + "reports/" + cik + ".bin", { signal,cache:"no-cache" });
      if (!response.ok || !response.body) throw Error();
      setCached(response.headers.has("X-FirmScope-Offline"));
      // A first visit via a shared ticker link may precede service worker activation.
      if ("serviceWorker" in navigator && !navigator.serviceWorker.controller) {
        void navigator.serviceWorker.ready.then(() => fetch(response.url)).catch(() => {});
      }
      const stream = response.body.pipeThrough(new DecompressionStream("gzip"));
      const result = await new Response(stream).json();
      result.filings=result.filings.filter((f:{form:string})=>f.form==="10-K"||f.form==="10-Q");
      if (!signal.aborted) setData(result);
    }
    load().catch(() => { if (!signal.aborted) setError(true); });
    return () => controller.abort();
  }, [cik, coverage, attempt]);

  const report=data && "cards" in data?data:undefined;
  const latest=data?.filings[0];
  const month=Number(p?.end?.slice(0,2));
  const link=(key:string)=>"#"+ticker+"/"+key;
  return <div className="space-y-4">
    <TopbarPortal slot="chip">
      <a href={link("info")} title={name} className="fs-issuer flex min-w-0 items-center gap-1.5 text-sm font-semibold hover:text-good">
        <CompanyIcon ticker={ticker}/><span className="truncate">{ticker}</span>
      </a>
    </TopbarPortal>
    <TopbarPortal slot="quote"><QuoteBadge state={quote}/></TopbarPortal>
    <TopbarPortal slot="tabs">
      <nav aria-label={tr("公司页")} className="fs-tabs flex w-max max-w-full gap-0.5 overflow-x-auto rounded-[11px] p-[3px]">
        {tabs.map(([key,label])=><a key={key} href={link(key)} aria-current={active===key?"page":undefined}
          className={"fs-tab whitespace-nowrap rounded-lg px-3 py-1 text-[13px] "+(active===key?"fs-tab-on font-semibold":"text-muted")}>{label}</a>)}
      </nav>
    </TopbarPortal>
    <div className="fs-hero rounded-2xl px-5 py-4">
      <a href="#search" className="text-xs text-muted hover:text-ink">{tr("← 返回")}</a>
      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
        <CompanyIcon ticker={ticker}/>
        <h1 title={name} className="text-xl font-bold md:text-2xl">{name}</h1>
        <span className="fs-brand-text font-[family-name:var(--font-brand)] text-xl font-bold tracking-wide">{ticker}</span>
        <button onClick={toggle} aria-pressed={saved} className="rounded-md border border-line bg-card px-2 py-0.5 text-xs text-muted aria-pressed:text-good">{tr(saved?"★ 已收藏":"☆ 收藏")}</button>
      </div>
      <div className="mt-2.5 flex flex-wrap gap-1.5 text-xs text-muted [&>span]:rounded-full [&>span]:bg-neutral-soft [&>span]:px-2.5 [&>span]:py-0.5">
        {p?.sic && <span>{tr("行业：")}<a className="text-good hover:underline" href={link("industry")}>{tr(group||p.industry)}</a> (SIC {p.sic})</span>}
        {month>=1 && month<=12 && <span>{tr("财年截止：")}{tr(month+" 月")}</span>}
        {p?.exchange && <span>{tr("交易所：")}{p.exchange}</span>}
        {cached && <span>{t("Offline report · Reload when online","离线报告 · 联网后请刷新")}</span>}
        {latest && <span>{t("Latest indexed filing: ","已收录的最新申报：")}<a href={latest.document||latest.url} target="_blank" rel="noreferrer" className="text-good underline">{latest.form} {latest.filing_date}</a></span>}
      </div>
    </div>
    <div className="flex gap-6 max-lg:gap-0">
      <SectionNav root={body} resetKey={ticker+"/"+active+"/"+!!data}/>
      <div ref={body} className="min-w-0 flex-1 [&_h2]:scroll-mt-[calc(var(--topbar-h)+1rem)]">
        <ErrorBoundary resetKey={ticker+"/"+active}>
          {error?<p role="alert">{tr("无法加载报告，请联网后重试。")} <button className="text-good" onClick={()=>retry(n=>n+1)}>{tr("重试")}</button></p>
          : !data && coverage?<p role="status">{tr("加载中…")}</p>
          : <NamesContext.Provider value={report?.names??{}}>
            {active==="info" && <Research entry={entry} report={report} data={data} profile={p}/>}
            {active==="industry" && <Industry directory={directory} entry={entry}/>}
            {(visited.includes("valuation")||active==="valuation") && <div hidden={active!=="valuation"}><Valuation quote={quote} market={market} report={report} ticker={ticker} benchmark={benchmark} year={directory.benchmarks?.year}/></div>}
            {(visited.includes("credit")||active==="credit") && <div hidden={active!=="credit"}><Credit quote={quote} market={market} report={report} entry={entry}/></div>}
            {active==="filings" && <FilingList data={data} cik={cik}/>}
            {active==="notes" && <Notes entry={entry}/>}
            {active==="chat" && <Questions entry={entry} report={report}/>}
          </NamesContext.Provider>}
        </ErrorBoundary>
      </div>
    </div>
    {active!=="chat" && <a href={link("chat")} aria-label={t("Open AI chat","打开 AI 对话")} style={{background:"var(--brand)"}}
      className="fixed right-4 bottom-4 z-30 grid size-12 place-items-center rounded-full border border-white/30 text-white shadow-lg">
      <svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M4 16a8 8 0 1 1 4 4l-5 1Z"/></svg></a>}
  </div>;
}

function Pages(){
  const tr=useTranslation(),t=useLabels(),language=useLanguage();
  const [path,navigate]=useState(route);
  const [code,tab]=path.split("/");
  const ticker=code.toUpperCase().replaceAll(".","-");
  const saved=useSaved("firmscope.public.favorites");
  const favorites=saved.text.split(",").filter(code=>/^[A-Z0-9-]+$/.test(code));
  const [update,offer]=useState(false);
  const [offline,setOffline]=useState(false);
  const [directory, setDirectory] = useState<Directory>();
  const [error, setError] = useState(false);
  useEffect(() => {
    const onChange=()=>{navigate(route());window.scrollTo(0,0);};
    const controlled=!!navigator.serviceWorker?.controller;
    const changed=()=>{if(controlled) offer(true);};
    navigator.serviceWorker?.addEventListener("controllerchange",changed);
    window.addEventListener("hashchange", onChange);
    const controller = new AbortController();
    fetch(import.meta.env.BASE_URL + "directory.json", { cache:"no-cache", signal: controller.signal })
      .then(res => {setOffline(res.headers.has("X-FirmScope-Offline"));return res.json();}).then(setDirectory)
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => {
      navigator.serviceWorker?.removeEventListener("controllerchange",changed);
      controller.abort();
      window.removeEventListener("hashchange", onChange);
    };
  }, []);
  const entry = directory?.entries.find(item => item[0] === ticker);

  return <AppFrame home={<a className="shrink-0 max-[350px]:[&_svg+span]:hidden" aria-label={tr("FirmScope 首页")} href="#search"><Logo/></a>}
    tools={<a href="#search" className="p-2 text-muted hover:text-good" aria-label={t("Search companies","搜索公司")} title={t("Search companies","搜索公司")}>
      <svg viewBox="0 0 24 24" className="size-5" stroke="currentColor" fill="none" strokeWidth="2"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg></a>}>
    {(update||offline) && <button className="mb-4 w-full rounded-lg bg-good-soft p-2 text-sm text-good" onClick={()=>location.reload()}>{offline?t("Offline data · Retry","离线数据 · 重试"):t("Update available · Reload FirmScope","已有新版本 · 重新加载")}</button>}
    {saved.failed && <p role="alert">{t("Unable to save watchlist.","自选股保存失败")}</p>}
    {error?<p role="alert">{tr("部分数据加载失败，请联网后刷新。")} <button onClick={()=>location.reload()}>{tr("重试")}</button></p>
      :!directory?<p role="status">{tr("加载中…")}</p>
      :entry?<Company key={ticker} entry={entry} directory={directory} tab={tab} saved={favorites.includes(ticker)}
        toggle={()=>saved.save((favorites.includes(ticker)?favorites.filter(v=>v!==ticker):[...favorites,ticker]).join(","))}/>
      :<div className="mx-auto max-w-3xl space-y-5 py-10">
        <h1 className="text-3xl font-bold tracking-tight">Firm<span className="fs-brand-text">Scope</span></h1>
        {code!=="search" && <p role="alert">{tr("没有匹配的公司。请尝试其他代码或名称。")}</p>}
          <div className="flex flex-col gap-3 ">
            <CompanySearch directory={directory} />
          </div>
          <p className="mt-3 text-xs leading-5 text-muted">
            {directory.entries.length.toLocaleString("en-US")} {tr("个股票代码")} · {directory.reports.toLocaleString("en-US")} {tr("份财务报告")} · {t("SEC filing snapshot","SEC 申报快照")} {directory.through && "· "+directory.through}
          </p>
          {favorites.length>0 && <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-muted">{t("Watchlist","自选股")}</span>{favorites.map(code=><a key={code} href={"#"+code} className="rounded-lg bg-good-soft px-2 py-1.5 font-medium text-good">★ {code}</a>)}
          </div>}

        <div className="grid gap-2 sm:grid-cols-2">{companies.map(sym=><a key={sym} href={"#"+sym} className="fs-card rounded-xl border border-line bg-card p-4 text-sm"><strong className="mr-2 text-good">{sym}</strong>{companyName(sym,directory.entries.find(row=>row[0]===sym)?.[1]??sym,language)}</a>)}</div>
      </div>}
    <footer className="mt-8 border-t border-line py-5 text-xs leading-6 text-muted">
      {tr("公开版")} · {t("SEC filing snapshot","SEC 申报快照")} {directory?.through} · {entry && <a className="text-good" href={edgar(entry[2])} target="_blank" rel="noreferrer">{tr("SEC 申报 ↗")}</a>}
      <p>{tr("数据来自 SEC 公开申报。通用指标可能不适用于银行、保险等行业，请核对原始文件。")} <a href={repo} className="text-good">GitHub ↗</a></p>
      {entry && <p>{t("Daily closes via","每日收盘价来源")} <a className="underline" href="https://getmarkethistory.com/data/stocks/us/" target="_blank" rel="noreferrer">Market History</a> / <a className="underline" href="https://api.stocklake.dev/docs/tools" target="_blank" rel="noreferrer">Stocklake</a>
        {t(" · The date is the US trading day. A prior close remains visible until the next daily bar is available."," · 日期为美国交易日。新的日线数据发布前显示上次收盘价。")}</p>}
    </footer>
  </AppFrame>;
}

initTheme();
createRoot(document.getElementById("root")!).render(<Pages />);
if ("serviceWorker" in navigator) {
  void navigator.serviceWorker.register(import.meta.env.BASE_URL + "sw.js",{updateViaCache:"none"}).then(reg=>{
    document.addEventListener("visibilitychange",()=>{if(!document.hidden) void reg.update().catch(()=>{});});
  }).catch(()=>{});
}
