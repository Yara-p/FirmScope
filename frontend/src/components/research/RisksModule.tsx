import { useTranslation } from "../../i18n/language";
import { useState } from "react";
import type { RiskEntry, Risks } from "../../lib/research";
import { Expandable, ExpandScope } from "./Expand";

// 风险因素（SPEC 8.3-3）：最新 10-K Item 1A，合并较上年的变化和之后 10-Q 的变化。
// 用户 2026-12-03：风险与变化合并成一个列表；新增 / 加重 / 减轻标在条目右侧，具体变化写在展开内容里；
// 按主题小标题归纳，只列重要条目（其余可展开），不显示英文原标题。

const BADGE: Record<string, string> = {
  new: "bg-bad text-white",
  intensified: "border border-bad bg-bad-soft text-bad",
  softened: "bg-good-soft text-good",
  removed: "bg-neutral-soft text-muted",
};
const BADGE_LABEL: Record<string, string> = { new: "新增", intensified: "加重", softened: "减轻", removed: "删除" };

const changed = (s: string | undefined) => !!s && s in BADGE;
const isImportant = (r: RiskEntry) =>
  r.importance === "high" || changed(r.status) || changed(r.quarter?.status);
const titleOf = (r: RiskEntry) => r.title ?? r.summary ?? r.heading ?? "";

function Badge({ status, prefix }: { status: string; prefix?: string }) {
  if (!BADGE[status]) return null;
  return (
    <span className={`whitespace-nowrap rounded px-1 py-px text-[10px] ${BADGE[status]}`}>
      {prefix && <span className="opacity-70">{prefix} </span>}
      {BADGE_LABEL[status]}
    </span>
  );
}

function RiskRow({ r, priorFy, qLabel }: { r: RiskEntry; priorFy?: number; qLabel: string }) {
  const yearly = changed(r.status) && r.status !== "removed" ? r : null;
  const q = r.quarter && changed(r.quarter.status) ? r.quarter : null;
  const lines: string[] = [];
  if (r.summary && r.title) lines.push(r.summary);
  if (yearly?.change && r.status !== "new") lines.push(`较 FY${priorFy ?? ""}：${yearly.change}`);
  if (q?.change && q.status !== "new") lines.push(`${qLabel}：${q.change}`);
  if (q?.status === "new") lines.push(`${qLabel} 新增`);
  return (
    <li className="py-1">
      <Expandable
        body={lines.length ? lines.map((t) => <div key={t}>{t}</div>) : null}
        head={() => (
          <span className="flex items-start justify-between gap-2 text-sm">
            <span className={`font-medium ${r.status === "removed" ? "text-muted line-through" : ""}`}>{titleOf(r)}</span>
            <span className="mt-0.5 flex shrink-0 gap-1">
              <Badge status={r.status} />
              {q && <Badge status={q.status} prefix="10-Q" />}
            </span>
          </span>
        )}
      />
    </li>
  );
}

export default function RisksModule({ risks }: { risks: Risks }) {
  const tr = useTranslation();
  const [all, setAll] = useState(false);
  const a = risks.annual;
  const items = risks.merged ?? a.items;
  const important = items.filter(isImportant);
  const shown = all ? items : important;
  const qLabel = risks.quarterly ? `10-Q ${risks.quarterly.filing.filing_date}` : "10-Q";

  const groups = new Map<string, RiskEntry[]>();
  for (const r of shown) {
    const k = r.category ?? "其他";
    groups.set(k, [...(groups.get(k) ?? []), r]);
  }
  for (const rs of groups.values()) rs.sort((x, y) => Number(x.status === "removed") - Number(y.status === "removed"));

  return (
    <ExpandScope>
      {(toggle) => (
        <div className="space-y-3 rounded-lg border border-line bg-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs text-muted">
              {a.filing.form} FY{a.filing.fiscal_year}
              {tr(a.prior_filing && `，变化对比 FY${a.prior_filing.fiscal_year}`)}
              {tr(risks.quarterly && ` 及之后的 ${qLabel}`)} {tr("· 重点")} {important.length} {tr("条")}
            </div>
            {toggle}
          </div>
          <div className="grid grid-cols-1 gap-x-6 gap-y-3 md:grid-cols-2">
            {[...groups.entries()].map(([cat, rs]) => (
              <div key={cat}>
                <h4 className="border-b border-line pb-1 text-xs font-bold text-ink">{cat}</h4>
                <ul>
                  {rs.map((r, i) => (
                    <RiskRow key={`${r.title}-${i}`} r={r} priorFy={a.prior_filing?.fiscal_year ?? undefined} qLabel={qLabel} />
                  ))}
                </ul>
              </div>
            ))}
          </div>
          {items.length > important.length && (
            <button type="button" onClick={() => setAll((v) => !v)} className="text-xs text-good hover:underline">
              {tr(all ? "只看重点" : `显示其余 ${items.length - important.length} 条`)}
            </button>
          )}
        </div>
      )}
    </ExpandScope>
  );
}
