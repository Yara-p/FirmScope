import { getJson } from "./api";
import type { Unit } from "./companyInfo";

// 估值&投资 tab（阶段 6）的数据类型，对应后端 app/analysis/valuation_page.py

export type ValueRes = {
  value: number | null;
  label: string;
  inputs: Record<string, unknown>;
  unavailable_reason: string | null;
  period_end: string | null;
};

export type HistStats = {
  months: number;
  from: string;
  to: string;
  min: number;
  max: number;
  median: number;
  low: number;
  high: number;
  band: [number, number];
};

export type Signal = "cheap" | "fair" | "expensive";
export type HistWindow = {
  stats: HistStats | null;
  percentile: number | null;
  unavailable_reason: string | null;
  signal: { signal: Signal; text: string } | null;
};

export type ValMetric = {
  metric_id: string;
  name_en: string;
  unit: Unit;
  formula: string;
  note: string | null;
  group: string;
  cheap_when: "low" | "high" | null;
  explain: { meaning: string; high: string; low: string; compare?: string } | null;
  reading: Record<"5y" | "3y", { now: string; implies: string } | null>;
  current: ValueRes;
  history: {
    stats: HistStats | null;
    points: { date: string; value: number }[];
    unavailable_reason: string | null;
    percentile: number | null;
    windows: Record<"5y" | "3y", HistWindow>;
  } | null;
  industry: { value: number; source_label: string; industry: string; label: string | null; note: string | null } | null;
  industry_signal: { signal: Signal; diff: number; kind: "pp" | "pct"; text: string } | null;
  benchmark: null | {
    status: "good" | "bad" | "neutral" | null;
    explain: string | null;
    diff: { value: number; kind: "pp" | "pct" } | null;
    refs: { source: string; source_label: string; industry: string | null; value: number | null; note: string }[];
    unavailable_reason: string | null;
  };
};

export type Criterion = {
  metric: string;
  op: string;
  compare: "value" | "industry" | "history";
  threshold: number | null;
  note: string;
};

export type CriterionResult = Criterion & {
  name_en: string;
  unit: Unit;
  status: "pass" | "partial" | "fail" | "na";
  mark: string;
  value: number | null;
  target: number | null;
  text: string | null;
  unavailable_reason: string | null;
  period_label: string | null;
  explain: string | null;
};

export type StrategyRes = {
  key: string;
  name: string;
  name_zh?: string | null;
  description?: string | null;
  theory?: string | null;
  caveat?: string | null;
  view_match?: string | null;
  view_mismatch?: string | null;
  reasoning?: string;
  question: string;
  criteria: Criterion[];
  builtin: boolean;
  customized: boolean;
  results: CriterionResult[];
  verdict: "match" | "partial" | "mismatch" | "na";
  verdict_label: string;
  summary: string;
};

export type ScenarioKey = "bear" | "base" | "bull";
export type ParamKey = "growth" | "fcf_margin" | "wacc" | "terminal_growth" | "probability";
export type Params = Record<ParamKey, number | null>;

export type ScenarioRes = {
  params: Params;
  label: string;
  per_share: number | null;
  upside: number | null;
  enterprise_value?: number;
  equity_value?: number;
  pv_fcf?: number;
  pv_terminal?: number;
  terminal_share?: number;
  rows?: { year: number; growth: number; revenue: number; fcf: number; pv: number }[];
  unavailable_reason: string | null;
  explain?: { assumptions: string[]; premise: string };
};

export type RateRef = { value: number; as_of: string; label: string; detail: string; url: string; stale: boolean };

export type PriceSignal = {
  label: "买入" | "观望" | "卖出" | null;
  unavailable_reason?: string;
  price?: number;
  buy_below?: number;
  sell_above?: number;
  p50?: number;
  p90?: number;
  price_share_above?: number | null;
  zone?: string;
  rule?: string;
  context_range?: { low: number; high: number; n: number; text: string } | null;
};

export type DcfGuide = {
  what: string;
  sources: string[];
  scenarios: { key: ScenarioKey; label: string; per_share: number | null; meaning: string; assumptions: string[]; premise: string | null }[];
  distribution: { what: string; how: string | null; caveat: string; read: string[]; unavailable_reason: string | null };
};

