import { aliases, companyName } from "./i18n/public-data";
import { useRef, useState } from "react";
import { type Language, translate, useLanguage, useTranslation } from "./i18n/language";
import type { CompanyInfo, SourceFiling } from "./lib/companyInfo";

// The directory maps multiple share classes to the same SEC report by CIK.
export type Entry = [ticker: string, name: string, cik: string, coverage: 0 | 1 | 2];
export type Profile = { business?:"10-K"|"10-Q"; sic?: string; industry?: string; end?: string; exchange?: string; location?: string; fy?: number; values?: (number|null)[] };
type IndustryStats = Record<string,Record<string,number>>;
export type Benchmarks = {year:string;quarter:string;groups:IndustryStats;census:IndustryStats;mapping:Record<string,[string|null,string|null]>};
type Observation = {value:number; asOf:string; url:string};
export type Market = {treasury?:Observation; erp?:Observation};
export type MarketDefaults = Market;
export type Directory = { market?:Market; entries: Entry[]; reports: number; through?: string; profiles?: Record<string,Profile>; peerKeys?: string[]; benchmarks?:Benchmarks };
export type Instrument = {
  name:string; principal:number; coupon:number|null; coupon_max:number|null; maturity_year:number|null;
  maturity_year_max:number|null; maturity_date:string|null; rate_type:string|null; currency:string|null; is_loan:boolean;
};
export type FilingDetail = {
  url:string; end:string; accession:string; risks?:string[]; instruments?:Instrument[]; debtSource?:string;
  ratings:{rating:string;scope:string;as_of:string|null}[]; segments?:import("./lib/research").Segments;
};
export type Filings = { annualEnds?:string[]; cash?:{period:string;combined:number;restricted:number;accession:string}|null; checked?:boolean; incomplete?:boolean; annualChanged?:boolean; narratives?:import("./pages-business").Narratives; through: string; filings: (SourceFiling & {document?:string;reportedForm?:string;period?:string})[]; detail?:FilingDetail };
export type Report = Pick<CompanyInfo, "cards" | "names" | "financials" | "red_flags" | "sources" | "latest_fiscal_year"> & Filings;
export const edgar = (cik: string) => "https://www.sec.gov/edgar/browse/?CIK=" + cik;

