import { useTranslation } from "../i18n/language";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import FavoriteButton from "../components/FavoriteButton";
import { fetchHealth, type Health } from "../lib/api";
import { formatValue } from "../lib/format";
import {
  STATUS_CLASS,
  fetchFavorites,
  fetchIndustries,
  search,
  type CompanyHit,
  type FavoriteCompany,
  type IndustryRow,
} from "../lib/industry";

// 主页（SPEC 8.1）：搜索 + 筛选；无搜索时显示我的收藏、浏览行业
type Filter = "all" | "company" | "industry" | "favorite";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "全部" },
  { id: "company", label: "公司" },
  { id: "industry", label: "行业" },
  { id: "favorite", label: "我的收藏" },
];

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(id);
  }, [value, ms]);
  return v;
}

function CompanyResult({ c }: { c: CompanyHit }) {
  const tr = useTranslation();
  return (
    <li className="flex items-center gap-3 border-b border-line px-4 py-2.5 last:border-0">
      <Link to={`/company/${c.ticker}`} className="flex min-w-0 flex-1 items-baseline gap-2 hover:underline">
        <span className="num w-16 shrink-0 font-semibold">{c.ticker}</span>
        <span className="truncate">{c.name}</span>
      </Link>
      {c.industry && c.industry_slug && (
        <Link to={`/industry/${c.industry_slug}`} className="hidden text-xs text-muted hover:text-ink sm:inline">
          {c.industry}
        </Link>
      )}
      <span className={`text-[11px] ${c.in_library ? "text-good" : "text-muted"}`}>{tr(c.in_library ? "已入库" : "未入库")}</span>
      <FavoriteButton kind="company" itemKey={c.ticker} initial={c.favorite} />
    </li>
  );
}

function IndustryResult({ i }: { i: IndustryRow }) {
  const tr = useTranslation();
  return (
    <li className="flex items-center gap-3 border-b border-line px-4 py-2.5 last:border-0">
      <span className="w-16 shrink-0 text-[11px] text-muted">{tr("行业")}</span>
      <Link to={`/industry/${i.slug}`} className="flex-1 hover:underline">
        {i.name}
      </Link>
      <span className="text-xs text-muted">{i.sector}</span>
      <span className="num text-xs text-muted">{i.member_count} {tr("家")}</span>
      <FavoriteButton kind="industry" itemKey={i.name} initial={i.favorite} />
    </li>
  );
}

// 公司和行业混排，按匹配度（用户 2026-12-08：搜 appl 应先出 Apple）。
// 0 代码/名称完全相同 · 1 代码前缀 · 2 名称前缀 · 3 名称内某个词的前缀 · 4 名称包含 · 5 只匹配行业大类；同级公司在前
function matchRank(q: string, name: string, code?: string, extra?: string | null): number {
  const s = q.trim().toLowerCase();
  const n = name.toLowerCase();
  const t = code?.toLowerCase();
  if (t === s || n === s) return 0;
  if (t?.startsWith(s)) return 1;
  if (n.startsWith(s)) return 2;
  if (n.split(/[^a-z0-9]+/).some((w) => w.startsWith(s))) return 3;
  if (n.includes(s)) return 4;
  if (extra?.toLowerCase().includes(s)) return 5;
  return 6;
}

type Hit = { kind: "company"; rank: number; c: CompanyHit } | { kind: "industry"; rank: number; i: IndustryRow };

function mergeHits(q: string, companies: CompanyHit[], industries: IndustryRow[]): Hit[] {
  const hits: Hit[] = [
    ...companies.map((c) => ({ kind: "company" as const, rank: matchRank(q, c.name, c.ticker), c })),
    ...industries.map((i) => ({ kind: "industry" as const, rank: matchRank(q, i.name, undefined, i.sector), i })),
  ];
  // 稳定排序：同级内保持后端顺序（库内公司优先等），公司排在行业前
  return hits
    .map((h, k) => ({ h, k }))
    .sort((a, b) => a.h.rank - b.h.rank || (a.h.kind === b.h.kind ? a.k - b.k : a.h.kind === "company" ? -1 : 1))
    .map((x) => x.h);
}