export type DcfDistribution = {
  unavailable_reason: string | null;
  n?: number;
  n_valid?: number;
  seed?: number;
  p10?: number;
  p25?: number;
  p50?: number;
  p75?: number;
  p90?: number;
  mean?: number;
  histogram?: { edges: number[]; counts: number[] };
  price_percentile?: number | null;
  price_share_above?: number | null;
  p50_upside?: number;
};

export type TornadoRow = {
  param: "growth" | "fcf_margin" | "wacc" | "terminal_growth";
  low_input: number;
  high_input: number;
  value_at_low: number;
  value_at_high: number;
  spread: number;
  note: string | null;
};

export type Consensus = {
  growth: Record<ScenarioKey, number> | null;
  unavailable_reason: string | null;
  years?: number;
  url?: string;
  fetched_at?: string;
  stale?: boolean;
  formula?: string;
  used?: { fiscal_year_end: string; analysts: number | null };
};

export type DcfData = {
  guide?: DcfGuide;
  scenarios: Record<ScenarioKey, ScenarioRes>;
  distribution: DcfDistribution;
  tornado: TornadoRow[];
  defaults: Record<ScenarioKey, Params>;
  overridden: Record<ScenarioKey, string[]>;
  deduct_sbc: boolean;
  price: number | null;
  sources: {
    growth: { candidates: { key: string; label: string; value: number }[]; consensus: Consensus; rule: string; clamp: [number, number]; clamped: boolean; unavailable_reason: string | null };
    fcf_margin: { history: { fiscal_year: number; value: number; fcf_margin: number; sbc_to_revenue: number | null }[]; rule: string; unavailable_reason: string | null };
    wacc: {
      value: number | null;
      unavailable_reason: string | null;
      rule: string;
      formula?: string;
      note?: string;
      inputs: {
        risk_free?: RateRef;
        erp?: RateRef;
        beta?: { value: number; industry: string; label: string; file: string; url: string } | null;
        industry_cost_of_debt?: { value: number } | null;
        industry_wacc?: { value: number; industry: string } | null;
        cost_of_equity?: number;
        credit_spread?: number;
        pre_tax_cost_of_debt?: number;
        marginal_tax_rate?: number;
        debt_weight?: number;
      };
    };
    terminal_growth: { rule: string; unavailable_reason: string | null };
  };
  base_inputs: {
    revenue: { value: number; label: string } | null;
    net_debt: { value: number; label: string } | null;
    shares_outstanding: { value: number; as_of: string; url: string } | null;
  };
  model: { years: number; high_growth_years: number; discounting: string; formula: string; note: string };
  implied_growth: {
    value: number | null;
    unavailable_reason: string | null;
    basis: { fcf_margin: number | null; wacc: number | null; terminal_growth: number | null };
    compare: { key: string; name_en: string; value: number | null; label: string | null }[];
    method: string;
    price_at_hist_growth: number | null;
    explain: { meaning: string; compare: string | null; verdict: string | null; tone: Signal | null } | null;
  };
};

export type RangeBar = {
  key: string;
  label: string;
  low: number | null;
  high: number | null;
  mid: number | null;
  mid_label?: string;
  point?: boolean;
  note?: string | null;
  multiples?: { low?: number; high?: number; median?: number; value?: number; unit: string };
  unavailable_reason: string | null;
  how?: string;
  reference?: boolean;
  verdict?: { signal: Signal | "ref"; text: string } | null;
};

export type SectionInfo = { data: string[]; method: string[]; result: string[]; read: string[] };
export type SummaryItem = { text: string; why: string };
export type AiBlock = { headline: string; points: { title: string; tone: "positive" | "negative" | "mixed"; text: string; refs: string[] }[] };
export type AiSummary = { price_day: string | null; generated_at: string | null; model: string | null; rejected: number; valuation: AiBlock; strategies: AiBlock };

export type ThesisItem = {
  id: number;
  text: string;
  metric_id: string;
  op: string;
  threshold: number;
  name_en: string;
  unit: Unit | null;
  price_based: boolean;
  value: number | null;
  period_label: string | null;
  status: "pass" | "fail" | "watch" | "na";
  status_label: string;
  reason: string | null;
  history: { period_end: string; period_label: string; value: number | null; status: string }[];
};

