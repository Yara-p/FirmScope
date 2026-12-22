import { useTranslation } from "../i18n/language";
import { useCallback, useEffect, useState } from "react";
import AiSummaryCard from "../components/valuation/AiSummaryCard";
import DcfPanel from "../components/valuation/DcfPanel";
import RangeChart from "../components/valuation/RangeChart";
import Section from "../components/valuation/Section";
import Strategies from "../components/valuation/Strategies";
import ValuationMetrics from "../components/valuation/ValuationMetrics";
import {
  fetchValuation,
  generateAiSummary,
  pct,
  resetDcf,
  saveDcf,
  SIGNAL_CLS,
  usd,
  type DcfData,
  type PriceSignal,
  type SummaryItem,
  type ValuationPage,
} from "../lib/valuation";

// 公司页“估值&投资”tab（SPEC 8.5，阶段 6）。规则计算为主；AI 小结按需生成。
// 每个板块的数据来源和读法收在标题旁的 ⓘ 里（用户 2026-12-06）。

function ImpliedGrowth({ d }: { d: DcfData }) {
  const tr = useTranslation();
  const ig = d.implied_growth;
  const ex = ig.explain;
  const rows = [{ key: "implied", name_en: "股价隐含增速", value: ig.value, label: null as string | null }, ...ig.compare];
  const vals = rows.map((r) => r.value).filter((v): v is number => v !== null);
  const max = Math.max(0.01, ...vals.map(Math.abs));
  return (
    <div className="space-y-2">
      {ex && (
        <div className="space-y-1 rounded-xl border border-line bg-card p-3 text-sm leading-relaxed">
          <p>{ex.meaning}</p>
          {ex.compare && <p className="text-xs text-muted">{tr("对比：")}{ex.compare}</p>}
          {ex.verdict && (
            <p>
              {ex.tone && (
                <span className={`mr-1.5 rounded px-1.5 py-0.5 text-xs ${SIGNAL_CLS[ex.tone]}`}>
                  {tr(ex.tone === "cheap" ? "预期偏低" : ex.tone === "expensive" ? "预期偏高" : "预期适中")}
                </span>
              )}
              {ex.verdict}
            </p>
          )}
        </div>
      )}
      <div className="rounded-xl border border-line bg-card p-3">
        {ig.value === null ? (
          <div className="text-sm text-muted">{tr("暂无：")}{tr(ig.unavailable_reason)}</div>
        ) : (
          <div className="space-y-1.5">
            {rows.map((r) => (
              <div key={r.key} className="grid grid-cols-[10rem_1fr_4rem] items-center gap-2 text-xs sm:grid-cols-[16rem_1fr_4rem]">
                <span className={r.key === "implied" ? "font-medium" : "text-muted"} title={r.label ?? undefined}>
                  {tr(r.name_en)}
                </span>
                <div className="relative h-2.5 rounded bg-neutral-soft">
                  {r.value !== null && (
                    <div
                      className={`absolute h-2.5 rounded ${r.key === "implied" ? "bg-good" : "bg-muted/40"}`}
                      style={{ width: `${(Math.abs(r.value) / max) * 100}%` }}
                    />
                  )}
                </div>
                <span className={`num text-right ${r.key === "implied" ? "font-semibold" : ""}`}>{pct(r.value)}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

const SIGNAL_TAG: Record<"买入" | "观望" | "卖出", string> = {
  买入: "bg-up text-white",
  观望: "bg-neutral-soft text-ink",
  卖出: "bg-down text-white",
};

/** 价格区间：买入线 / 卖出线 + 当前股价位置（规则信号，不构成投资建议） */
function SignalBox({ g }: { g: PriceSignal }) {
  const tr = useTranslation();
  if (!g.label || g.buy_below === undefined || g.sell_above === undefined || g.price === undefined) {
    return <div className="mt-2 text-xs text-muted">{tr("价格区间暂无：")}{tr(g.unavailable_reason)}</div>;
  }
  const hi = Math.max(g.sell_above * 1.15, g.price * 1.05);
  const pos = (x: number) => `${Math.min(100, Math.max(0, (x / hi) * 100))}%`;
  return (
    <div className="mt-3 space-y-1.5 rounded-lg bg-neutral-soft/50 p-2.5 text-xs">
      <div className="grid gap-1 sm:grid-cols-3">
        <div>
          <span className="text-up">{tr("买入")}</span> <span className="num font-medium">≤ {usd(g.buy_below)}</span>
        </div>
        <div>
          <span className="text-muted">{tr("观望")}</span>{" "}
          <span className="num font-medium">
            {usd(g.buy_below)} – {usd(g.sell_above)}
          </span>
        </div>
        <div>
          <span className="text-down">{tr("卖出")}</span> <span className="num font-medium">≥ {usd(g.sell_above)}</span>
        </div>
      </div>
      <div className="relative h-2 rounded-full bg-neutral-soft" aria-hidden>
        <div className="absolute h-2 rounded-l-full bg-up/40" style={{ left: 0, width: pos(g.buy_below) }} />
        <div className="absolute right-0 h-2 rounded-r-full bg-down/40" style={{ left: pos(g.sell_above) }} />
        <div className="absolute -top-1 h-4 w-1 -translate-x-1/2 rounded bg-ink" style={{ left: pos(g.price) }} title={tr(`股价 ${usd(g.price)}`)} />
      </div>
      <div className="text-ink/80">
        {g.zone}
        {tr(g.price_share_above !== null && g.price_share_above !== undefined && `；${Math.round(g.price_share_above * 100)}% 的 DCF 模拟价值高于现价`)}
      </div>
      {g.context_range && <div className="text-muted">{tr("参考：")}{g.context_range.text}{tr("（见估值区间汇总）")}</div>}
      <div className="text-[11px] leading-relaxed text-muted">{g.rule}</div>
    </div>
  );
}

function Summary({ s }: { s: ValuationPage["summary"] }) {
  const tr = useTranslation();
  const cards: { title: string; items: SummaryItem[]; cls: string }[] = [
    { title: "支持买入的理由", items: s.pros, cls: "border-t-up" },
    { title: "反对买入的理由", items: s.cons, cls: "border-t-down" },
    { title: "关键分歧", items: s.divergences, cls: "border-t-neutral" },
    { title: "更有吸引力的条件", items: s.conditions, cls: "border-t-good" },
  ];
  const c0 = s.conclusion;
  const stanceCls = { attractive: "border-l-up", stretched: "border-l-down", mixed: "border-l-neutral", fair: "border-l-neutral" };
  return (
    <div className="space-y-3">
      {c0 && (
        <div className={`rounded-xl border border-l-4 border-line bg-card p-4 ${stanceCls[c0.stance]}`}>
          <div className="text-xs text-muted">{tr("结论")}</div>
          <div className="mt-0.5 flex flex-wrap items-center gap-2">
            {c0.signal?.label && <span className={`rounded px-2 py-0.5 text-sm font-semibold ${SIGNAL_TAG[c0.signal.label]}`}>{tr(c0.signal.label)}</span>}
            <span className="text-base font-semibold">{c0.headline}</span>
          </div>
          {c0.signal && <SignalBox g={c0.signal} />}
          {c0.reasons.length > 0 && (
            <ol className={`mt-2 space-y-0.5 text-sm text-ink/80 ${c0.reasons.length > 1 ? "list-decimal pl-5" : ""}`}>
              {c0.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ol>
          )}
          <div className="mt-2 text-[11px] text-muted">{tr("下面四栏是每个观点的理由")}</div>
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-2">
        {cards.map((c) => (
          <div key={c.title} className={`rounded-xl border border-t-2 border-line bg-card p-3 ${c.cls}`}>
            <div className="mb-1.5 text-sm font-medium">{c.title}</div>
            {c.items.length === 0 ? (
              <div className="text-xs text-muted">{tr("无")}</div>
            ) : (
              <ol className={`space-y-2 ${c.items.length > 1 ? "list-decimal pl-5 marker:text-muted" : ""}`}>
                {c.items.map((x, i) => (
                  <li key={`${i}-${x.text}`} className="text-sm">
                    <div className="font-medium">{x.text}</div>
                    {x.why && <div className="mt-0.5 text-xs leading-relaxed text-ink/70">{x.why}</div>}
                  </li>
                ))}
              </ol>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export default function ValuationTab({ ticker }: { ticker: string }) {
  const tr = useTranslation();
  const [state, setState] = useState<{ ticker: string; data: ValuationPage | null; error: string | null }>({
    ticker: "",
    data: null,
    error: null,
  });
  const [ai, setAi] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null });

  const load = useCallback(() => {
    return fetchValuation(ticker)
      .then((data) => setState({ ticker, data, error: null }))
      .catch((e: Error) => setState({ ticker, data: null, error: e.message }));
  }, [ticker]);

  useEffect(() => {
    void load();
  }, [load]);

  if (state.ticker !== ticker) return <div className="text-sm text-muted">{tr("加载中…")}</div>;
  if (state.error || !state.data) {
    return <div className="rounded-lg border border-dashed border-line p-4 text-sm text-muted">{tr("暂无数据：")}{state.error}</div>;
  }
  const d = state.data;
  const apply = (p: Promise<ValuationPage>) =>
    p.then((data) => setState({ ticker, data, error: null })).catch((e: Error) => alert(e.message));
  const genAi = () => {
    setAi({ busy: true, error: null });
    generateAiSummary(ticker)
      .then((data) => {
        setState({ ticker, data, error: null });
        setAi({ busy: false, error: null });
      })
      .catch((e: Error) => setAi({ busy: false, error: e.message }));
  };
  const info = d.sections;
  // 只列历史区间（5 年）内的拆股
  const histFrom = d.metrics.find((m) => m.history?.stats)?.history?.stats?.from ?? "";
  const splits = d.splits.filter((s) => s.month >= histFrom);
  let n = 0;

  return (
    <div className="space-y-6">
      {d.unsupported_reason && (
        <div role="note" className="rounded-lg border border-bad bg-bad-soft p-3 text-sm text-bad">
          {d.unsupported_reason}{tr("：DCF、策略和估值区间不适用，只显示估值指标。")}
        </div>
      )}
      {!d.price && <div className="text-sm text-muted">{tr("股价暂无：")}{d.price_unavailable_reason}</div>}

      <Section index={++n} title={tr("估值指标")} info={info.metrics}>
        <ValuationMetrics metrics={d.metrics} groups={d.metric_groups} />
        {splits.length > 0 && (
          <div className="text-[11px] text-muted">
            {tr("历史区间内的拆股：")}{splits.map((s) => `${s.month.slice(0, 7)} ×${s.ratio}`).join("，")}{tr("（历史倍数已换算）")}
          </div>
        )}
        {!d.unsupported_reason && <AiSummaryCard summary={d.ai_summary} block="valuation" busy={ai.busy} error={ai.error} onGenerate={genAi} />}
      </Section>

      {!d.unsupported_reason && (
        <>
          <Section index={++n} title={tr("投资策略")} info={info.strategies}>
            <Strategies items={d.strategies} onChanged={() => void load()} />
            <AiSummaryCard summary={d.ai_summary} block="strategies" busy={ai.busy} error={ai.error} onGenerate={genAi} />
          </Section>

          {d.dcf && (
            <Section index={++n} title="DCF Scenario Analysis" info={info.dcf}>
              <DcfPanel d={d.dcf} onSave={(s, sbc) => apply(saveDcf(ticker, s, sbc))} onReset={() => apply(resetDcf(ticker))} />
            </Section>
          )}

          {d.range && (
            <Section index={++n} title={tr("估值区间汇总")} info={info.range}>
              <RangeChart range={d.range} />
            </Section>
          )}

          {d.dcf && (
            <Section index={++n} title={tr("反推隐含增长")} info={info.implied}>
              <ImpliedGrowth d={d.dcf} />
            </Section>
          )}
        </>
      )}

      {!d.unsupported_reason && (
        <Section index={++n} title={tr("总结")} info={info.summary}>
          <Summary s={d.summary} />
        </Section>
      )}

      {/* 用户 2026-12-03：外部分析师观点从风险因素移到这里 */}
      <section className="rounded-lg border border-dashed border-line bg-card p-4 text-sm text-muted">
        <div className="font-medium text-ink">{tr("外部分析师观点")}</div>
        <div className="mt-1">{tr("暂无：需要网络搜索数据源，尚未实现。")}</div>
      </section>
    </div>
  );
}
