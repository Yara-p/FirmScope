import { useTranslation } from "../../i18n/language";
import { Fragment, useState } from "react";
import { useInfoSet } from "../InfoExpand";
import { Link } from "react-router-dom";
import { DIRECTION_LABEL, formatStat, formatValue } from "../../lib/format";
import type { CompareCell, CompareRow, IndustryPageData } from "../../lib/industry";
import Module from "../Module";

// 行业页 / 公司页“行业”tab（SPEC 8.4）。highlight 为空时是独立行业页，不高亮任何公司。

function Overview({ d }: { d: IndustryPageData }) {
  const tr = useTranslation();
  const groups = (["damodaran", "qfr"] as const).map((s) => ({
    source: s,
    items: d.overview.filter((o) => o.source === s),
    industry: s === "damodaran" ? d.context.damodaran : d.context.qfr,
    reason: s === "damodaran" ? d.context.damodaran_reason : d.context.qfr_reason,
    ds: d.datasets.find((x) => x.source === s),
  }));
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {groups.map((g) => (
        <div key={g.source} className="rounded-xl border border-line bg-card p-4">
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-2 text-xs text-muted">
            <span>
              <span className="font-medium text-ink">{g.source === "damodaran" ? "Damodaran" : "Census QFR"}</span>
              {tr(g.ds && ` · ${g.ds.period}${g.ds.stale ? "（可能已过期）" : ""}`)}
            </span>
            <span>{g.industry ?? "—"}</span>
          </div>
          {g.items.length === 0 ? (
            <div className="text-sm text-muted">{tr("暂无数据")}{g.reason ? `：${g.reason}` : ""}</div>
          ) : (
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
              {g.items.map((o) => (
                <div key={o.key} title={tr(o.label)}>
                  <dt className="text-[11px] text-muted">{tr(o.name_en)}</dt>
                  <dd className="num text-sm font-semibold">
                    {o.value === null ? "—" : formatStat(o.value, o.unit)}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      ))}
    </div>
  );
}

function RefCell({ row, source }: { row: CompareRow; source: "damodaran" | "qfr" }) {
  const tr = useTranslation();
  const r = row.refs.find((x) => x.source === source);
  if (!r) return <td className="px-3 py-2 text-right text-muted">—</td>;
  return (
    <td className="num px-3 py-2 text-right text-muted" title={r.value === null ? r.unavailable_reason ?? "" : r.note}>
      {tr(formatValue(r.value, row.unit))}
    </td>
  );
}

/** 与行业的差：箭头 = 高于 / 低于行业，颜色 = 优势（绿）/ 劣势（红）/ 接近（灰） */
function Diff({ c }: { c: CompareCell }) {
  const tr = useTranslation();
  if (c.basis === "threshold" && c.status) {
    const cls = c.status === "good" ? "text-up" : c.status === "bad" ? "text-down" : "text-muted";
    return (
      <span className={`ml-1.5 text-[11px] ${cls}`} title={c.rule ?? undefined}>
        {tr(c.status_label)}
      </span>
    );
  }
  if (!c.diff) return null;
  // 颜色只看方向（用户 2026-12-04）：高于行业 = 绿 ▲，低于行业 = 红 ▼；优劣判断放在 title
  const cls = c.diff.value > 0 ? "text-up" : c.diff.value < 0 ? "text-down" : "text-muted";
  const arrow = c.diff.value > 0 ? "▲" : c.diff.value < 0 ? "▼" : "";
  const amount = Math.abs(c.diff.value) * 100;
  // 相对差超过 +100% 时改用倍数（例如 Market Cap ▲15209% → ▲153×）
  const text =
    c.diff.kind === "pp"
      ? `${amount.toFixed(1)} pp`
      : c.diff.value >= 1
        ? `${(1 + c.diff.value).toFixed(1)}×`
        : `${amount.toFixed(0)}%`;
  return (
    <span className={`num ml-1.5 text-[11px] font-medium ${cls}`} title={[c.status_label, c.explain, c.rule].filter(Boolean).join("；")}>
      {arrow}
      {text}
    </span>
  );
}

function Comparison({ d }: { d: IndustryPageData }) {
  const tr = useTranslation();
  const { companies, rows } = d.comparison;
  const hl = d.highlight;
  const info = useInfoSet();
  const cols = companies.length + 3;
  return (
    <div className="overflow-x-auto rounded-xl border border-line bg-card">
      <table className="w-max min-w-full text-sm sm:w-full sm:min-w-[640px]">
        <thead>
          <tr className="border-b border-line text-xs text-muted">
            {/* 手机：指标名列冻结在左侧，横向滑动只滑数字 */}
            <th className="sticky left-0 z-10 bg-card px-3 py-2 text-left font-medium max-sm:w-32">Metric</th>
            {companies.map((c) => (
              <th
                key={c.ticker}
                className={`num px-3 py-2 text-right font-medium ${c.ticker === hl ? "bg-good-soft text-ink" : ""}`}
              >
                <Link to={`/company/${c.ticker}`} className="hover:underline">
                  {c.ticker}
                </Link>
              </th>
            ))}
            <th className="px-3 py-2 text-right font-medium">Damodaran</th>
            <th className="px-3 py-2 text-right font-medium">QFR</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <Fragment key={row.metric_id}>
              {row.group && row.group !== rows[i - 1]?.group && (
                <tr className="border-b border-line bg-page/60">
                  <td colSpan={cols} className="px-3 py-1 text-[11px] font-medium tracking-wide text-muted">
                    {tr(row.group)}
                  </td>
                </tr>
              )}
              <tr className="border-b border-line last:border-0">
                <td className="sticky left-0 z-10 bg-card px-3 py-2 max-sm:w-32 max-sm:min-w-32 max-sm:px-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="font-medium">{tr(row.name_en)}</div>
                      <div className="text-[11px] text-muted">{DIRECTION_LABEL[row.direction]}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => info.toggle(row.metric_id)}
                      aria-expanded={info.isOpen(row.metric_id)}
                      title={tr("指标说明")}
                      className="rounded px-1 text-xs text-muted hover:text-good"
                    >
                      ⓘ
                    </button>
                  </div>
                </td>
                {row.cells.map((c) => (
                  <td
                    key={c.ticker}
                    className={`num whitespace-nowrap px-3 py-2 text-right ${c.ticker === hl ? "bg-good-soft/40 font-semibold" : ""}`}
                    title={tr(c.value ? c.value.label : "暂无数据")}
                  >
                    {c.value ? formatValue(c.value.value, row.unit) : "—"}
                    {c.value && <Diff c={c} />}
                  </td>
                ))}
                <RefCell row={row} source="damodaran" />
                <RefCell row={row} source="qfr" />
              </tr>
              {info.isOpen(row.metric_id) && (
                <tr className="border-b border-line bg-page/60">
                  <td colSpan={cols} className="space-y-1.5 px-3 py-2 text-xs">
                    {row.meaning && <p className="leading-relaxed">{row.meaning}</p>}
                    <div>
                      <span className="text-muted">{tr("公式：")}</span>
                      <span className="num">{tr(row.formula)}</span>
                    </div>
                    {row.caution && (
                      <div>
                        <span className="text-muted">{tr("注意：")}</span>
                        {row.caution}
                      </div>
                    )}
                    {row.refs.map((r) => (
                      <div key={r.source} className="text-muted">
                        {tr(r.source_label)}{tr("：")}{r.note}
                      </div>
                    ))}
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Members({ d }: { d: IndustryPageData }) {
  const tr = useTranslation();
  const [open, setOpen] = useState(false);
  const shown = open ? d.members : d.members.slice(0, 24);
  return (
    <div className="rounded-xl border border-line bg-card p-4">
      <ul className="grid grid-cols-1 gap-x-4 gap-y-1 text-sm sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((m) => (
          <li key={m.exchange_ticker} className="truncate">
            <Link to={`/company/${m.ticker}`} className="num mr-1.5 text-xs font-semibold hover:underline">
              {m.ticker}
            </Link>
            <span className={m.in_library ? "text-ink" : "text-muted"}>{m.name.replace(/\s*\([^)]*\)\s*$/, "")}</span>
            {m.in_library && <span className="ml-1 text-[10px] text-good">{tr("已入库")}</span>}
          </li>
        ))}
      </ul>
      {d.members.length > 24 && (
        <button type="button" onClick={() => setOpen((v) => !v)} className="mt-2 text-xs text-good hover:underline">
          {tr(open ? "收起" : `全部 ${d.members.length} 家`)}
        </button>
      )}
    </div>
  );
}

const NA_TITLES: Record<keyof IndustryPageData["not_available"], string> = {
  competition: "竞争格局",
  value_chain: "上下游",
  risks: "行业风险",
  policy: "政策与趋势",
};

function priceNote(d: IndustryPageData): string {
  const ps = Object.values(d.prices ?? {});
  if (ps.length === 0) return "";
  const days = [...new Set(ps.map((p) => p.day))].sort();
  return `，股价 ${ps[0].source} ${days.join(" / ")} 收盘`;
}

export default function IndustryView({ d }: { d: IndustryPageData }) {
  const tr = useTranslation();
  let n = 0;
  return (
    <div className="space-y-8">
      {d.unsupported && (
        <div role="status" className="rounded-lg border border-bad bg-bad-soft p-3 text-sm text-bad">
          {tr("暂不支持的行业：")}{tr(d.unsupported.label)}{tr("。通用指标不适用，不做横向对比。")}
        </div>
      )}

      <Module index={++n} title={tr("行业概况")}>
        <Overview d={d} />
      </Module>

      {d.comparison.rows.length > 0 && (
        <Module
          index={++n}
          title={tr(d.highlight ? "财务横向对比" : "行业财务指标")}
          source={
            tr(d.highlight
              ? `公司：SEC XBRL（最新 TTM 或财年）${priceNote(d)}；行业：Damodaran、Census QFR 汇总值`
              : "Damodaran、Census QFR 行业汇总值")
          }
        >
          <Comparison d={d} />
          <p className="text-[11px] text-muted">
            {tr(d.highlight
              ? "公司值旁为与行业的差（优先 Damodaran，没有时用 QFR）：绿 ▲ 高于行业，红 ▼ 低于行业；高低好坏看指标下方的“越高越好 / 越低越好”。pp = 百分点；N× = 行业值的 N 倍。公司列只含库里已有的公司。"
              : "行业汇总值；不同来源口径不同，点 ⓘ 看各自的计算方法。")}
          </p>
        </Module>
      )}

      <Module index={++n} title={tr(`行业成员（美国，${d.industry.member_count} 家）`)} source="Damodaran indname.xlsx">
        <Members d={d} />
      </Module>

      <section className="rounded-lg border border-dashed border-line p-3 text-xs text-muted">
        <div className="mb-1 font-medium text-ink">{tr("暂无数据")}</div>
        <ul className="space-y-0.5">
          {(Object.keys(d.not_available) as (keyof IndustryPageData["not_available"])[]).map((k) => (
            <li key={k}>
              {NA_TITLES[k]}{tr("：")}{d.not_available[k]}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
