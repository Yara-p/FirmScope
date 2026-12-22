import { useTranslation } from "../i18n/language";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, useParams } from "react-router-dom";
import SectionNav from "../components/SectionNav";
import { TopbarPortal } from "../components/Topbar";
import UpdateNotice from "../components/UpdateNotice";
import { fetchCompanyInfo, type CompanyInfo } from "../lib/companyInfo";
import FavoriteButton from "../components/FavoriteButton";
import ErrorBoundary from "../components/ErrorBoundary";
import ErrorNotice from "../components/ErrorNotice";
import IngestPanel from "./IngestPanel";
import CompanyInfoTab from "./CompanyInfoTab";

// 阶段 8 性能：其他 tab 按需加载（各自打包），首屏只加载公司信息 tab
const ChatHistoryTab = lazy(() => import("./ChatHistoryTab"));
const CompanyIndustryTab = lazy(() => import("./CompanyIndustryTab"));
const NotesTab = lazy(() => import("./NotesTab"));
const ValuationTab = lazy(() => import("./ValuationTab"));
const CreditTab = lazy(() => import("./CreditTab"));

// 每个 tab 是独立模块（SPEC 8.2），不是同一页的锚点
const TABS = [
  { id: "info", label: "公司信息", stage: 2 },
  { id: "industry", label: "行业", stage: 5 },
  { id: "valuation", label: "估值&投资", stage: 6 },
  { id: "credit", label: "债券与信用", stage: 7 },
  { id: "chat", label: "AI 对话", stage: 4 }, // 用户 2026-12-04：“我的注释”改为 AI 对话历史
  { id: "notes", label: "我的笔记", stage: 4 }, // 用户 2026-12-04：AI 对话整理出的笔记
] as const;

const MONTHS = ["", "1 月", "2 月", "3 月", "4 月", "5 月", "6 月", "7 月", "8 月", "9 月", "10 月", "11 月", "12 月"];

type State = { ticker: string; info: CompanyInfo | null; error: string | null };