function FavoriteCard({ c, onRemoved }: { c: FavoriteCompany; onRemoved: () => void }) {
  const tr = useTranslation();
  return (
    <article className="flex flex-col gap-2 rounded-xl border border-line bg-card p-4">
      <div className="flex items-start justify-between gap-2">
        <Link to={`/company/${c.ticker}`} className="min-w-0 hover:underline">
          <div className="num font-bold">{c.ticker}</div>
          <div className="truncate text-xs text-muted">{c.name ?? "—"}</div>
        </Link>
        <FavoriteButton kind="company" itemKey={c.ticker} initial={true} onChange={(on) => !on && onRemoved()} />
      </div>
      {c.unavailable_reason ? (
        <div className="text-xs text-muted">{tr("暂无数据：")}{tr(c.unavailable_reason)}</div>
      ) : c.unsupported ? (
        <div className="text-xs text-bad">{tr("暂不支持的行业：")}{tr(c.unsupported.label)}</div>
      ) : (
        <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5">
          {c.metrics.map((m) => (
            <div key={m.metric_id}>
              <dt className="text-[11px] text-muted">{tr(m.name_en)}</dt>
              <dd className="flex items-center gap-1">
                <span className="num text-sm font-semibold">{m.value ? formatValue(m.value.value, m.unit) : "—"}</span>
                {m.status && (
                  <span className={`rounded px-1 text-[10px] ${STATUS_CLASS[m.status]}`}>{tr(m.status_label)}</span>
                )}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {c.red_flags && c.red_flags.items.length > 0 && (
        <ul className="space-y-0.5 border-t border-line pt-2 text-xs">
          {c.red_flags.items.map((f) => (
            <li key={f.name} className={f.status === "alert" ? "text-bad" : "text-amber-700 dark:text-amber-400"}>
              {tr(f.status_label)}{tr("：")}{tr(f.name)}
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

function BrowseIndustries({ rows, reason }: { rows: IndustryRow[]; reason: string | null }) {
  const tr = useTranslation();
  const bySector = useMemo(() => {
    const m = new Map<string, IndustryRow[]>();
    for (const r of rows) {
      const k = r.sector ?? "其他";
      m.set(k, [...(m.get(k) ?? []), r]);
    }
    return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [rows]);
  if (reason) return <div className="text-sm text-muted">{tr("暂无数据：")}{tr(reason)}</div>;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {bySector.map(([sector, list]) => (
        <div key={sector} className="rounded-xl border border-line bg-card p-4">
          <div className="mb-2 text-xs font-medium text-muted">{sector}</div>
          <ul className="space-y-1 text-sm">
            {list.map((r) => (
              <li key={r.slug} className="flex items-baseline gap-2">
                <Link to={`/industry/${r.slug}`} className="hover:underline">
                  {r.name}
                </Link>
                {r.library.length > 0 && <span className="num text-[11px] text-good">{r.library.join(" ")}</span>}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

export default function HomePage() {
  const tr = useTranslation();
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const dq = useDebounced(q.trim(), 250);
  const [results, setResults] = useState<{ q: string; companies: CompanyHit[]; industries: IndustryRow[]; note: string | null } | null>(null);
  const [favs, setFavs] = useState<Awaited<ReturnType<typeof fetchFavorites>> | null>(null);
  const [inds, setInds] = useState<Awaited<ReturnType<typeof fetchIndustries>> | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadFavs = () => fetchFavorites().then(setFavs, (e: Error) => setError(e.message));
  useEffect(() => {
    loadFavs();
    fetchIndustries().then(setInds, (e: Error) => setError(e.message));
    fetchHealth().then(setHealth, () => undefined);
  }, []);

  useEffect(() => {
    if (!dq) {
      setResults(null);
      return;
    }
    let alive = true;
    search(dq, filter).then((r) => alive && setResults({ q: dq, ...r }), (e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [dq, filter]);

  const searching = dq.length > 0;
  const showFavsOnly = !searching && filter === "favorite";

  return (
    <div className="space-y-8">
      <section className="space-y-3">
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={tr("公司名、股票代码或行业")}
          aria-label={tr("搜索")}
          className="w-full rounded-xl border border-line bg-card px-4 py-3 text-base outline-none focus:border-good"
          autoFocus
        />
        <div className="flex gap-1.5" role="group" aria-label={tr("筛选")}>
          {FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              aria-pressed={filter === f.id}
              onClick={() => setFilter(f.id)}
              className={`rounded-full border px-3 py-1 text-xs ${
                filter === f.id ? "border-good bg-good-soft text-good" : "border-line bg-card text-muted hover:text-ink"
              }`}
            >
              {tr(f.label)}
            </button>
          ))}
        </div>
        {error && <div className="text-sm text-bad">{tr(error)}</div>}
      </section>

      {searching ? (
        <section className="space-y-4">
          {results === null || results.q !== dq ? (
            <div className="text-sm text-muted">{tr("搜索中…")}</div>
          ) : results.companies.length + results.industries.length === 0 ? (
            <div className="text-sm text-muted">{tr("没有匹配结果")}</div>
          ) : (
            <ul className="rounded-xl border border-line bg-card">
              {mergeHits(results.q, results.companies, results.industries).map((h) =>
                h.kind === "company" ? (
                  <CompanyResult key={`c:${h.c.ticker}`} c={h.c} />
                ) : (
                  <IndustryResult key={`i:${h.i.slug}`} i={h.i} />
                ),
              )}
            </ul>
          )}
          {results?.note && <div className="text-xs text-muted">{results.note}</div>}
        </section>
      ) : (
        <>
          <section className="space-y-3">
            <h2 className="text-base font-bold">{tr("我的收藏")}</h2>
            {!favs ? (
              <div className="text-sm text-muted">{tr("加载中…")}</div>
            ) : favs.companies.length + favs.industries.length === 0 ? (
              <div className="text-sm text-muted">{tr("还没有收藏。搜索公司或行业后点“收藏”。")}</div>
            ) : (
              <>
                {favs.companies.length > 0 && (
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    {favs.companies.map((c) => (
                      <FavoriteCard key={c.ticker} c={c} onRemoved={loadFavs} />
                    ))}
                  </div>
                )}
                {favs.industries.length > 0 && (
                  <ul className="rounded-xl border border-line bg-card">
                    {favs.industries.map((i) => (
                      <IndustryResult key={i.slug} i={{ ...i, favorite: true }} />
                    ))}
                  </ul>
                )}
              </>
            )}
          </section>

          {!showFavsOnly && filter !== "company" && (
            <section className="space-y-3">
              <h2 className="text-base font-bold">{tr("浏览行业")}</h2>
              {!inds ? (
                <div className="text-sm text-muted">{tr("加载中…")}</div>
              ) : (
                <BrowseIndustries rows={inds.industries} reason={inds.unavailable_reason} />
              )}
              <p className="text-[11px] text-muted">{tr("行业分类：Damodaran（NYU Stern）；绿色代码为库里已有的公司。")}</p>
            </section>
          )}
        </>
      )}

      {health && !(health.database && health.configured.sec_user_agent) && (
        <section role="status" className="rounded-lg border border-bad bg-bad-soft p-3 text-sm text-bad">
          {tr(!health.database && "数据库不可用。")}
          {tr(!health.configured.sec_user_agent && "backend/.env 未设置 SEC_USER_AGENT，无法从 SEC 下载数据。")}
        </section>
      )}
    </div>
  );
}
