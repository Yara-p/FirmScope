import { getJson } from "./api";
import type { Citation } from "./research";
import type { SectionInfo } from "./valuation";

export type { Citation };

// 债券与信用 tab（阶段 7）的数据类型，对应后端 app/analysis/credit_page.py

export type CreditUnit = "USD" | "x" | "ratio" | "years" | "score";
export type Tone = "good" | "neutral" | "bad";


export type CreditCard = {
  metric_id: string;
  name_en: string;
  value: number | null;
  unit: CreditUnit;
  period: string | null;
  unavailable_reason: string | null;
  formula: string;
  history: { label: string; value: number | null }[];
  note: string | null;
  band: { tone: Tone; label: string; means: string } | null;
  explain: { what?: string; high?: string; low?: string };
};

export type BondAnalysis = {
  matured?: boolean;
  price?: number;
  price_date?: string | null;
  assumed_par?: boolean;
  years?: number;
  ytm?: number;
  modified_duration?: number;
  rate_up?: number;
  rate_down?: number;
  spread_up?: number;
  spread?: number | null;
  maturity_estimated?: boolean;
};

export type BondRow = {
  id: number;
  key: string;
  name: string;
  issuer: string | null;
  coupon: number | null;
  coupon_max: number | null;
  maturity_year: number | null;
  maturity_year_max: number | null;
  maturity_date: string | null;
  principal: number | null;
  currency: string | null;
  seniority: string;
  class: string;
  class_label: string;
  rate_type: string | null;
  source: "xbrl" | "table" | "llm";
  needs_review: boolean;
  is_loan: boolean;
  guaranteed_by: string | null;
  citations: Citation[];
  analysis: BondAnalysis | null;
  manual_price: { price: number; date: string; note: string } | null;
  bear_recovery: number | null | undefined;
};

export type Portfolio = {
  as_of: string;
  fair_value: number | null;
  principal: number | null;
  wac: number | null;
  wam: number | null;
  price: number | null;
  yield: number | null;
  spread: number | null;
  treasury: { value: number; as_of: string; column: string } | null;
  unavailable_reason: string | null;
  terms: Record<string, { name: string; text: string }>;
  reading: Point[];
};

export type Point = { text: string; why: string };

export type Liquidity = {
  cash: number | null;
  cash_period: string | null;
  revolver_available: number | null;
  available: number | null;
  horizon_years: number;
  due_within_horizon: number | null;
  coverage: number | null;
  shortfall: boolean | null;
  note: string | null;
};

export type Flag = { id: string; title: string; status: "警示" | "关注" | "正常" | "暂无"; detail: string };

export type WaterfallScenario = {
  enterprise_value: number;
  distributable: number;
  classes: { class: string; label: string; claim: number; recovered: number; recovery: number | null }[];
  equity_residual: number;
  ebitda_haircut: number;
  multiple_haircut: number;
  multiple: number;
};

