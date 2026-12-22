import { getJson } from "./api";
import type { Change, Unit } from "./companyInfo";

// /api/company/{ticker}/research：公司信息 tab 的文本抽取部分（阶段 3）

export type Citation = {
  accession: string;
  form: string;
  filing_date: string;
  fiscal_year: number | null;
  item_key?: string;
  item_label: string;
  paragraph?: number;
  url: string;
  url_fragment?: string;
  value?: string | null;
};

export type Cited = { text: string; detail?: string; citations: Citation[]; citation_missing?: boolean };

export type FilingRef = {
  accession: string;
  form: string;
  filing_date: string;
  report_date: string | null;
  fiscal_year: number | null;
  fiscal_period: string | null;
  url: string;
};

export type Unavailable = { unavailable_reason: string };

export type Profile = {
  filing: FilingRef;
  tagline: Cited;
  products: Cited[];
  services: Cited[];
  revenue_model: Cited[];
  customers: Cited[];
  channels: Cited[];
  moat: Cited[];
  growth_focus: Cited[];
  key_dependencies: Cited[];
  competitors: (Omit<Cited, "text"> & { name: string; area: string })[];
  meta: { model: string; citations_total: number; citations_verified: number };
};

export type XbrlValue = { value: number; period_start: string; period_end: string; concept: string; context: string };
export type Ratio = { value: number | null; formula?: string; unavailable_reason?: string };

export type SegmentItem = {
  name: string;
  member: string;
  source: "sec_xbrl" | "llm";
  revenue: XbrlValue | null;
  revenue_prev: XbrlValue | null;
  share: Ratio;
  yoy: Ratio;
  margin: Ratio;
  operating_income?: XbrlValue;
  history: { period_end: string; value: number }[];
  description:
    | (Cited & { main_offerings: string[]; kind?: "product" | "service" | "mixed" | null; highlights?: string[]; model?: string })
    | null;
  needs_review?: boolean;
};

export type SegmentGroup = {
  axis: string;
  axis_label: string;
  period_end: string | null;
  complete: boolean;
  items: SegmentItem[];
  source: string;
};

export type Segments = { filing: FilingRef; primary?: SegmentGroup; product?: SegmentGroup; geography?: SegmentGroup };

export type RiskEntry = {
  status: string;
  status_label: string;
  method: string;
  heading: string | null;
  category: string | null;
  filing_category: string | null;
  title: string | null;
  importance: "high" | "medium" | "low" | null;
  summary: string | null;
  summary_citations: Citation[];
  /** 概要沿用自哪份申报（10-Q 条目沿用匹配的 10-K 条目概要时才有） */
  summary_from?: FilingRef;
  change: string | null;
  change_citations: Citation[];
  citation_missing: boolean | null;
  paragraphs: [number, number] | null;
  filing: FilingRef | null;
  /** 之后 10-Q 对同一条目的变化（合并列表才有） */
  quarter?: { status: string; status_label: string; change: string | null; filing: FilingRef };
};

export type RiskComparison = {
  filing: FilingRef;
  prior_filing: FilingRef | null;
  counts: Record<string, number>;
  items: RiskEntry[];
  note?: string;
};

export type Risks = {
  annual: RiskComparison;
  quarterly: RiskComparison | null;
  /** 风险因素与变化合并后的列表（用户 2026-12-03） */
  merged: RiskEntry[];
  quarterly_note: string | null;
};

export type MdnaEntry = Cited & {
  seq: number;
  title?: string;
  detail?: string;
  statement?: string;
  horizon?: string;
  /** 预计影响的指标（用户 2026-12-03）；basis = stated 原文明确 / inferred LLM 推断 */
  impacts?: { metric_ref: string; direction: "increase" | "decrease" | "uncertain"; basis: "stated" | "inferred"; note: string; reason?: string }[];
};

export type Strategy = {
  filing: FilingRef;
  priorities: MdnaEntry[];
  outlook: MdnaEntry[];
};

export type Research = {
  status: {
    jobs: { task: string; filing_id: number; status: string; error: string | null }[];
    pause: { paused_until: string; resets_at_text: string | null } | null;
    command: string;
  };
  profile: Profile | Unavailable;
  segments: Segments | Unavailable;
  risks: Risks | Unavailable;
  strategy: Strategy | Unavailable;
  summaries: { financial: FinancialSummary | Unavailable; overall: OverallSummary | Unavailable };
};

/** 占位符 {metric_id} / {metric_id:yoy} / {metric_id:FY2024} 对应的 XBRL 值（数字只来自 metric_values） */
export type SummaryValue = {
  metric_id: string;
  name_en: string;
  unit: Unit;
  fiscal_year: number | null;
} & (
  | { kind: "value"; value: number | null; unavailable_reason: string | null; label?: string | null }
  | { kind: "change"; base_fiscal_year: number; change: Change }
);

export type SummaryRef =
  | { type: "metric"; id: string; fiscal_year: number }
  | { type: "red_flag"; id: string }
  | { type: "profile" | "segment" | "risk" | "strategy"; title?: string; name?: string; citations: Citation[] }
  | { type: "financial_point"; title: string; refs: SummaryRef[] };

export type SummaryPoint = { title: string; text: string; tone?: "positive" | "negative" | "mixed"; refs: SummaryRef[] };

export type GroupSummary = {
  conclusion: string;
  tone: "positive" | "negative" | "mixed" | null;
  reasons: string[];
  refs: SummaryRef[];
};

export type FlagReasoning = { reasoning: string; impact: string };

export type FinancialSummary = {
  fiscal_year: number;
  headline: string;
  points: SummaryPoint[];
  /** 关键财务每个分组的小结（结论 + 理由），键为分组名 */
  groups?: Record<string, GroupSummary>;
  /** 每条红旗的推理，键为红旗 id */
  red_flags?: Record<string, FlagReasoning>;
  price_label?: string | null;
  values: Record<string, SummaryValue>;
  meta: { model: string };
};

export type OverallSummary = {
  fiscal_year: number;
  verdict: "strong" | "neutral" | "weak";
  verdict_label: string;
  verdict_reason: string;
  headline: string;
  strengths: SummaryPoint[];
  concerns: SummaryPoint[];
  watch: SummaryPoint[];
  values: Record<string, SummaryValue>;
  meta: { model: string };
};

export function isUnavailable(x: object): x is Unavailable {
  return "unavailable_reason" in x;
}

export const fetchResearch = (ticker: string) =>
  getJson<Research>(`/company/${encodeURIComponent(ticker)}/research`);
