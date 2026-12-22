import { getJson, postJson } from "./api";

// 与 backend/app/analysis/source_checks.py 对应（阶段 8 数据复核；全部规则判断，不用 LLM）

export type CheckStatus = "ok" | "basis" | "mismatch" | "not_covered" | "unavailable";

export type CheckRow = {
  check_type: "cross_source" | "price" | "internal";
  check_id: string;
  name: string;
  status: CheckStatus;
  status_label: string;
  period_type: string | null;
  fiscal_year: number | null;
  fiscal_period: string | null;
  period_end: string | null;
  period_label: string | null;
  unit: string | null;
  primary_source: string;
  primary_value: number | null;
  compare_source: string | null;
  compare_value: number | null;
  diff: number | null;
  diff_kind: "pct" | "abs" | null;
  tolerance: number | null;
  reason: string | null;
  details: Record<string, unknown> | null;
};

/** 指标卡 / 表格单元上的复核摘要。status 为 null 时不显示图标，note 写进 ⓘ */
export type CheckSummary = {
  status: "ok" | "basis" | "mismatch" | null;
  items: CheckRow[];
  note: string | null;
};

export type Freshness = {
  key: string;
  label: string;
  as_of: string | null;
  status: "ok" | "stale" | "unavailable";
  status_label: string;
  rule: string;
  url: string | null;
  reason: string | null;
  note: string | null;
};

export type ChecksPage = {
  ticker: string;
  checked_at: string | null;
  run_filing: { form: string; filing_date: string; accession_number: string; url: string | null } | null;
  counts: Partial<Record<CheckStatus, number>>;
  stale_count: number;
  coverage: string | null;
  cross_source: CheckRow[];
  price: CheckRow[];
  internal: CheckRow[];
  freshness: Freshness[];
  rules: { tolerance: number; eps_abs_tolerance: number; internal_tolerance: number };
};

export const fetchChecks = (ticker: string) => getJson<ChecksPage>(`/company/${ticker}/checks`);
export const rerunChecks = (ticker: string) => postJson<ChecksPage>(`/company/${ticker}/checks/run`);

export function formatCheckValue(v: number | null, unit: string | null): string {
  if (v === null) return "—";
  if (unit === "USD") return `$${(v / 1e6).toLocaleString("en-US", { maximumFractionDigits: 0 })}M`;
  if (unit === "shares") return `${(v / 1e6).toLocaleString("en-US", { maximumFractionDigits: 0 })}M`;
  if (unit === "USD/shares") return `$${v.toFixed(2)}`;
  return v.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

export function formatDiff(r: Pick<CheckRow, "diff" | "diff_kind">): string {
  if (r.diff === null) return "—";
  if (r.diff_kind === "abs") return `${r.diff >= 0 ? "+" : "−"}$${Math.abs(r.diff).toFixed(2)}`;
  return `${r.diff >= 0 ? "+" : "−"}${(Math.abs(r.diff) * 100).toFixed(2)}%`;
}
