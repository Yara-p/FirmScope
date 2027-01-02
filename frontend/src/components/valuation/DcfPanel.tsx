import {Term} from "../MetricInfo";
import { useTranslation } from "../../i18n/language";
import { useState } from "react";
import { formatMoney, upDown } from "../../lib/format";
import { pct, usd, type DcfData, type DcfDistribution, type ParamKey, type Params, type ScenarioKey, type TornadoRow } from "../../lib/valuation";

// 3 DCF Scenario Analysis：Bear / Base / Bull 切换，每个情景写明假设怎么来的和前提条件；假设可编辑（保存到后端）。
// 2026-12-15：三个情景的参数 = 每个假设的最低 / 最可能 / 最高，蒙特卡洛给 P10 / P50 / P90；龙卷风图看哪个假设最关键。

const KEYS: ScenarioKey[] = ["bear", "base", "bull"];
const PARAM_LABEL: Partial<Record<ParamKey, string>> = {
  growth: "Revenue Growth（第 1–5 年）",
  fcf_margin: "FCF Margin",
  wacc: "WACC",
  terminal_growth: "Terminal Growth",
};
const TORNADO_LABEL: Record<TornadoRow["param"], string> = {
  growth: "Revenue Growth",
  fcf_margin: "FCF Margin",
  wacc: "WACC",
  terminal_growth: "Terminal Growth",
};

