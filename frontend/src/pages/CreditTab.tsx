import { useTranslation } from "../i18n/language";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useInfoSet } from "../components/InfoExpand";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ComposedChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { citationLabel } from "../components/Citations";
import { useChat } from "../components/chat/ChatProvider";
import { useAi } from "../lib/ai";
import BondTable from "../components/credit/BondTable";
import CreditCards from "../components/credit/CreditCards";
import Section, { InfoButton } from "../components/valuation/Section";
import {
  clearBondPrice,
  extractCredit,
  fetchCredit,
  KIND_LABEL,
  pct,
  setBondPrice,
  usdB,
  type Citation,
  type CreditPage,
  type Point,
  type Portfolio,
} from "../lib/credit";

// 公司页“债券与信用”tab（SPEC 8.6，阶段 7）。数字全部来自 XBRL / 规则；LLM 只抽取条款文字和优先级，标“待核对”。

function Sources({ citations }: { citations: Citation[] }) {
  const tr = useTranslation();
  if (!citations.length) return null;
  return (
    <details className="text-[11px] text-muted">
      <summary className="cursor-pointer select-none">{tr("出处")} {citations.length}</summary>
      <ul className="mt-0.5 space-y-0.5 pl-3">
        {citations.map((c, i) => (
          <li key={`${c.accession}-${c.paragraph ?? i}`}>{citationLabel(c)}</li>
        ))}
      </ul>
    </details>
  );
}

function Terms({ d }: { d: CreditPage }) {
  const tr = useTranslation();
  const { addQuote } = useChat();
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      <span className="text-muted">{tr("术语")}</span>
      {d.terms.map((t) => (
        <button
          key={t.key}
          type="button"
          title={t.short}
          onClick={() => addQuote({ text: `${t.name}：${t.short}`, module: "债券与信用", ticker: d.ticker }, "解释一下")}
          className="rounded-full border border-line bg-card px-2 py-0.5 hover:border-good hover:text-good"
        >
          {t.name}
        </button>
      ))}
    </div>
  );
}

/** 编号要点：观点（加粗）+ 理由（数据支撑），和估值&投资的总结同一写法 */
function Points({ items, className = "" }: { items: Point[]; className?: string }) {
  if (!items.length) return null;
  return (
    <ol className={`space-y-2 ${items.length > 1 ? "list-decimal pl-5 marker:text-muted" : ""} ${className}`}>
      {items.map((x, i) => (
        <li key={`${i}-${x.text}`} className="text-sm">
          <div className="font-medium">{x.text}</div>
          {x.why && <div className="mt-0.5 text-xs leading-relaxed text-ink/70">{x.why}</div>}
        </li>
      ))}
    </ol>
  );
}

/** 概念解释：标签 + 一段话，比正文醒目 */
function What({ label, text }: { label: string; text: string }) {
  const tr = useTranslation();
  return (
    <div className="rounded-xl border border-good/30 bg-good-soft/30 p-3 text-sm leading-relaxed">
      <span className="font-medium">{label}{tr("：")}</span>
      {text}
    </div>
  );
}

function Box({ title, children, className = "" }: { title?: string; children: ReactNode; className?: string }) {
  return (
    <div className={`rounded-xl border border-line bg-card p-3 ${className}`}>
      {title && <div className="mb-1.5 text-xs text-muted">{title}</div>}
      {children}
    </div>
  );
}

