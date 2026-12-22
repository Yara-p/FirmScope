import { getJson } from "./api";
import type { Direction, PriceInfo, Unit } from "./companyInfo";

// 与 backend/app/api/industry.py、analysis/benchmarks.py、analysis/industry_page.py 的返回结构对应

export type Status = "good" | "neutral" | "bad";
export type Source = "damodaran" | "qfr";

export type DatasetInfo = {
  source: Source;
  source_label: string;
  file_name: string;
  title: string;
  period: string;
  published_on: string | null;
  url: string;
  page: string | null;
  stale: boolean;
};

export type BenchmarkRef = {
  source: Source;
  source_label: string;
  industry: string | null;
  value: number | null;
  unavailable_reason: string | null;
  label?: string | null;
  period?: string | null;
  dataset?: DatasetInfo | null;
  note: string;
};

export type CompanyValue = { value: number; period_type: "FY" | "TTM" | "PRICE"; period_end: string; label: string };

export type Benchmark = {
  metric_id: string;
  company_value: CompanyValue | null;
  refs: BenchmarkRef[];
  status: Status | null;
  status_label: string | null;
  basis: Source | "threshold" | null;
  rule: string | null;
  explain: string | null;
  diff: { value: number; kind: "pp" | "pct" } | null;
  unavailable_reason: string | null;
};

export type IndustryContext = {
  damodaran: string | null;
  damodaran_slug: string | null;
  damodaran_reason: string | null;
  qfr: string | null;
  qfr_reason: string | null;
};

export type StatUnit = "ratio" | "USD_millions" | "count" | "years" | "x" | "days";

export type OverviewItem = {
  key: string;
  name_en: string;
  source: Source;
  industry: string | null;
  value: number | null;
  unit: StatUnit;
  label: string;
  period: string;
  unavailable_reason: string | null;
};

export type CompareCell = {
  ticker: string;
  value: CompanyValue | null;
  status: Status | null;
  status_label: string | null;
  basis: string | null;
  rule: string | null;
  explain: string | null;
  diff: { value: number; kind: "pp" | "pct" } | null;
};

export type CompareRow = {
  metric_id: string;
  name_en: string;
  group: string | null;
  meaning: string | null;
  caution: string | null;
  unit: Unit;
  direction: Direction;
  formula: string;
  cells: CompareCell[];
  refs: BenchmarkRef[];
  best: string | null;
  worst: string | null;
};

export type IndustryPageData = {
  industry: { name: string; slug: string; sector: string | null; member_count: number; dominant_sic: string | null };
  context: IndustryContext;
  highlight: string | null;
  unsupported: { label: string } | null;
  overview: OverviewItem[];
  comparison: { companies: { ticker: string; name: string }[]; rows: CompareRow[] };
  members: { name: string; ticker: string; exchange_ticker: string; in_library: boolean }[];
  not_available: Record<"competition" | "value_chain" | "risks" | "policy", string>;
  /** 各公司最新股价（估值行用）；拿不到股价的公司不在里面 */
  prices: Record<string, PriceInfo>;
  datasets: DatasetInfo[];
  favorite: boolean;
};

export type IndustryRow = {
  name: string;
  slug: string;
  member_count: number;
  sector: string | null;
  library: string[];
  favorite: boolean;
};

export type CompanyHit = {
  ticker: string;
  name: string;
  in_library: boolean;
  favorite: boolean;
  industry: string | null;
  industry_slug: string | null;
};

export type FavoriteCompany = {
  ticker: string;
  name: string | null;
  in_library: boolean;
  industry?: string | null;
  industry_slug?: string | null;
  unsupported?: { label: string; reason: string } | null;
  metrics: {
    metric_id: string;
    name_en: string;
    unit: Unit;
    direction: Direction;
    value: CompanyValue | null;
    status: Status | null;
    status_label: string | null;
  }[];
  red_flags: { alert: number; watch: number; items: { name: string; status: string; status_label: string }[] } | null;
  unavailable_reason: string | null;
};

export type FavKind = "company" | "industry";

export const fetchIndustries = () =>
  getJson<{ industries: IndustryRow[]; unavailable_reason: string | null }>("/industries");

export const fetchIndustry = (slug: string, highlight?: string) =>
  getJson<IndustryPageData>(
    `/industry/${encodeURIComponent(slug)}${highlight ? `?highlight=${encodeURIComponent(highlight)}` : ""}`,
  );

export const fetchCompanyIndustry = (ticker: string) =>
  getJson<IndustryPageData | { unavailable_reason: string }>(`/company/${encodeURIComponent(ticker)}/industry`);

export const search = (q: string, kind: "all" | "company" | "industry" | "favorite") =>
  getJson<{ companies: CompanyHit[]; industries: IndustryRow[]; note: string | null }>(
    `/search?q=${encodeURIComponent(q)}&kind=${kind}`,
  );

export const fetchFavorites = () =>
  getJson<{ companies: FavoriteCompany[]; industries: (IndustryRow & { unavailable_reason?: string })[] }>("/favorites");

export const fetchFavorite = (kind: FavKind, key: string) =>
  getJson<{ favorite: boolean }>(`/favorites/${kind}/${encodeURIComponent(key)}`);

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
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

export const setFavorite = (kind: FavKind, key: string, on: boolean) =>
  on
    ? send<{ favorite: boolean }>("POST", "/favorites", { kind, key })
    : send<{ favorite: boolean }>("DELETE", `/favorites/${kind}/${encodeURIComponent(key)}`);

export type IngestStatus = { ticker: string; status: "idle" | "running" | "done" | "failed"; message: string | null };
export const startIngest = (ticker: string) => send<IngestStatus>("POST", `/company/${encodeURIComponent(ticker)}/ingest`);
export const fetchIngest = (ticker: string) => getJson<IngestStatus>(`/company/${encodeURIComponent(ticker)}/ingest`);

export const STATUS_CLASS: Record<Status, string> = {
  good: "bg-good-soft text-good",
  neutral: "bg-neutral-soft text-muted",
  bad: "bg-bad-soft text-bad",
};