export function CompanySearch({ directory }: { directory: Directory }) {
  const tr = useTranslation(), language=useLanguage();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [open, setOpen] = useState(false);
  const q = query.trim().toUpperCase().replaceAll(".", "-");
  const clean=(value:string)=>value.toUpperCase().replace(/[^A-Z0-9]/g,"");
  const normalized=clean(query);
  const matches = q ? directory.entries.filter(([ticker, name, cik]) =>
    ticker.startsWith(q) || aliases[ticker]?.includes(q) || name.toUpperCase().includes(query.trim().toUpperCase()) || (normalized.length>=3 && clean(name).includes(normalized)) || cik === q.padStart(10, "0")
  ).sort(([a], [b]) => score(b) - score(a)).slice(0, 8) : [];
  function score(ticker: string) { return ticker === q ? 2 : ticker.startsWith(q) ? 1 : 0; }
  const visible = open && !!q;
  function select(ticker: string) {
    location.hash = ticker;
    setQuery("");
    setOpen(false);
  }
  const label = tr("搜索股票代码、公司名称或 CIK");
  return <div className="relative min-w-0 flex-1" onBlur={e => {
    if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
  }}>
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="pointer-events-none absolute left-3.5 top-3.5 size-5 text-muted">
      <circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>
    </svg>
    <input type="search" role="combobox" aria-controls="company-options" aria-expanded={visible}
      aria-activedescendant={visible && matches[active] ? "match-" + active : undefined}
      aria-label={label} placeholder={label} autoComplete="off" spellCheck={false} enterKeyHint="search"
      className="h-12 w-full rounded-xl border border-line bg-card pr-3 pl-11 text-base shadow-sm placeholder:text-muted focus:outline-2 focus:outline-good"
      value={query} onFocus={() => setOpen(true)} onChange={e => {setQuery(e.target.value); setActive(0); setOpen(true);}}
      onKeyDown={e => {
        if (e.nativeEvent.isComposing) return;
        if (e.key === "Escape") setOpen(false);
        if (e.key === "Enter" && visible && matches[active]) {
          select(matches[active][0]);
          e.currentTarget.blur();
        }
        if (matches.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
          e.preventDefault();
          setOpen(true);
          const next = (active + (e.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length;
          setActive(next);
          document.getElementById("match-" + next)?.scrollIntoView({block: "nearest"});
        }
      }} />
    <div id="company-options" role="listbox" aria-label={label} hidden={!visible}
      className="absolute top-full z-30 mt-1 max-h-[50dvh] w-full overflow-y-auto rounded-xl border border-line bg-card p-1 shadow-xl">
      {!matches.length && <p className="p-3 text-sm text-muted">{tr("没有匹配的公司。请尝试其他代码或名称。")}</p>}
      {matches.map(([ticker, name, cik, mode], i) => <button key={ticker} role="option" id={"match-" + i}
        aria-selected={i === active} tabIndex={-1} onMouseDown={e => e.preventDefault()} onClick={() => select(ticker)}
        className="flex w-full items-center gap-2 rounded-lg px-3 py-3 text-left text-sm hover:bg-page aria-selected:bg-good-soft">
        <strong className="min-w-14">{ticker}</strong><span className="min-w-0 flex-1 truncate" title={name}>{companyName(ticker,name,language)}</span>
        <span className="shrink-0 text-right text-[11px] text-muted">
          {directory.profiles?.[cik]?.business
            ?<span className="text-good">{language==="en"?"Business profile":"公司画像"}</span>
            :mode===2?tr("财务报告"):mode?(language==="en"?"Limited data":"有限数据"):(language==="en"?"Check SEC filings":"按需查询财报")}
        </span>
      </button>)}
    </div>
  </div>;
}

function brief([ticker, name, cik]: Entry, report: Report, lang: Language) {
  const label = (text:string) => translate(text,lang);
  const question = lang === "en"
    ? "Analyze growth, profitability, cash flow and risks in English. Cite fiscal years and figures. Separate evidence from inferences and flag missing data."
    : "请用中文分析增长、盈利能力、现金流和风险，注明年份及数字，区分事实与推断，标出缺失信息。" +
      (lang === "mix" ? "保留英文财务术语。" : "");
  const rows = report.financials?.rows.map(row =>
    [label(row.name_en), label(row.unit), ...row.cells.map(c => c.value ?? label("N/A"))].join(" | ")) ?? [];
  const ratios = report.cards.map(card =>
    [label(card.name_en), label(card.unit), card.current.value ?? label("N/A")].join(" | "));
  return [question, name + " (" + ticker + ") · SEC XBRL · " + report.through, edgar(cik),
    (lang==="zh"?"科目 | 单位 | ":"Item | Unit | ") + report.financials?.years.map(y => "FY" + y).join(" | "), ...rows,
    (lang==="zh"?"指标 | 单位（比率以小数表示） | 财年":"Metric | Unit (ratios as decimals) | FY") + report.latest_fiscal_year, ...ratios].join("\n");
}

export function ClaudeExport({ entry, report }: { entry: Entry; report: Report }) {
  const tr = useTranslation();
  const language = useLanguage();
  const dialog = useRef<HTMLDialogElement>(null);
  const [status, setStatus] = useState("");
  const message = brief(entry, report, language);
  return <>
    <button className="text-sm text-good hover:underline" onClick={() => {
      setStatus("");
      dialog.current?.showModal();
    }}>{tr("复制财务数据到 Claude")}</button>
    <dialog ref={dialog} aria-labelledby="claude-title" className="m-auto w-[min(92vw,560px)] rounded-2xl border border-line bg-card p-5 text-sm text-ink shadow-xl backdrop:bg-black/45">
    <div className="flex items-center justify-between gap-3">
      <h2 id="claude-title" className="text-lg font-semibold">{tr("复制财务数据到 Claude")}</h2>
      <form method="dialog"><button className="size-9 rounded-lg bg-page text-lg" aria-label={tr("关闭")}>×</button></form>
    </div>
    <p className="my-3 leading-6 text-muted">{tr("复制下方问题和公开财务数据，在自己的 Claude 对话中粘贴发送。本站不会自动发送数据。")}</p>
    <textarea aria-label={tr("分析问题与数据")} readOnly value={message} onFocus={e => e.target.select()}
      className="h-48 w-full rounded-lg border border-line bg-page p-3 text-xs" />
    <div className="mt-3 flex flex-wrap items-center gap-4">
      <button onClick={async () => {
        try { await navigator.clipboard.writeText(message); setStatus("已复制"); }
        catch { setStatus("请选中文字并手动复制。"); }
      }} className="rounded-lg bg-good px-4 py-2 font-medium text-card">{tr("复制问题和数据")}</button>
      <a href="https://claude.ai/new" target="_blank" rel="noreferrer" className="text-good">{tr("打开 Claude ↗")}</a>
      <span role="status">{tr(status)}</span>
    </div>
    </dialog>
  </>;
}