function PortfolioBox({ pf }: { pf: Portfolio }) {
  const tr = useTranslation();
  const info = useInfoSet();
  const items: { key: string; value: string; extra?: string }[] = [
    { key: "fair_value", value: usdB(pf.fair_value) },
    { key: "principal", value: usdB(pf.principal) },
    { key: "price", value: pf.price?.toFixed(1) ?? "—" },
    { key: "yield", value: pct(pf.yield, 2) },
    {
      key: "spread",
      value: pf.spread == null ? "—" : `${Math.round(pf.spread * 10000)}bp`,
      extra: pf.treasury ? `vs ${pf.treasury.column} 国债 ${pct(pf.treasury.value, 2)}` : undefined,
    },
  ];
  return (
    <Box title={tr(`债务组合隐含定价（${pf.as_of}，10-K 公允价值）`)}>
      {pf.unavailable_reason && !pf.price ? (
        <div className="text-sm text-muted">{tr("暂无：")}{tr(pf.unavailable_reason)}</div>
      ) : (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
            {items.map((it) => (
              <span key={it.key} className="inline-flex items-baseline gap-1">
                <span>{pf.terms[it.key]?.name ?? it.key}</span>
                <InfoButton open={info.isOpen(it.key)} onClick={() => info.toggle(it.key)} />
                <span className="num font-medium">{it.value}</span>
                {it.extra && <span className="text-xs text-muted">{it.extra}</span>}
              </span>
            ))}
          </div>
          {info.any && items.some((it) => info.isOpen(it.key)) && (
            <div className="space-y-1 rounded-lg bg-good-soft/40 px-2 py-1.5 text-xs leading-relaxed">
              {items
                .filter((it) => info.isOpen(it.key) && pf.terms[it.key])
                .map((it) => (
                  <div key={it.key}>
                    <span className="font-medium">{pf.terms[it.key].name}{tr("：")}</span>
                    {pf.terms[it.key].text}
                  </div>
                ))}
            </div>
          )}
          <Points items={pf.reading} />
        </div>
      )}
    </Box>
  );
}

function Overview({ d }: { d: CreditPage }) {
  const tr = useTranslation();
  const o = d.overview!;
  return (
    <div className="space-y-4">
      {o.groups.map((g) => (
        <div key={g.key} className="space-y-1.5">
          <div className="text-xs font-medium text-muted">{g.title}</div>
          <CreditCards cards={g.cards} />
        </div>
      ))}
      <Box title={tr("小结")}>
        <div className="mb-2 text-base font-semibold">{o.summary.headline}</div>
        <Points items={o.summary.points} />
      </Box>
      <PortfolioBox pf={o.portfolio} />
    </div>
  );
}

function BondList({ d, onSave, onClear }: { d: CreditPage; onSave: (id: number, p: number, dt: string) => Promise<void>; onClear: (id: number) => Promise<void> }) {
  const tr = useTranslation();
  const b = d.bonds!;
  const live = b.rows.filter((r) => !r.analysis?.matured);
  return (
    <div className="space-y-1.5">
      <div className="text-xs text-muted">
        {tr("公司对外发行、还没到期的每一只债券和贷款（")}{live.length} {tr("只，合计")} {usdB(live.reduce((a, r) => a + (r.principal ?? 0), 0))}{tr("，截至")} {b.as_of}{tr("）")}
      </div>
      <BondTable rows={b.rows} onSave={onSave} onClear={onClear} />
    </div>
  );
}

/** 条款抽取入口：条款与保护没有内容时整节隐藏，入口放在页面顶部 */
function ExtractBar({ d, busy, error, onExtract }: { d: CreditPage; busy: boolean; error: string | null; onExtract: () => void }) {
  const tr = useTranslation();
  const ex = d.extraction;
  if (ex?.done) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-dashed border-line p-2 text-xs">
      <span className="text-muted">{tr("条款、优先级和评级文字还没从附注和信贷协议里抽取（LLM，约 2–3 分钟，每份申报只做一次）")}</span>
      <button type="button" disabled={busy} onClick={onExtract} className="rounded-lg bg-good px-2.5 py-0.5 text-white disabled:opacity-50">
        {tr(busy ? "抽取中…" : "抽取债务条款")}
      </button>
      {(error || ex?.debt_terms?.error || ex?.covenants?.error) && (
        <span className="text-bad">{error ?? ex?.debt_terms?.error ?? ex?.covenants?.error}</span>
      )}
    </div>
  );
}

