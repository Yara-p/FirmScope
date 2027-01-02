import { useTranslation } from "../i18n/language";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import AiExtractBar from "../components/research/AiExtractBar";
import DataChecksModule from "../components/DataChecksModule";
import ErrorBoundary from "../components/ErrorBoundary";
import FinancialTable from "../components/FinancialTable";
import MetricCard, { commonPeriods, PeriodLine } from "../components/MetricCard";
import Module from "../components/Module";
import RedFlags from "../components/RedFlags";
import ProfileModule from "../components/research/ProfileModule";
import RisksModule from "../components/research/RisksModule";
import SegmentsModule from "../components/research/SegmentsModule";
import StrategyModule from "../components/research/StrategyModule";
import { FinancialSummaryModule, GroupSummaryLine, OverallSummaryModule } from "../components/research/SummaryModules";
import type { Card, CompanyInfo } from "../lib/companyInfo";
import { NamesContext } from "../lib/names";
import { fetchResearch, isUnavailable, type Research } from "../lib/research";

// 公司信息 tab（SPEC 8.3）：1 公司画像 · 2 业务板块 · 3 关键财务 · 4 财务小结 · 5 风险因素 · 6 红旗检测 · 7 未来战略 · 8 综合总结
// · 9 数据复核（阶段 8，SPEC 5.4）

/** 按指标分类分组，保持后端给出的卡片顺序（用户 2026-12-04：指标加分类） */
function groupCards(cards: Card[]): [string, Card[]][] {
  const out: [string, Card[]][] = [];
  for (const c of cards) {
    const g = c.group ?? "Other";
    const last = out.find(([name]) => name === g);
    if (last) last[1].push(c);
    else out.push([g, [c]]);
  }
  return out;
}

function Missing({ reason }: { reason: string }) {
  const tr = useTranslation();
  return <div className="rounded-lg border border-dashed border-line p-4 text-sm text-muted">{tr(reason)}</div>;
}

function useResearch(ticker: string, nonce: number) {
  const [state, setState] = useState<{ ticker: string; data: Research | null; error: string | null }>({
    ticker: "",
    data: null,
    error: null,
  });
  useEffect(() => {
    let alive = true;
    fetchResearch(ticker)
      .then((data) => alive && setState({ ticker, data, error: null }))
      .catch((e: Error) => alive && setState({ ticker, data: null, error: e.message }));
    return () => {
      alive = false;
    };
  }, [ticker, nonce]);
  return state.ticker === ticker ? state : { ticker, data: null, error: null };
}

function ResearchSlot<T extends object>({
  state,
  pick,
  render,
}: {
  state: { data: Research | null; error: string | null };
  pick: (r: Research) => T;
  render: (v: Exclude<T, { unavailable_reason: string }>) => ReactNode;
}) {
  const tr = useTranslation();
  if (state.error) return <Missing reason={`无法加载：${state.error}`} />;
  if (!state.data) return <div className="text-sm text-muted">{tr("加载中…")}</div>;
  const v = pick(state.data);
  if (isUnavailable(v)) return <Missing reason={v.unavailable_reason} />;
  return <>{render(v as Exclude<T, { unavailable_reason: string }>)}</>;
}