export default function CompanyPage() {
  const tr = useTranslation();
  const { ticker = "", tab = "info" } = useParams();
  const current = TABS.find((t) => t.id === tab) ?? TABS[0];
  // 手机上 tab 横向滚动：当前 tab 滚进可见范围（例如从链接直接进入“AI 对话”）
  useEffect(() => {
    const id = requestAnimationFrame(() =>
      document.querySelector(".fs-tabs [aria-current=page]")?.scrollIntoView({ inline: "nearest", block: "nearest" }),
    );
    return () => cancelAnimationFrame(id);
  }, [current.id]);
  const [state, setState] = useState<State>({ ticker: "", info: null, error: null });
  const [version, setVersion] = useState(0);
  const body = useRef<HTMLDivElement>(null);
  const reload = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let alive = true;
    fetchCompanyInfo(ticker)
      .then((info) => alive && setState({ ticker, info, error: null }))
      .catch((e: Error) => alive && setState({ ticker, info: null, error: e.message }));
    return () => {
      alive = false;
    };
  }, [ticker, version]);

  const loaded = state.ticker === ticker;
  const notIngested = loaded && !!state.error && state.error.includes("尚未入库");
  const info = loaded ? state.info : null;
  const c = info?.company;
  const fye = c?.fiscal_year_end ? MONTHS[Number(c.fiscal_year_end.slice(0, 2))] : null;

  return (
    <div className="space-y-4">
      {/* 冻结顶栏：代码徽章 + tabs 与 FirmScope 同一行（窄屏 tabs 换到第二行横滑） */}
      <TopbarPortal slot="chip">
        {/* 顶栏只写公司名，不写代码（用户 2026-12-08） */}
        {c?.name && (
          <>
            <span aria-hidden className="h-5 w-px shrink-0 bg-line" />
            <Link
              to={`/company/${ticker}/info`}
              title={c.name}
              className="min-w-0 truncate whitespace-nowrap text-sm font-semibold hover:text-good md:max-w-48"
            >
              {c.name}
            </Link>
          </>
        )}
      </TopbarPortal>
      <TopbarPortal slot="tabs">
        <nav aria-label={tr("公司页")} className="fs-tabs flex w-max max-w-full gap-0.5 overflow-x-auto rounded-[11px] p-[3px]">
          {TABS.map((t) => (
            <NavLink
              key={t.id}
              to={`/company/${ticker}/${t.id}`}
              aria-current={t.id === current.id ? "page" : undefined}
              className={() =>
                `fs-tab whitespace-nowrap rounded-lg px-3 py-1 text-[13px] ${
                  t.id === current.id ? "fs-tab-on font-semibold" : "text-muted"
                }`
              }
            >
              {tr(t.label)}
            </NavLink>
          ))}
        </nav>
      </TopbarPortal>

      <div className="fs-hero rounded-2xl px-5 py-4">
        <Link to="/" className="text-xs text-muted hover:text-ink">
          {tr("← 返回")}
        </Link>
        <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="text-xl font-bold md:text-2xl">{c?.name ?? ticker.toUpperCase()}</h1>
          <span className="fs-brand-text font-[family-name:var(--font-brand)] text-xl font-bold tracking-wide">
            {ticker.toUpperCase()}
          </span>
          {c && <FavoriteButton kind="company" itemKey={ticker.toUpperCase()} />}
        </div>
        {c && (
          <div className="mt-2.5 flex flex-wrap gap-1.5 text-xs text-muted [&>span]:rounded-full [&>span]:bg-neutral-soft [&>span]:px-2.5 [&>span]:py-0.5">
            {info?.industry?.damodaran_slug ? (
              <span>
                {tr("行业：")}
                <Link to={`/industry/${info.industry.damodaran_slug}`} className="text-good hover:underline">
                  {info.industry.damodaran}
                </Link>
                {c.sic && `（SIC ${c.sic}）`}
              </span>
            ) : (
              c.sic && <span>{tr("行业：")}{c.sic_description ?? "—"}（SIC {c.sic}{tr("）")}</span>
            )}
            {fye && <span>{tr("财年截止：")}{tr(fye)}</span>}
            {c.exchange && <span>{tr("交易所：")}{c.exchange}</span>}
            {c.latest_filing && (
              <span>
                {tr("最新申报：")}
                <a href={c.latest_filing.url} target="_blank" rel="noreferrer" className="text-good underline">
                  {c.latest_filing.form} {c.latest_filing.filing_date}
                </a>
                {tr(c.latest_filing.report_date && `（报告期末 ${c.latest_filing.report_date}）`)}
              </span>
            )}
          </div>
        )}
      </div>

      {info && <UpdateNotice ticker={ticker.toUpperCase()} />}

      <div className="flex gap-6">
      <SectionNav root={body} resetKey={`${ticker}/${current.id}`} />
      <div ref={body} className="min-w-0 flex-1 [&_h2]:scroll-mt-[calc(var(--topbar-h)+1rem)]">
      <ErrorBoundary resetKey={`${ticker}/${current.id}`} label={`${current.label} tab `}>
      <Suspense fallback={<div className="text-sm text-muted">{tr("加载中…")}</div>}>
      {notIngested ? (
        <IngestPanel ticker={ticker.toUpperCase()} />
      ) : current.id === "info" ? (
        !loaded ? (
          <div className="text-sm text-muted">{tr("加载中…")}</div>
        ) : state.error ? (
          <ErrorNotice error={state.error} prefix={tr("无法加载公司数据")} onRetry={reload} />
        ) : info ? (
          <CompanyInfoTab info={info} onChecksRerun={reload} />
        ) : null
      ) : current.id === "industry" ? (
        <CompanyIndustryTab ticker={ticker.toUpperCase()} />
      ) : current.id === "chat" ? (
        <ChatHistoryTab ticker={ticker.toUpperCase()} />
      ) : current.id === "notes" ? (
        <NotesTab ticker={ticker.toUpperCase()} />
      ) : current.id === "valuation" ? (
        <ValuationTab ticker={ticker.toUpperCase()} />
      ) : (
        <CreditTab ticker={ticker.toUpperCase()} />
      )}
      </Suspense>
      </ErrorBoundary>
      </div>
      </div>
    </div>
  );
}