function Wall({ d }: { d: CreditPage }) {
  const tr = useTranslation();
  const w = d.maturity_wall!;
  if (w.unavailable_reason) return <div className="text-sm text-muted">{tr("暂无：")}{tr(w.unavailable_reason)}</div>;
  const data = w.bars.map((b) => ({ ...b, v: b.principal === null ? null : b.principal / 1e9 }));
  // 纵轴要容纳 FCF 和可动用资金两条参考线（现金多的公司参考线会高过所有柱子）
  const top = Math.max(...data.map((b) => b.v ?? 0), (w.fcf ?? 0) / 1e9, (w.available ?? 0) / 1e9) * 1.08;
  return (
    <div className="space-y-3">
      {w.what && <What label={tr("到期墙（Maturity Wall）是什么")} text={w.what} />}
      <div className="space-y-1 rounded-xl border border-line bg-card p-3">
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 16, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--color-line)" strokeDasharray="2 3" />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} domain={[0, top]} tickFormatter={(v: number) => `$${Math.round(v)}B`} width={48} />
              <Tooltip formatter={(v) => [`$${Number(v).toFixed(2)}B`, "到期本金"]} />
              <Bar dataKey="v" fill="var(--color-neutral)" isAnimationActive={false} />
              {w.fcf !== null && w.fcf > 0 && (
                <ReferenceLine y={w.fcf / 1e9} stroke="var(--color-good)" strokeDasharray="4 3" label={{ value: "FCF", position: "right", fontSize: 11, fill: "var(--color-good)" }} />
              )}
              {w.available !== null && (
                <ReferenceLine y={w.available / 1e9} stroke="var(--color-bad)" strokeDasharray="2 2" label={{ value: "现金", position: "insideTopLeft", fontSize: 11, fill: "var(--color-bad)" }} />
              )}
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="flex flex-wrap gap-x-4 text-[11px] text-muted">
          <span>
            FCF {usdB(w.fcf)}{tr("/年（")}{w.fcf_period}{tr("）")}
          </span>
          <span>{tr("现金")} {usdB(w.available)}</span>
        </div>
      </div>
      <Points items={w.points} />
    </div>
  );
}

