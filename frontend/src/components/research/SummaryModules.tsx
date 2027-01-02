import MetricInfo from "../MetricInfo";
import { useTranslation } from "../../i18n/language";
import type { ReactNode } from "react";
import { formatChange, formatValue, upDown } from "../../lib/format";
import type { FinancialSummary, GroupSummary, OverallSummary, SummaryPoint, SummaryValue } from "../../lib/research";
import { Expandable, ExpandScope } from "./Expand";

// 财务小结（关键财务下面）与综合总结（页面最底部），用户 2026-12-04。
// 文字由 LLM 写；数字只以占位符出现，这里用 XBRL 值填入（悬停可看指标和财年）。

const PH = /\{([a-z0-9_]+)(?::(yoy|FY\d{4}))?\}/g;

function Num({ v }: { v: SummaryValue | undefined }) {
  const tr = useTranslation();
  if (!v) return <span className="text-muted">—</span>;
  if (v.kind === "change") {
    const ud = upDown(v.change.value);
    return (
      <span className={`num font-semibold ${ud.cls}`} title={tr(`${v.name_en}：FY${v.fiscal_year} 较 FY${v.base_fiscal_year}（XBRL）`)}>
        {tr(formatChange(v.change))}
      </span>
    );
  }
  return (
    <span
      className="num font-semibold text-ink"
      title={`${v.name_en}：${v.fiscal_year ? `FY${v.fiscal_year}（XBRL）` : (v.label ?? "")}${v.unavailable_reason ?? ""}`}
    >
      {tr(formatValue(v.value, v.unit))}
    </span>
  );
}

/** 把正文里的占位符换成数值 */
export function Filled({ text, values }: { text: string; values: Record<string, SummaryValue> }) {
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(PH)) {
    out.push(text.slice(last, m.index));
    const key = m[2] ? `${m[1]}:${m[2]}` : m[1];
    out.push(<Num key={`${m.index}`} v={values[key]} />);
    last = (m.index ?? 0) + m[0].length;
  }
  out.push(text.slice(last));
  return <>{out}</>;
}

const TONE: Record<string, { label: string; cls: string }> = {
  positive: { label: "向好", cls: "bg-up-soft text-up" },
  negative: { label: "走弱", cls: "bg-down-soft text-down" },
  mixed: { label: "分化", cls: "bg-neutral-soft text-muted" },
};

function PointList({ points, values, marker }: { points: SummaryPoint[]; values: Record<string, SummaryValue>; marker?: string }) {
  const tr=useTranslation();
  return (
    <ul className="space-y-1.5">
      {points.map((p,i) => {
        const tone = p.tone ? TONE[p.tone] : null;
        return (
          <li key={i}>
            {"metricId" in p && typeof p.metricId==="string" && <span className="float-right"><MetricInfo label={p.title} id={p.metricId}/></span>}
            <Expandable
              body={<Filled text={p.text} values={values} />}
              head={() => (
                <span className="flex items-center gap-2">
                  {marker && <span className="text-muted">{marker}</span>}
                  <span className="text-sm font-medium">
                    <Filled text={p.title} values={values} />
                  </span>
                  {tone && <span className={`rounded px-1.5 py-px text-[10px] ${tone.cls}`}>{tr(tone.label)}</span>}
                </span>
              )}
            />
          </li>
        );
      })}
    </ul>
  );
}

/** 关键财务分组标题下的 AI 小结：结论一直显示，点开看理由（用户 2026-12-06：观点 + 理由，数据为辅） */
export function GroupSummaryLine({ summary, values }: { summary: GroupSummary; values: Record<string, SummaryValue> }) {
  const tr = useTranslation();
  const tone = summary.tone ? TONE[summary.tone] : null;
  return (
    <div className="mb-2 rounded-md bg-neutral-soft px-3 py-1.5">
      <Expandable
        body={
          summary.reasons.length > 0 ? (
            <ul className="list-disc space-y-0.5 pl-4">
              {summary.reasons.map((r) => (
                <li key={r}>
                  <Filled text={r} values={values} />
                </li>
              ))}
            </ul>
          ) : null
        }
        head={() => (
          <span className="flex flex-wrap items-center gap-2">
            <span className="rounded bg-card px-1.5 py-px text-[10px] text-muted">{tr("AI 小结")}</span>
            <span className="text-sm font-medium text-ink">
              <Filled text={summary.conclusion} values={values} />
            </span>
            {tone && <span className={`rounded px-1.5 py-px text-[10px] ${tone.cls}`}>{tr(tone.label)}</span>}
          </span>
        )}
      />
    </div>
  );
}

export function FinancialSummaryModule({ summary }: { summary: FinancialSummary }) {
  return (
    <ExpandScope>
      {(toggle) => (
        <div className="rounded-lg border border-line bg-card p-4">
          <div className="mb-2 flex items-start justify-between gap-3">
            <p className="text-sm font-semibold leading-6">
              <Filled text={summary.headline} values={summary.values} />
            </p>
            {summary.points.length > 0 && <span className="shrink-0">{toggle}</span>}
          </div>
          <PointList points={summary.points} values={summary.values} />
        </div>
      )}
    </ExpandScope>
  );
}

const VERDICT: Record<string, string> = {
  strong: "bg-up-soft text-up",
  neutral: "bg-neutral-soft text-muted",
  weak: "bg-down-soft text-down",
};

const SECTIONS: { key: "strengths" | "concerns" | "watch"; title: string; marker: string }[] = [
  { key: "strengths", title: "核心看点", marker: "+" },
  { key: "concerns", title: "主要隐忧", marker: "−" },
  { key: "watch", title: "待跟踪", marker: "◦" },
];

export function OverallSummaryModule({ summary }: { summary: OverallSummary }) {
  const tr = useTranslation();
  const v = summary.values;
  return (
    <ExpandScope>
      {(toggle) => (
        <div className="space-y-3 rounded-lg border border-line bg-card p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex min-w-0 flex-1 items-start gap-2">
              <span className={`shrink-0 rounded-md px-2 py-0.5 text-sm font-semibold ${VERDICT[summary.verdict] ?? VERDICT.neutral}`}>
                {summary.verdict_label}
              </span>
              <p className="text-sm font-semibold leading-6">
                <Filled text={summary.headline} values={v} />
              </p>
            </div>
            <span className="shrink-0">{toggle}</span>
          </div>
          {summary.verdict_reason && (
            <p className="text-[13px] leading-6 text-muted">
              <Filled text={summary.verdict_reason} values={v} />
              <span className="ml-1 text-[11px]">{tr("（不含估值）")}</span>
            </p>
          )}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {SECTIONS.filter((s) => summary[s.key].length > 0).map((s) => (
              <div key={s.key}>
                <h3 className="mb-1.5 text-[11px] font-medium tracking-wide text-muted">{tr(s.title)}</h3>
                <PointList points={summary[s.key]} values={v} marker={s.marker} />
              </div>
            ))}
          </div>
        </div>
      )}
    </ExpandScope>
  );
}