/** 模拟分布直方图：P10–P90 区间着色，竖线 = 中位数 / 股价 */
export function Histogram({ dist, price }: { dist: DcfDistribution; price: number | null }) {
  const tr = useTranslation();
  const h = dist.histogram;
  if (!h || dist.p10 === undefined || dist.p50 === undefined || dist.p90 === undefined) return null;
  const lo = h.edges[0];
  const hi = h.edges[h.edges.length - 1];
  const span = hi - lo || 1;
  const pos = (v: number) => `${Math.min(100, Math.max(0, ((v - lo) / span) * 100))}%`;
  const peak = Math.max(...h.counts, 1);
  const priceOut = price !== null && (price < lo || price > hi);
  return (
    <div>
      <div className="relative h-28">
        <div className="absolute inset-0 flex items-end gap-px">
          {h.counts.map((c, i) => {
            const mid = (h.edges[i] + h.edges[i + 1]) / 2;
            const inBand = mid >= dist.p10! && mid <= dist.p90!;
            return (
              <div
                key={i}
                className={`flex-1 rounded-t-sm ${inBand ? "bg-good/60" : "bg-neutral/25"}`}
                style={{ height: `${(c / peak) * 100}%` }}
                title={`${usd(h.edges[i])} – ${usd(h.edges[i + 1])}：${((c / (dist.n_valid || 1)) * 100).toFixed(1)}%`}
              />
            );
          })}
        </div>
        <div className="absolute inset-y-0 w-0.5 bg-good" style={{ left: pos(dist.p50) }} title={`P50 ${usd(dist.p50)}`} />
        {price !== null && !priceOut && (
          <div className="absolute inset-y-0 w-0.5 bg-down/80" style={{ left: pos(price) }} title={tr(`股价 ${usd(price)}`)} />
        )}
      </div>
      <div className="num relative mt-1 h-4 border-t border-line text-[10px] text-muted">
        {[
          ["P10", dist.p10],
          ["P50", dist.p50],
          ["P90", dist.p90],
        ].map(([k, v]) => (
          <span key={k as string} className="absolute -translate-x-1/2 whitespace-nowrap" style={{ left: pos(v as number) }}>
            {k} {usd(v as number)}
          </span>
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
        <span>
          <span className="mr-1 inline-block h-2.5 w-3 rounded-sm bg-good/60 align-middle" />
          {tr("中间 80%（P10–P90）")}
        </span>
        <span>
          <span className="mr-1 inline-block h-3 w-0.5 bg-good align-middle" />
          {tr("中位数")}
        </span>
        {price !== null && (
          <span>
            <span className="mr-1 inline-block h-3 w-0.5 bg-down/80 align-middle" />
            {tr("股价")} {usd(price)}
            {tr(priceOut && (price < lo ? "（低于所有模拟结果，图外）" : "（高于所有模拟结果，图外）"))}
          </span>
        )}
      </div>
    </div>
  );
}

/** 龙卷风图：一次只把一个假设从最低换到最高，每股价值的变动范围；条越长越关键 */
export function Tornado({ rows, base, price }: { rows: TornadoRow[]; base: number | null; price: number | null }) {
  const tr = useTranslation();
  if (rows.length === 0) return null;
  const vals = rows.flatMap((r) => [r.value_at_low, r.value_at_high]);
  if (base !== null) vals.push(base);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const span = hi - lo || 1;
  const pos = (v: number) => ((v - lo) / span) * 100;
  return (
    <div className="space-y-1.5">
      {rows.map((r) => {
        const a = Math.min(r.value_at_low, r.value_at_high);
        const b = Math.max(r.value_at_low, r.value_at_high);
        return (
          <div key={r.param} className="grid grid-cols-[7.5rem_1fr] items-center gap-2 sm:grid-cols-[9rem_1fr_9rem]" title={r.note ?? undefined}>
            <div className="text-xs leading-tight">
              <Term id={r.param==="terminal_growth"?"terminal":r.param} label={tr(TORNADO_LABEL[r.param])}/>
              <div className="num text-[10px] text-muted">{`${pct(r.low_input, 1)} → ${pct(r.high_input, 1)}`}</div>
            </div>
            <div className="relative h-5">
              {base !== null && <div className="absolute inset-y-0 w-px bg-ink/40" style={{ left: `${pos(base)}%` }} />}
              {price !== null && price >= lo && price <= hi && (
                <div className="absolute inset-y-0 w-0.5 bg-down/70" style={{ left: `${pos(price)}%` }} />
              )}
              <div className="absolute top-1/2 h-3 -translate-y-1/2 rounded bg-good/50 ring-1 ring-good/50" style={{ left: `${pos(a)}%`, width: `${Math.max(pos(b) - pos(a), 0.5)}%` }} />
            </div>
            <div className="num col-span-2 text-[11px] text-muted sm:col-span-1">
              {usd(a)} – {usd(b)}
              {r.note && " *"}
            </div>
          </div>
        );
      })}
      <div className="text-[11px] text-muted">
        {tr("其余假设用 Base；灰线 = Base")} {usd(base)}
        {tr(price !== null && price >= lo && price <= hi && "，红线 = 股价")}
        {rows.some((r) => r.note) && `；* ${rows.find((r) => r.note)?.note}`}
      </div>
    </div>
  );
}

function Upside({ v }: { v: number | null }) {
  if (v === null) return null;
  const ud = upDown(v);
  return (
    <span className={`num text-sm font-medium ${ud.cls}`}>
      {ud.arrow}
      {Math.abs(v * 100).toFixed(1)}%
    </span>
  );
}

/** DCF 详细说明（用户 2026-12-06）：DCF 是什么 → 三个情景什么意思、怎么来的 → 概率加权是什么、怎么算、怎么看 */
function Guide({ g }: { g: NonNullable<DcfData["guide"]> }) {
  const tr = useTranslation();
  return (
    <div className="space-y-3 rounded-xl border border-line bg-card p-3 text-xs leading-relaxed">
      <div>
        <div className="mb-0.5 text-sm font-medium">{tr("DCF 是什么")}</div>
        <p className="text-ink/80">{g.what}</p>
      </div>
      <div>
        <div className="mb-0.5 text-sm font-medium">{tr("假设范围怎么来的")}</div>
        <p className="mb-1 text-ink/80">{tr("每个关键假设给一个范围：Bear = 最低、Base = 最可能、Bull = 最高。")}</p>
        <ol className="list-decimal space-y-0.5 pl-5 text-ink/80">
          {g.sources.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ol>
      </div>
      <div className="grid gap-2 md:grid-cols-3">
        {g.scenarios.map((s) => (
          <div key={s.key} className={`rounded-lg border-t-2 bg-neutral-soft/50 p-2 ${s.key === "bear" ? "border-t-down" : s.key === "bull" ? "border-t-up" : "border-t-neutral"}`}>
            <div className="flex items-baseline justify-between gap-2">
              <span className="font-medium">{tr(s.label)}</span>
              <span className="num text-muted">
                {usd(s.per_share)}
              </span>
            </div>
            <p className="mt-0.5">{s.meaning}</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-ink/70">
              {s.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
            {s.premise && <p className="mt-1 text-ink/70">{tr("前提：")}{s.premise}</p>}
          </div>
        ))}
      </div>
      <div className="space-y-1 rounded-lg bg-good-soft/30 p-2">
        <div className="text-sm font-medium">{tr("模拟分布是什么")}</div>
        <p>{g.distribution.what}</p>
        {g.distribution.how && (
          <p>
            <span className="font-medium">{tr("怎么算：")}</span>
            {g.distribution.how}
          </p>
        )}
        <p className="text-muted">{g.distribution.caveat}</p>
        {g.distribution.read.length > 0 && (
          <div>
            <span className="font-medium">{tr("怎么看：")}</span>
            <ol className="mt-0.5 list-decimal space-y-0.5 pl-5">
              {g.distribution.read.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ol>
          </div>
        )}
      </div>
    </div>
  );
}

export default function DcfPanel({
  d,
  onSave,
  onReset,
}: {
  d: DcfData;
  onSave: (s: Partial<Record<ScenarioKey, Partial<Params>>>, deductSbc?: boolean) => Promise<void>;
  onReset: () => Promise<void>;
}) {
  const tr = useTranslation();
  const [tab, setTab] = useState<ScenarioKey>("base");
  const [draft, setDraft] = useState<Partial<Record<ParamKey, string>>>({});
  const [busy, setBusy] = useState(false);
  const [showSrc, setShowSrc] = useState(false);
  const [showRows, setShowRows] = useState(false);
  const sc = d.scenarios[tab];
  const src = d.sources;
  const w = src.wacc.inputs;
  const dist = d.distribution;
  const cons = src.growth.consensus;

  const save = async () => {
    const params: Partial<Params> = {};
    for (const [k, v] of Object.entries(draft)) {
      if (v !== undefined && v !== "") params[k as ParamKey] = Number(v) / 100;
    }
    setBusy(true);
    await onSave({ [tab]: { ...overriddenParams(), ...params } }).finally(() => setBusy(false));
    setDraft({});
  };
  /** 保留本情景已有的覆盖项（PUT 会整体替换该情景的覆盖） */
  const overriddenParams = () => {
    const out: Partial<Params> = {};
    for (const k of d.overridden[tab]) out[k as ParamKey] = sc.params[k as ParamKey];
    return out;
  };

  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-4">
        {KEYS.map((k) => {
          const s = d.scenarios[k];
          return (
            <button
              key={k}
              type="button"
              onClick={() => {
                setTab(k);
                setDraft({});
              }}
              className={`rounded-xl border p-3 text-left ${tab === k ? "border-good bg-good-soft/40" : "border-line bg-card hover:border-good"}`}
            >
              <div className="text-xs text-muted">{tr(s.label)}</div>
              {s.per_share === null ? (
                <div className="text-xs text-muted">{tr("暂无：")}{tr(s.unavailable_reason)}</div>
              ) : (
                <div className="flex items-baseline gap-2">
                  <span className="num text-xl font-bold">{usd(s.per_share)}</span>
                  <Upside v={s.upside} />
                </div>
              )}
            </button>
          );
        })}
        <div className="rounded-xl border border-good/40 bg-card p-3">
          <div className="text-xs text-muted">{tr("模拟中位数 P50")}</div>
          {dist.p50 === undefined ? (
            <div className="text-xs text-muted">{tr("暂无：")}{tr(dist.unavailable_reason)}</div>
          ) : (
            <>
              <div className="flex items-baseline gap-2">
                <span className="num text-xl font-bold">{usd(dist.p50)}</span>
                <Upside v={dist.p50_upside ?? null} />
              </div>
              <div className="num text-[10px] text-muted">
                80%：{usd(dist.p10)} – {usd(dist.p90)}
              </div>
            </>
          )}
        </div>
      </div>
      <div className="text-[11px] text-muted">{tr("Bear / Bull = 所有假设同时取最差 / 最好的极端组合，只作边界")}</div>

      {dist.p50 !== undefined && (
        <div className="grid gap-3 lg:grid-cols-2">
          <div className="rounded-xl border border-line bg-card p-3">
            <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
              <span className="text-sm font-medium">{tr("模拟分布")}</span>
              {dist.price_share_above !== null && dist.price_share_above !== undefined && (
                <span className="text-xs">
                  <span className="num font-medium">{pct(dist.price_share_above, 0)}</span> {tr("的模拟价值高于股价")} {usd(d.price)}
                </span>
              )}
            </div>
            <Histogram dist={dist} price={d.price} />
            <div className="mt-1 text-[10px] text-muted">{(dist.n_valid ?? 0).toLocaleString()} {tr("次模拟；假设范围内的模型比例，不是股价涨跌概率")}</div>
          </div>
          <div className="rounded-xl border border-line bg-card p-3">
            <div className="mb-2 text-sm font-medium">{tr("哪个假设最关键")}</div>
            <Tornado rows={d.tornado} base={d.scenarios.base.per_share} price={d.price} />
          </div>
        </div>
      )}

      {d.guide && <Guide g={d.guide} />}

      {!d.guide && sc.explain && (
        <div className="grid gap-3 rounded-xl border border-line bg-card p-3 text-xs sm:grid-cols-2">
          <div>
            <div className="mb-0.5 font-medium">{tr(sc.label)} {tr("情景的假设")}</div>
            <ul className="list-disc space-y-0.5 pl-4 leading-relaxed text-ink/80">
              {sc.explain.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          </div>
          <div>
            <div className="mb-0.5 font-medium">{tr("前提条件：什么情况下会这样")}</div>
            <p className="leading-relaxed text-ink/80">{sc.explain.premise}</p>
          </div>
        </div>
      )}

      <div className="rounded-xl border border-line bg-card p-3">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-medium">
            {tr(sc.label)} {tr("参数（可修改）")}
            <span className="ml-1 font-normal text-muted">{tr(tab === "base" ? "= 每个假设最可能的值" : tab === "bear" ? "= 模拟范围的最差一端" : "= 模拟范围的最好一端")}</span>
          </span>
          <label className="flex items-center gap-1 text-muted">
            <input type="checkbox" checked={d.deduct_sbc} disabled={busy} onChange={(e) => onSave({}, e.target.checked)} />
            {tr("FCF 扣 SBC")}
          </label>
        </div>
        <table className="w-full text-sm">
          <tbody>
            {(Object.keys(PARAM_LABEL) as ParamKey[]).map((k) => {
              const v = sc.params[k];
              const def = d.defaults[tab][k];
              const changed = d.overridden[tab].includes(k);
              return (
                <tr key={k} className="border-b border-line last:border-0">
                  <td className="py-1.5 pr-2">{PARAM_LABEL[k]}</td>
                  <td className="py-1.5 text-right">
                    <span className="inline-flex items-center gap-0.5">
                      <input
                        type="number"
                        step="0.1"
                        value={draft[k] ?? (v === null ? "" : +(v * 100).toFixed(2))}
                        onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}
                        className={`num w-20 rounded border px-1 py-0.5 text-right ${changed ? "border-good" : "border-line"}`}
                      />
                      <span className="text-muted">%</span>
                    </span>
                  </td>
                  <td className="num w-28 py-1.5 pl-2 text-right text-[11px] text-muted">{tr(changed ? `默认 ${pct(def)}` : "默认")}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <div className="mt-2 flex flex-wrap gap-2 text-xs">
          <button type="button" disabled={busy || Object.keys(draft).length === 0} onClick={save} className="rounded bg-good px-3 py-1 text-white disabled:opacity-40">
            {tr("保存假设")}
          </button>
          <button type="button" disabled={busy} onClick={() => onReset()} className="rounded border border-line px-3 py-1">
            {tr("全部恢复默认")}
          </button>
          <button type="button" onClick={() => setShowSrc(!showSrc)} className="ml-auto text-muted hover:text-good">
            {tr(showSrc ? "收起假设来源" : "假设来源")}
          </button>
          {sc.rows && (
            <button type="button" onClick={() => setShowRows(!showRows)} className="text-muted hover:text-good">
              {tr(showRows ? "收起逐年" : "逐年现金流")}
            </button>
          )}
        </div>

        {showSrc && (
          <ul className="mt-3 space-y-1.5 border-t border-line pt-2 text-[11px] text-muted">
            <li>
              <b className="text-ink">{tr("Growth")}</b>{tr("：")}{src.growth.rule}{tr("；")}
              {cons.growth ? (
                <>
                  {tr("一致预期")} {pct(cons.growth.base)}{tr("（")}{pct(cons.growth.bear)} – {pct(cons.growth.bull)}{tr("，")}{cons.used?.analysts ?? "—"} {tr("位分析师，")}{tr(cons.formula)}{tr("；")}
                  <a href={cons.url} target="_blank" rel="noreferrer" className="underline hover:text-good">
                    Alpha Vantage
                  </a>{" "}
                  {cons.fetched_at?.slice(0, 10)}
                  {tr(cons.stale && "，缓存已过期")}）；
                </>
              ) : (
                `一致预期暂无：${cons.unavailable_reason ?? "—"}；`
              )}
              {src.growth.candidates.map((c) => `${c.label} ${pct(c.value)}`).join("；")}
              {tr(src.growth.clamped && `；超出 ${pct(src.growth.clamp[0], 0)} – ${pct(src.growth.clamp[1], 0)} 已截断`)}
              {tr(src.growth.unavailable_reason)}
            </li>
            <li>
              <b className="text-ink">{tr("FCF Margin")}</b>{tr("：")}{src.fcf_margin.rule}{tr("；")}
              {src.fcf_margin.history.map((h) => `FY${h.fiscal_year} ${pct(h.value)}`).join("，")}
              {tr(src.fcf_margin.unavailable_reason)}
            </li>
            <li>
              <b className="text-ink">{tr("WACC")}</b>{tr("：")}{src.wacc.formula ?? src.wacc.unavailable_reason}
              {src.wacc.value !== null && (
                <>
                  {" "}
                  = Rf {pct(w.risk_free?.value, 2)}{tr("（")}{w.risk_free?.label} {w.risk_free?.as_of}）+ Beta {w.beta?.value.toFixed(2)}（Damodaran {w.beta?.industry}）×
                  ERP {pct(w.erp?.value, 2)}{tr("（")}{w.erp?.label} {w.erp?.as_of}）→ Ke {pct(w.cost_of_equity, 2)}；Kd {pct(w.pre_tax_cost_of_debt, 2)}{tr("（信用利差")} {pct(w.credit_spread, 2)}），
                  t {pct(w.marginal_tax_rate, 0)}，D/(D+E) {pct(w.debt_weight, 1)} → <b className="text-ink">{pct(src.wacc.value, 2)}</b>{tr("；")}{src.wacc.rule}
                  {tr(w.industry_wacc && `；对照：Damodaran 行业 Cost of Capital ${pct(w.industry_wacc.value, 2)}`)}
                </>
              )}
            </li>
            <li>
              <b className="text-ink">{tr("Terminal Growth")}</b>{tr("：")}{src.terminal_growth.rule}
            </li>
            <li>
              <b className="text-ink">{tr("起点")}</b>：Revenue {d.base_inputs.revenue ? `${formatMoney(d.base_inputs.revenue.value)}（${d.base_inputs.revenue.label}）` : "—"}；
              Net Debt {d.base_inputs.net_debt ? formatMoney(d.base_inputs.net_debt.value) : "—"}；Shares Outstanding{" "}
              {tr(d.base_inputs.shares_outstanding ? `${(d.base_inputs.shares_outstanding.value / 1e9).toFixed(2)}B（封面 ${d.base_inputs.shares_outstanding.as_of}）` : "—")}
            </li>
            <li>
              <b className="text-ink">{tr("模型")}</b>{tr("：")}{d.model.years} {tr("年，第 1–")}{d.model.high_growth_years} {tr("年用 Growth，之后线性降到 Terminal Growth；")}{tr(d.model.formula)}{tr("；")}{d.model.discounting}{tr("。")}{d.model.note}
            </li>
          </ul>
        )}
        {showRows && sc.rows && (
          <div className="mt-3 overflow-x-auto border-t border-line pt-2">
            <table className="num w-full min-w-[480px] text-right text-[11px]">
              <thead className="text-muted">
                <tr>
                  <th className="text-left font-normal">{tr("Year")}</th>
                  <th className="font-normal">{tr("Growth")}</th>
                  <th className="font-normal">{tr("Revenue")}</th>
                  <th className="font-normal">{tr("FCF")}</th>
                  <th className="font-normal">PV</th>
                </tr>
              </thead>
              <tbody>
                {sc.rows.map((r) => (
                  <tr key={r.year}>
                    <td className="text-left">{r.year}</td>
                    <td>{pct(r.growth)}</td>
                    <td>{formatMoney(r.revenue)}</td>
                    <td>{formatMoney(r.fcf)}</td>
                    <td>{formatMoney(r.pv)}</td>
                  </tr>
                ))}
                <tr className="border-t border-line">
                  <td className="text-left">{tr("Terminal")}</td>
                  <td colSpan={3} />
                  <td>{sc.pv_terminal !== undefined ? formatMoney(sc.pv_terminal) : "—"}</td>
                </tr>
              </tbody>
            </table>
            {sc.terminal_share !== undefined && (
              <div className="mt-1 text-[11px] text-muted">{tr("终值占 EV")} {pct(sc.terminal_share, 0)}</div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