export type CreditPage = {
  ticker: string;
  status: "ok" | "no_debt" | "unsupported";
  reason?: string;
  terms: { key: string; name: string; short: string }[];
  sections: Record<string, SectionInfo>;
  as_of?: { filing: { form: string; filing_date: string; report_date: string; url: string | null }; latest_period: string | null };
  liquidity?: Liquidity;
  extraction?: {
    debt_terms: { status: string; updated_at: string | null; error: string | null; note: string | null } | null;
    covenants: { status: string; updated_at: string | null; error: string | null; note: string | null } | null;
    done: boolean;
  };
  overview?: {
    groups: { key: string; title: string; cards: CreditCard[] }[];
    portfolio: Portfolio;
    list_total: number | null;
    total_debt: number | null;
    net_debt: number | null;
    summary: { headline: string; points: Point[] };
  };
  bonds?: {
    rows: BondRow[];
    reconciliation: { list_total: number; xbrl_total_debt: number | null; table_total: number | null; diff_vs_xbrl?: number; diff_vs_table_total?: number } | null;
    sources: string[];
    as_of: string;
    stale_note: string | null;
    scale_note: string | null;
  };
  maturity_wall?: {
    bars: { key: string; label: string; principal: number | null }[];
    fcf: number | null;
    fcf_period: string | null;
    fcf_note: string;
    available: number | null;
    what: string | null;
    points: Point[];
    unavailable_reason: string | null;
  };
  ratings?: {
    actual: { agency: string; rating: string; sp: string | null; outlook: string | null; scope: string; as_of: string | null; source: string; citations: Citation[]; vs_implied: number | null }[];
    implied: {
      coverage: number | null;
      period: string | null;
      rating: string | null;
      spread: number | null;
      table: string | null;
      unavailable_reason: string | null;
      stale_note?: string;
      boundary: { below: number; next: string } | null;
      rows?: { low: number; high: number; rating: string; spread: number; current: boolean }[];
      source?: { label: string; url: string };
    };
    spreads: {
      bucket: string | null;
      bucket_basis?: string;
      index: { series: string; rating: string; latest: number | null; latest_date: string | null; url: string; points: { date: string; value: number }[] } | null;
      company: { date: string; price: number; yield: number; spread: number }[];
      unavailable_reason: string | null;
      divergence: { status: string; text: string } | null;
    };
    points: Point[];
  };
  covenants?: {
    items: {
      kind: string;
      title: string;
      summary: string;
      applies_to: string;
      threshold: number | null;
      threshold_op: string | null;
      needs_review: boolean;
      citations: Citation[];
      headroom: { metric_en: string; value: number; period: string; headroom: number | null; note: string } | null;
    }[];
    revolver: { text: string; citations: Citation[] } | null;
    structure: { text: string; citations: Citation[] } | null;
  };
  recovery?: {
    ebitda: number | null;
    ebitda_period: string | null;
    multiple: { value: number; industry: string; source_label: string } | null;
    base: (WaterfallScenario & { by_class: Record<string, number | null> }) | null;
    bear: (WaterfallScenario & { by_class: Record<string, number | null> }) | null;
    unavailable_reason: string | null;
    notes?: string[];
    what?: string;
    points?: Point[];
    assumptions: Record<string, number | boolean | string>;
  };
  stock_vs_bond?: {
    scenarios: { key: "bear" | "base" | "bull"; label: string; probability: number; default: boolean }[];
    rows: { key: string; label: string; returns: Record<"bear" | "base" | "bull", number>; expected: number; max_loss: number }[];
    unavailable_reason: string | null;
    default_trigger: { bear_default: boolean; reasons: string[] } | null;
    assumptions: string[];
  };
  red_flags?: Flag[];
  summary?: { level: "低" | "中" | "高" | null; headline: string; points: Point[] };
  invest_summary?: {
    headline: string | null;
    stance: "bond" | "stock" | "mixed" | "neither" | null;
    points: Point[];
  };
};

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

export const fetchCredit = (t: string) => getJson<CreditPage>(`/company/${t}/credit`);
export const extractCredit = (t: string) => send<CreditPage>("POST", `/company/${t}/credit/extract`);
export const setBondPrice = (t: string, id: number, price: number, price_date: string, note = "") =>
  send<CreditPage>("PUT", `/company/${t}/credit/bonds/${id}/price`, { price, price_date, note });
export const clearBondPrice = (t: string, id: number) => send<CreditPage>("DELETE", `/company/${t}/credit/bonds/${id}/price`);

export function fmtCredit(v: number | null | undefined, unit: CreditUnit): string {
  if (v === null || v === undefined) return "—";
  switch (unit) {
    case "USD": {
      const a = Math.abs(v);
      const s = a >= 1e9 ? `$${(a / 1e9).toFixed(2)}B` : `$${(a / 1e6).toFixed(0)}M`;
      return (v < 0 ? "−" : "") + s;
    }
    case "x":
      return `${v.toFixed(1)}x`;
    case "ratio":
      return `${(v * 100).toFixed(1)}%`;
    case "years":
      return `${v.toFixed(1)} 年`;
    case "score":
      return v.toFixed(2);
  }
}

export const pct = (v: number | null | undefined, d = 1) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(d)}%`);
export const usdB = (v: number | null | undefined) => fmtCredit(v ?? null, "USD");
export const TONE_CLS: Record<Tone, string> = { good: "text-good", neutral: "text-muted", bad: "text-bad" };
export const SENIORITY_LABEL: Record<string, string> = {
  secured: "Secured",
  senior_unsecured: "Senior Unsecured",
  subordinated: "Subordinated",
  unknown: "未抽取",
};
export const KIND_LABEL: Record<string, string> = {
  maintenance: "维持型契约",
  incurrence: "发生型契约",
  change_of_control: "控制权变更回售",
  call: "赎回条款",
  structural_subordination: "结构性次级",
  security: "抵押担保",
  other: "其他",
};