function Ratings({ d }: { d: CreditPage }) {
  const tr = useTranslation();
  const r = d.ratings!;
  const im = r.implied;
  const sp = r.spreads;
  const idx = sp.index;
  const company = sp.company.map((c) => ({ date: c.date, company: c.spread * 100 }));
  const series = [...(idx?.points ?? []).map((p) => ({ date: p.date, index: p.value * 100 })), ...company].sort((a, b) =>
    a.date.localeCompare(b.date),
  );
  return (
    <div className="space-y-3">
      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded-xl border border-line bg-card p-3 text-sm">
          <div className="mb-1 text-xs text-muted">{tr("申报披露的评级")}</div>
          {r.actual.length === 0 ? (
            <div className="text-muted">{tr("申报未披露")}</div>
          ) : (
            <ul className="space-y-1">
              {r.actual.map((a, i) => (
                <li key={i}>
                  <span className="num font-semibold">{a.rating}</span>
                  <span className="ml-1.5 text-xs text-muted">
                    {[a.agency !== "未说明" && a.agency, a.scope, a.outlook && `展望 ${a.outlook}`, a.as_of, a.source === "llm" ? "LLM 抽取，待核对" : "XBRL"]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                  {a.vs_implied !== null && a.vs_implied !== 0 && (
                    <span className={`ml-1.5 text-xs ${a.vs_implied > 0 ? "text-bad" : "text-good"}`}>
                      {tr(a.vs_implied > 0 ? `比隐含评级高 ${a.vs_implied} 级` : `比隐含评级低 ${-a.vs_implied} 级`)}
                    </span>
                  )}
                  <Sources citations={a.citations} />
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="rounded-xl border border-line bg-card p-3 text-sm">
          <div className="mb-1 text-xs text-muted">{tr("Damodaran 隐含评级（")}{im.table ?? "—"}{tr("）")}</div>
          {im.unavailable_reason ? (
            <div className="text-muted">{tr("暂无：")}{tr(im.unavailable_reason)}</div>
          ) : (
            <>
              <div>
                EBIT / Interest <span className="num font-medium">{im.coverage?.toFixed(2)}x</span>
                <span className="mx-1.5 text-muted">→</span>
                <span className="num font-semibold">{im.rating}</span>

              </div>
              <div className="text-[11px] text-muted">{im.period}</div>
              {im.stale_note && <div className="text-xs text-bad">{im.stale_note}</div>}
              {im.rows && (
                <details className="mt-1 text-xs">
                  <summary className="cursor-pointer select-none text-muted">{tr("对照表")}</summary>
                  <table className="mt-1 w-full">
                    <tbody>
                      {im.rows.map((x) => (
                        <tr key={x.rating} className={x.current ? "font-semibold text-good" : ""}>
                          <td className="num">
                            {x.low < -1000 ? "<" : x.low.toFixed(2)} – {x.high > 1000 ? "∞" : x.high.toFixed(2)}
                          </td>
                          <td>{x.rating}</td>
                          <td className="num text-right">{pct(x.spread, 2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              )}
            </>
          )}
        </div>
      </div>
      <div className="rounded-xl border border-line bg-card p-3">
        <div className="mb-1 flex flex-wrap items-baseline gap-x-2 text-xs text-muted">
          <span>{tr("信用利差")}</span>
          {idx && (
            <span>
              ICE BofA {idx.rating} OAS（{sp.bucket_basis ?? ""}{tr("）最新")} {pct(idx.latest, 2)}{tr("，")}{idx.latest_date}
            </span>
          )}
        </div>
        {sp.unavailable_reason && !idx ? (
          <div className="text-sm text-muted">{tr("暂无：")}{tr(sp.unavailable_reason)}</div>
        ) : (
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={series} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke="var(--color-line)" strokeDasharray="2 3" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={40} />
                <YAxis tick={{ fontSize: 11 }} tickFormatter={(v: number) => `${v.toFixed(1)}%`} width={44} />
                <Tooltip formatter={(v, n) => [`${Number(v).toFixed(2)}%`, n === "index" ? `${idx?.rating ?? ""} 指数` : "公司隐含（年报）"]} />
                <Line dataKey="index" stroke="var(--color-neutral)" dot={false} strokeWidth={1.5} isAnimationActive={false} connectNulls />
                <Scatter dataKey="company" fill="var(--color-good)" isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        )}
        <div className="flex flex-wrap gap-x-4 text-[11px] text-muted">
          <span>{tr("灰线：同评级公司债指数")}</span>
          <span>{tr("蓝点：公司债务的隐含利差（每期公允价值推算）")}</span>
        </div>
      </div>
      <Points items={r.points} />
    </div>
  );
}

function Covenants({ d }: { d: CreditPage }) {
  const tr = useTranslation();
  const c = d.covenants!;
  const ex = d.extraction;
  const kinds = Object.keys(KIND_LABEL).filter((k) => c.items.some((i) => i.kind === k));
  return (
    <div className="space-y-3">
      {(c.structure || c.revolver) && (
        <div className="grid gap-3 md:grid-cols-2">
          {c.structure && (
            <div className="rounded-xl border border-line bg-card p-3 text-sm">
              <div className="mb-1 text-xs text-muted">{tr("债务结构")}</div>
              <p className="leading-relaxed">{c.structure.text}</p>
              <Sources citations={c.structure.citations} />
            </div>
          )}
          {c.revolver && (
            <div className="rounded-xl border border-line bg-card p-3 text-sm">
              <div className="mb-1 text-xs text-muted">{tr("循环授信")}</div>
              <p className="leading-relaxed">{c.revolver.text}</p>
              <Sources citations={c.revolver.citations} />
            </div>
          )}
        </div>
      )}
      {kinds.map((k) => (
        <div key={k} className="space-y-1.5">
          <div className="text-xs font-medium text-muted">{KIND_LABEL[k]}</div>
          {c.items
            .filter((i) => i.kind === k)
            .map((i, n) => (
              <div key={n} className="rounded-xl border border-line bg-card p-3 text-sm">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="font-medium">{i.title}</span>
                  {i.threshold !== null && (
                    <span className="num rounded bg-neutral-soft px-1.5 text-xs">
                      {i.threshold_op ?? ""} {i.threshold}x
                      {i.needs_review && <span className="ml-1 text-bad">{tr("待核对")}</span>}
                    </span>
                  )}
                </div>
                <div className="text-[11px] text-muted">{i.applies_to}</div>
                <p className="mt-1 leading-relaxed">{i.summary}</p>
                {i.headroom && (
                  <div className="mt-1 text-xs">
                    {tr("现在")} {i.headroom.metric_en} <span className="num">{i.headroom.value.toFixed(2)}x</span>{tr("（")}{i.headroom.period}{tr("）")}
                    {i.headroom.headroom !== null && (
                      <span className={`ml-1.5 font-medium ${i.headroom.headroom < 0.15 ? "text-bad" : "text-good"}`}>
                        {tr("余量")} {pct(i.headroom.headroom, 0)}
                      </span>
                    )}
                    <div className="text-[11px] text-muted">{i.headroom.note}</div>
                  </div>
                )}
                <Sources citations={i.citations} />
              </div>
            ))}
        </div>
      ))}
      {ex?.done && <div className="text-[11px] text-muted">{tr("LLM 抽取，阈值是合同原文数字，待核对；")}{ex.covenants?.note ?? ""}</div>}
    </div>
  );
}

function Recovery({ d }: { d: CreditPage }) {
  const tr = useTranslation();
  const r = d.recovery!;
  if (r.unavailable_reason) return <div className="text-sm text-muted">{tr("暂无：")}{tr(r.unavailable_reason)}</div>;
  const classes = (r.base ?? r.bear)?.classes ?? [];
  const rows = Object.keys(r.base?.by_class ?? {}).map((k) => ({
    k,
    label: classes.find((c) => c.class === k)?.label ?? k,
    claim: classes.find((c) => c.class === k)?.claim ?? null,
    base: r.base?.by_class[k] ?? null,
    bear: r.bear?.by_class[k] ?? null,
  }));
  const bar = (v: number | null) => (
    <div className="flex items-center gap-2">
      <div className="relative h-2 w-24 rounded bg-neutral-soft">
        {v !== null && <div className="absolute h-2 rounded bg-good" style={{ width: `${Math.min(1, v) * 100}%` }} />}
      </div>
      <span className="num">{pct(v, 0)}</span>
    </div>
  );
  return (
    <div className="space-y-3">
      {r.what && <What label={tr("回收率是什么")} text={r.what} />}
      <div className="overflow-x-auto rounded-xl border border-line bg-card">
        <table className="w-full text-xs">
          <thead className="text-muted">
            <tr className="border-b border-line text-left">
              <th className="px-3 py-1.5 font-normal">{tr("受偿顺序（从上往下）")}</th>
              <th className="px-3 py-1.5 text-right font-normal">Claim</th>
              <th className="px-3 py-1.5 font-normal">{tr("正常情景回收率")}</th>
              <th className="px-3 py-1.5 font-normal">{tr("悲观情景回收率")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((x) => (
              <tr key={x.k} className="border-b border-line/60 last:border-0">
                <td className="px-3 py-1.5">{tr(x.label)}</td>
                <td className="num px-3 py-1.5 text-right">{usdB(x.claim)}</td>
                <td className="px-3 py-1.5">{bar(x.base)}</td>
                <td className="px-3 py-1.5">{bar(x.bear)}</td>
              </tr>
            ))}
            <tr>
              <td className="px-3 py-1.5">{tr("Equity（剩余价值）")}</td>
              <td />
              <td className="num px-3 py-1.5">{usdB(r.base?.equity_residual)}</td>
              <td className="num px-3 py-1.5">{usdB(r.bear?.equity_residual)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <Points items={r.points ?? []} />
      {r.notes && r.notes.length > 0 && <div className="text-[11px] text-muted">{r.notes.join("；")}</div>}
    </div>
  );
}

function StockVsBond({ d }: { d: CreditPage }) {
  const tr = useTranslation();
  const s = d.stock_vs_bond!;
  if (s.unavailable_reason) return <div className="text-sm text-muted">{tr("暂无：")}{tr(s.unavailable_reason)}</div>;
  const ret = (v: number) => <span className={v >= 0 ? "text-up" : "text-down"}>{`${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%`}</span>;
  return (
    <div className="space-y-1.5">
      <div className="overflow-x-auto rounded-xl border border-line bg-card">
        <table className="w-full text-xs">
          <thead className="text-muted">
            <tr className="border-b border-line text-left">
              <th className="px-3 py-1.5 font-normal">{tr("1 年回报")}</th>
              {s.scenarios.map((x) => (
                <th key={x.key} className="px-3 py-1.5 text-right font-normal">
                  {tr(x.label)}{tr("（")}{pct(x.probability, 0)}{tr("）")}{x.default && <span className="ml-0.5 text-bad">{tr("违约")}</span>}
                </th>
              ))}
              <th className="px-3 py-1.5 text-right font-normal">{tr("期望")}</th>
              <th className="px-3 py-1.5 text-right font-normal">{tr("最大亏损")}</th>
            </tr>
          </thead>
          <tbody>
            {s.rows.map((r) => (
              <tr key={r.key} className="border-b border-line/60 last:border-0">
                <td className="px-3 py-1.5">{tr(r.label)}</td>
                {s.scenarios.map((x) => (
                  <td key={x.key} className="num px-3 py-1.5 text-right">
                    {ret(r.returns[x.key])}
                  </td>
                ))}
                <td className="num px-3 py-1.5 text-right font-medium">{ret(r.expected)}</td>
                <td className="num px-3 py-1.5 text-right">{ret(r.max_loss)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-muted">
        {s.default_trigger?.bear_default && <li>{tr("Bear 按违约算：")}{s.default_trigger.reasons.join("；")}</li>}
        {s.assumptions.map((a) => (
          <li key={a}>{a}</li>
        ))}
      </ul>
    </div>
  );
}

const LEVEL_CLS = { 低: "bg-good-soft text-good", 中: "bg-neutral-soft text-ink", 高: "bg-bad-soft text-bad" };
const LEVEL_BORDER = { 低: "border-l-good", 中: "border-l-neutral", 高: "border-l-bad" };

function Summary({ d }: { d: CreditPage }) {
  const tr = useTranslation();
  const s = d.summary!;
  return (
    <div className={`rounded-xl border border-l-4 border-line bg-card p-4 ${s.level ? LEVEL_BORDER[s.level] : ""}`}>
      <div className="flex flex-wrap items-center gap-2">
        {s.level && <span className={`rounded px-2 py-0.5 text-sm font-semibold ${LEVEL_CLS[s.level]}`}>{tr("违约风险")}{s.level}</span>}
        <span className="text-base font-semibold">{tr(s.level ? s.headline.replace(/^违约风险[低中高]：/, "") : s.headline)}</span>
      </div>
      <Points items={s.points} className="mt-3" />
    </div>
  );
}

const STANCE_BORDER = { bond: "border-l-good", stock: "border-l-up", mixed: "border-l-neutral", neither: "border-l-down" };

function InvestSummary({ d }: { d: CreditPage }) {
  const tr = useTranslation();
  const s = d.invest_summary!;
  return (
    <div className="space-y-3">
      <div className={`rounded-xl border border-l-4 border-line bg-card p-4 ${s.stance ? STANCE_BORDER[s.stance] : ""}`}>
        <div className="text-xs text-muted">{tr("结论")}</div>
        <div className="mt-0.5 text-base font-semibold">{s.headline}</div>
        <Points items={s.points} className="mt-3" />
      </div>
    </div>
  );
}

export default function CreditTab({ ticker }: { ticker: string }) {
  const tr = useTranslation();
  const [state, setState] = useState<{ ticker: string; data: CreditPage | null; error: string | null }>({ ticker: "", data: null, error: null });
  const [ex, setEx] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null });
  const { ensure: ensureAi } = useAi();
  const load = useCallback(() => {
    fetchCredit(ticker)
      .then((data) => setState({ ticker, data, error: null }))
      .catch((e: Error) => setState({ ticker, data: null, error: e.message }));
  }, [ticker]);
  useEffect(load, [load]);

  if (state.ticker !== ticker) return <div className="text-sm text-muted">{tr("加载中…")}</div>;
  if (state.error || !state.data) {
    return <div className="rounded-lg border border-dashed border-line p-4 text-sm text-muted">{tr("暂无数据：")}{state.error}</div>;
  }
  const d = state.data;
  if (d.status !== "ok") {
    return (
      <div className="space-y-3">
        <div className="rounded-lg border border-dashed border-line p-4 text-sm text-muted">{d.reason}</div>
      </div>
    );
  }
  const apply = (p: Promise<CreditPage>) => p.then((data) => setState({ ticker, data, error: null }));
  const onSave = (id: number, price: number, date: string) => apply(setBondPrice(ticker, id, price, date));
  const onClear = (id: number) => apply(clearBondPrice(ticker, id));
  const onExtract = () => {
    if (!ensureAi()) return;
    setEx({ busy: true, error: null });
    extractCredit(ticker)
      .then((data) => {
        setState({ ticker, data, error: null });
        setEx({ busy: false, error: null });
      })
      .catch((e: Error) => setEx({ busy: false, error: e.message }));
  };
  const S = d.sections;
  let n = 0;
  const hasBonds = (d.bonds?.rows.length ?? 0) > 0;
  const hasWall = !!d.maturity_wall && !d.maturity_wall.unavailable_reason && d.maturity_wall.bars.some((b) => b.principal);
  const cov = d.covenants;
  const hasCov = !!cov && (cov.items.length > 0 || !!cov.structure || !!cov.revolver);
  return (
    <div className="space-y-8">
      <div className="space-y-1">
        <Terms d={d} />
        {d.as_of && (
          <div className="text-[11px] text-muted">
            {tr("债务清单来自")} {d.as_of.filing.form}{tr("（期末")} {d.as_of.filing.report_date}{tr("）；财务指标")} {d.as_of.latest_period}
          </div>
        )}
      </div>
      <ExtractBar d={d} busy={ex.busy} error={ex.error} onExtract={onExtract} />
      {/* 顺序（用户 2026-12-06）：债务全景 → 回收率 → 评级与利差 → 信用总结 → 买股还是买债 → 债券清单 →（到期墙、条款与保护：有内容才显示）→ 投资总结 */}
      <Section index={++n} title={tr("债务全景")} info={S.overview}>
        <Overview d={d} />
      </Section>
      <Section index={++n} title={tr("回收率")} info={S.recovery}>
        <Recovery d={d} />
      </Section>
      <Section index={++n} title={tr("评级与利差")} info={S.ratings}>
        <Ratings d={d} />
      </Section>
      <Section index={++n} title={tr("信用总结")} info={S.summary}>
        <Summary d={d} />
      </Section>
      <Section index={++n} title={tr("买股还是买债")} info={S.stock_vs_bond}>
        <StockVsBond d={d} />
      </Section>
      {hasBonds && (
        <Section index={++n} title={tr("债券清单")} info={S.bonds}>
          <BondList d={d} onSave={onSave} onClear={onClear} />
        </Section>
      )}
      {hasWall && (
        <Section index={++n} title={tr("到期墙")} info={S.wall}>
          <Wall d={d} />
        </Section>
      )}
      {hasCov && (
        <Section index={++n} title={tr("条款与保护")} info={S.covenants}>
          <Covenants d={d} />
        </Section>
      )}
      <Section index={++n} title={tr("投资总结")} info={S.invest_summary}>
        <InvestSummary d={d} />
      </Section>
    </div>
  );
}