export type ValuationPage = {
  ticker: string;
  name: string;
  unsupported_reason: string | null;
  price: { close: number; day: string; source: string; url: string; stale: boolean } | null;
  shares: { value: number; as_of: string; url: string } | null;
  price_unavailable_reason: string | null;
  industry: { damodaran: string | null; damodaran_reason: string | null };
  metric_groups: { key: string; title: string }[];
  metrics: ValMetric[];
  history_windows: Record<"5y" | "3y", number>;
  history_method: string | null;
  splits: { month: string; ratio: number }[];
  week52: { high: number; low: number; method: string } | null;
  strategies: StrategyRes[];
  dcf: DcfData | null;
  range: {
    price: number | null;
    bars: RangeBar[];
    note: string;
    conclusion: { cheap: number; fair: number; expensive: number; total: number; text: string } | null;
  } | null;
  theses: ThesisItem[];
  summary: {
    conclusion: {
      headline: string;
      stance: "attractive" | "fair" | "mixed" | "stretched";
      reasons: string[];
      signal?: PriceSignal;
    } | null;
    pros: SummaryItem[];
    cons: SummaryItem[];
    divergences: SummaryItem[];
    conditions: SummaryItem[];
  };
  sections: Record<string, SectionInfo>;
  ai_summary: AiSummary | null;
  disclaimer: string;
};

export type MetricOption = { metric_id: string; name_en: string; unit: Unit; group: string | null; price_based: boolean };

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = await res
      .json()
      .then((b: { detail?: unknown }) => (typeof b.detail === "string" ? b.detail : null))
      .catch(() => null);
    throw new Error(detail ?? `${res.status} ${res.statusText}`);
  }
  return (await res.json()) as T;
}

export const fetchValuation = (t: string) => getJson<ValuationPage>(`/company/${t}/valuation`);
export const saveDcf = (t: string, scenarios: Partial<Record<ScenarioKey, Partial<Params>>>, deduct_sbc?: boolean) =>
  send<ValuationPage>("PUT", `/company/${t}/valuation/dcf`, { scenarios, deduct_sbc });
export const resetDcf = (t: string) => send<ValuationPage>("DELETE", `/company/${t}/valuation/dcf`);
export const generateAiSummary = (t: string) => send<ValuationPage>("POST", `/company/${t}/valuation/ai-summary`);

/** 估值低位 / 中位 / 高位（或低估 / 合理 / 高估）的颜色：蓝 = 低位（好），灰 = 中位，橙 = 高位 */
export const SIGNAL_CLS: Record<Signal | "ref", string> = {
  cheap: "bg-good-soft text-good",
  fair: "bg-neutral-soft text-neutral",
  expensive: "bg-bad-soft text-bad",
  ref: "bg-neutral-soft text-muted",
};
export const SIGNAL_LABEL: Record<Signal, string> = { cheap: "低估", fair: "合理", expensive: "高估" };

export const fetchStrategyMeta = () =>
  getJson<{ metrics: MetricOption[]; ops: string[]; compares: string[] }>("/valuation/strategies");
export const createStrategy = (b: { name: string; question: string; criteria: Criterion[] }) =>
  send<{ key: string }>("POST", "/valuation/strategies", b);
export const updateStrategy = (key: string, b: { name: string; question: string; criteria: Criterion[] }) =>
  send<{ key: string }>("PUT", `/valuation/strategies/${key}`, b);
export const deleteStrategy = (key: string) => send<{ ok: boolean }>("DELETE", `/valuation/strategies/${key}`);

export type ThesisBody = { text: string; metric_id: string; op: string; threshold: number };
export const createThesis = (t: string, b: ThesisBody) => send<{ id: number }>("POST", `/company/${t}/theses`, b);
export const updateThesis = (t: string, id: number, b: ThesisBody) => send<{ id: number }>("PUT", `/company/${t}/theses/${id}`, b);
export const deleteThesis = (t: string, id: number) => send<{ ok: boolean }>("DELETE", `/company/${t}/theses/${id}`);

/** 比率类参数在输入框里用百分数显示 */
export const pct = (v: number | null | undefined, d = 1) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
export const usd = (v: number | null | undefined) => (v == null ? "—" : `$${v.toFixed(2)}`);
