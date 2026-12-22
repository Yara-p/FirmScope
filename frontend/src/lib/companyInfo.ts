import type { Citation } from "./research";
import type { Benchmark, IndustryContext } from "./industry";
import { getJson } from "./api";
import type { CheckSummary } from "./checks";

// 与 backend/app/analysis/company_info.py 的返回结构一一对应
export type Unit = "USD" | "shares" | "USD/shares" | "ratio" | "x" | "days";
export type Direction = "higher_better" | "lower_better" | "neutral";
export type Inputs = Record<string, unknown>;

export type Cell = {
  /** 估值卡片（period_type = PRICE）没有财年 */
  fiscal_year: number | null;
  /** 估值卡片的口径说明，如“股价 2026-12-03 · TTM 截至 2026-09-30” */
  label?: string;
  period_end: string | null;
  value: number | null;
  unavailable_reason: string | null;
  inputs: Inputs | null;
  /** 阶段 8：XBRL vs FMP 复核摘要（只在财务表单元格上有） */
  check?: CheckSummary | null;
};

export type Change = {
  value: number | null;
  kind: "pct" | "pp" | "x" | "days" | null;
  formula: string | null;
  unavailable_reason: string | null;
};

export type MetricMeta = {
  metric_id: string;
  name: string;
  name_en: string;
  /** 分类：Growth / Profitability / Cash Flow / Liquidity / Leverage …；报表科目为 Income Statement / Cash Flow */
  group: string | null;
  unit: Unit;
  direction: Direction;
  formula: string;
  formula_version: string;
  note: string | null;
  balance: "avg" | "end" | null;
  share_basis: string | null;
  basis: string;
  /** 通俗解释：是什么、上升 / 下降意味着什么 */
  meaning: string | null;
  /** 需要注意什么 */
  caution: string | null;
};

export type Card = MetricMeta & {
  /** FY = 财务指标；PRICE = 估值 / 风险（需要股价，只有最新值） */
  period_type: "FY" | "PRICE";
  current: Cell;
  yoy: Change & { base_fiscal_year: number | null };
  trend: Cell[];
  ttm: (Omit<Cell, "fiscal_year"> & { label: string; fiscal_year: number; fiscal_period: string }) | null;
  benchmark: Benchmark;
  /** 阶段 8：复核摘要（估值卡片没有） */
  check?: CheckSummary | null;
};

export type FinancialRow = MetricMeta & { cells: (Cell & { yoy: Change })[] };

export type FlagStatus = "alert" | "watch" | "ok" | "not_applicable" | "unavailable";

export type Evidence = {
  metric_id: string;
  fiscal_year: number;
  value: number | null;
  unavailable_reason: string | null;
  inputs: Inputs | null;
  period_end: string | null;
};

export type RedFlag = {
  id: string;
  name: string;
  rule: string;
  status: FlagStatus;
  status_label: string;
  summary: string;
  as_of_fiscal_year: number | null;
  evidence: Evidence[];
  source: "sec_xbrl" | "text_extraction";
  citations: Citation[];
};

export type SourceFiling = {
  accession_number: string;
  form: string | null;
  filing_date: string | null;
  url: string;
};

export type PriceInfo = { close: number; day: string; source: string; url: string; fetched_at: string; stale: boolean };

export type CompanyInfo = {
  company: {
    ticker: string;
    name: string;
    cik: string;
    sic: string | null;
    sic_description: string | null;
    fiscal_year_end: string | null;
    exchange: string | null;
    latest_filing: {
      form: string;
      filing_date: string;
      report_date: string | null;
      accession_number: string;
      url: string;
    } | null;
  };
  unsupported: { label: string; reason: string } | null;
  latest_fiscal_year: number | null;
  cards: Card[];
  financials: { period_type: "FY"; years: number[]; rows: FinancialRow[] } | null;
  red_flags: RedFlag[];
  sources: Record<string, SourceFiling>;
  benchmark_note: string;
  industry: IndustryContext | null;
  price: PriceInfo | null;
  names: Record<string, string>;
};

export const fetchCompanyInfo = (ticker: string) =>
  getJson<CompanyInfo>(`/company/${encodeURIComponent(ticker)}/info`);