export default function CompanyInfoTab({ info, onChecksRerun }: { info: CompanyInfo; onChecksRerun?: () => void }) {
  const tr = useTranslation();
  const [nonce, setNonce] = useState(0);
  const research = useResearch(info.company.ticker, nonce);
  const reloadResearch = useCallback(() => setNonce((n) => n + 1), []);

  if (info.unsupported) {
    return (
      <section role="status" className="rounded-lg border border-bad bg-bad-soft p-5 text-sm">
        <div className="font-medium text-bad">{tr("暂不支持的行业：")}{tr(info.unsupported.label)}</div>
        <div className="mt-1">{info.unsupported.reason}{tr("。通用指标卡片、财务表和红旗检测不适用，因此不显示。")}</div>
      </section>
    );
  }
  if (info.latest_fiscal_year === null) {
    return (
      <section className="rounded-lg border border-line bg-card p-5 text-sm text-muted">
        {tr("暂无数据：数据库中没有该公司任何财年的 Revenue 数据。")}
      </section>
    );
  }

  const failed = research.data?.status.jobs.filter((j) => j.status === "failed") ?? [];
  const finSum =
    research.data && !isUnavailable(research.data.summaries.financial) ? research.data.summaries.financial : null;
  const pause = research.data?.status.pause;
  const periods = commonPeriods(info.cards);

  return (
    <NamesContext.Provider value={info.names}>
      <div className="space-y-8">
        {research.data && (
          <AiExtractBar ticker={info.company.ticker} research={research.data} onDone={reloadResearch} />
        )}
        {pause && (
          <div role="status" className="rounded-lg border border-bad bg-bad-soft p-3 text-sm text-bad">
            {tr("LLM 抽取已暂停（Claude 订阅额度用尽或被限流），预计恢复：")}
            {pause.resets_at_text ?? new Date(pause.paused_until).toLocaleString()}{tr("。恢复后点「AI 抽取」的“继续”，从断点继续。")}
          </div>
        )}
        {failed.length > 0 && (
          <div role="alert" className="rounded-lg border border-bad bg-bad-soft p-3 text-xs text-bad">
            {failed.length} {tr("个抽取任务失败：")}{failed.map((j) => `${j.task}（${j.error?.slice(0, 80)}）`).join("；")}
          </div>
        )}

        <Module index={1} title={tr("公司画像")} source={tr("10-K Item 1，LLM 整理")}>
          <ResearchSlot state={research} pick={(r) => r.profile} render={(p) => <ProfileModule profile={p} />} />
        </Module>

        <Module index={2} title={tr("业务板块")} source={tr("XBRL 维度数据")}>
          <ResearchSlot state={research} pick={(r) => r.segments} render={(s) => <SegmentsModule segments={s} />} />
        </Module>

        <Module
          index={3}
          title={tr("关键财务")}
          source={tr(`SEC XBRL（10-K / 10-Q），GAAP，最新完整财年${
            info.price ? `；股价：${info.price.source} ${info.price.day} 收盘${info.price.stale ? "（刷新失败，用旧数据）" : ""}` : ""
          }`)}
        >
          <PeriodLine periods={periods}/>
          <div className="space-y-4">
            {groupCards(info.cards).map(([group, cards]) => (
              <div key={group}>
                <h3 className="mb-1.5 text-[11px] font-medium tracking-wide text-muted">{tr(group)}</h3>
                {finSum?.groups?.[group] && <GroupSummaryLine summary={finSum.groups[group]} values={finSum.values} />}
                <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                  {cards.map((c) => (
                    <MetricCard periods={periods} key={c.metric_id} card={c} />
                  ))}
                </div>
              </div>
            ))}
          </div>
          {info.financials && (
            <div className="pt-2">
              <h3 className="mb-2 text-sm font-bold">{tr("三年核心财务")}</h3>
              <FinancialTable data={info.financials} sources={info.sources} />
            </div>
          )}
          <DataChecksSection ticker={info.company.ticker} onRerun={onChecksRerun} />
        </Module>

        <Module index={4} title={tr("财务小结")} source={tr("SEC XBRL 指标与红旗，LLM 分析；数字由程序从 XBRL 填入")}>
          <ResearchSlot
            state={research}
            pick={(r) => r.summaries.financial}
            render={(s) => <FinancialSummaryModule summary={s} />}
          />
        </Module>

        <Module index={5} title={tr("风险因素")} source={tr("10-K Item 1A 年度对比 + 10-Q Part II Item 1A，LLM 归纳")}>
          <ResearchSlot state={research} pick={(r) => r.risks} render={(r) => <RisksModule risks={r} />} />
        </Module>

        <Module index={6} title={tr("红旗检测")} source={tr("SEC XBRL 规则；审计师 / going concern 为申报文本规则；指引未实现来自上年 MD&A 目标核对")}>
          <RedFlags
            flags={info.red_flags}
            sources={info.sources}
            reasoning={finSum?.red_flags}
            values={finSum?.values}
          />
        </Module>

        <Module index={7} title={tr("未来战略")} source={tr("10-K Item 7 MD&A，LLM 整理")}>
          <ResearchSlot state={research} pick={(r) => r.strategy} render={(s) => <StrategyModule strategy={s} />} />
        </Module>

        <Module index={8} title={tr("综合总结")} source={tr("综合以上各模块，LLM 分析；数字由程序从 XBRL 填入")}>
          <ResearchSlot
            state={research}
            pick={(r) => r.summaries.overall}
            render={(s) => <OverallSummaryModule summary={s} />}
          />
        </Module>
      </div>
    </NamesContext.Provider>
  );
}

// 数据复核：放在关键财务底部，默认收起，点开才请求 /checks（用户 2026-12-08）
const CHECK_RULES =
  "规则判断，不用 LLM：SEC XBRL vs FMP（免费档最近 5 个财年 + 5 个季度，期末日期对齐，TTM 不比较），相差 ≤ 2% 算一致，EPS 用 ±$0.01；超出时先换口径重算（重述、拆股、基本 / 稀释、NCI、租赁、无形资产 Capex），能对上算“口径不同”。股价：Alpha Vantage vs FMP 同日实际收盘价。内部勾稽：SEC XBRL 报告值 vs 由其他科目推算（资产负债表恒等式、四季合计、毛利、EPS、分部合计、债券清单 / 到期表；容差见 config/thresholds.yaml）。";

function DataChecksSection({ ticker, onRerun }: { ticker: string; onRerun?: () => void }) {
  const tr = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div className="border-t border-line pt-3">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-1.5 text-sm font-bold hover:text-good"
      >
        <span className="text-xs text-muted">{open ? "▾" : "▸"}</span>
        {tr("数据复核")}
      </button>
      {open && (
        <div className="mt-3 space-y-3">
          <ErrorBoundary label={tr("数据复核")}>
            <DataChecksModule ticker={ticker} onRerun={onRerun} />
          </ErrorBoundary>
          <div className="text-[11px] leading-relaxed text-muted">{tr("出处：")}{CHECK_RULES}</div>
        </div>
      )}
    </div>
  );
}
