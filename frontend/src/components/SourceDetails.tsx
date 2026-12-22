import { useTranslation } from "../i18n/language";
import type { Inputs, SourceFiling } from "../lib/companyInfo";
import { formatMoney } from "../lib/format";
import { useMetricLabel } from "../lib/names";

// 出处展开：把指标 inputs（XBRL 标签、申报、中间值）逐层列出，每个 accession 链接到 SEC 原始申报

const KEY_LABELS: Record<string, string> = {
  current: "本期",
  base: "上年同期",
  end: "期末",
  begin: "期初",
  derived: "推算方式",
  note: "说明",
  not_reported_treated_as_zero: "未申报（按 0 计）",
  effective_tax_rate: "Effective Tax Rate",
  nopat: "NOPAT",
  avg_invested_capital: "Average Invested Capital",
};

// standardize.py 的取值方式；reported（直接申报值）不额外标注
const METHOD_LABELS: Record<string, string> = {
  reported_3m: "申报的单季值",
  ytd_diff: "年初至今累计值差分",
  ytd_minus_quarters: "累计值减前几季",
  fy_minus_9m: "全年减前三季累计",
  fy_minus_q123: "全年减 Q1–Q3 推算 Q4",
  sum_4q: "最近 4 个单季加总",
  sum_of_tags: "多个标签加总",
};

const META_KEYS =new Set(["value", "period_end", "tags", "accessions", "method", "restated", "prior_values"]);

function fmtNumber(key: string, v: number): string {
  if (key === "effective_tax_rate") return `${(v * 100).toFixed(1)}%`;
  if (Math.abs(v) >= 1e6) return `${formatMoney(v)}（${v.toLocaleString("en-US")} USD）`;
  return v.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

function AccessionLinks({ accessions, sources }: { accessions: string[]; sources: Record<string, SourceFiling> }) {
  return (
    <>
      {accessions.map((a) => {
        const s = sources[a];
        return (
          <span key={a} className="mr-2">
            {s?.url ? (
              <a href={s.url} target="_blank" rel="noreferrer" className="break-all text-good underline">
                {s.form ? `${s.form} ${s.filing_date}` : a}
              </a>
            ) : a}
          </span>
        );
      })}
    </>
  );
}

function Node({ name, value, sources }: { name: string; value: unknown; sources: Record<string, SourceFiling> }) {
  const tr = useTranslation();
  const metricLabel = useMetricLabel();
  const label = KEY_LABELS[name] ?? metricLabel(name) ?? name;
  if (value === null || value === undefined) return null;
  if (typeof value === "number") {
    return (
      <li>
        <span className="text-muted">{tr(label)}{tr("：")}</span>
        <span className="num">{fmtNumber(name, value)}</span>
      </li>
    );
  }
  if (typeof value === "string" || typeof value === "boolean") {
    return (
      <li>
        <span className="text-muted">{tr(label)}{tr("：")}</span>
        {String(value)}
      </li>
    );
  }
  if (Array.isArray(value)) {
    return (
      <li>
        <span className="text-muted">{tr(label)}{tr("：")}</span>
        {value.join("、")}
      </li>
    );
  }
  const obj = value as Record<string, unknown>;
  const children = Object.entries(obj).filter(([k]) => !META_KEYS.has(k));
  return (
    <li>
      <span className="font-medium">{tr(label)}</span>
      {typeof obj.value === "number" && <span className="num">{tr("：")}{fmtNumber(name, obj.value)}</span>}
      {typeof obj.period_end === "string" && <span className="text-muted">{tr("（期末")} {obj.period_end}{tr("）")}</span>}
      {Array.isArray(obj.tags) && (
        <div className="break-all font-mono text-[11px] text-muted">{(obj.tags as string[]).join(" + ")}</div>
      )}
      {Array.isArray(obj.accessions) && (
        <div>
          <span className="text-muted">{tr("申报：")}</span>
          <AccessionLinks accessions={obj.accessions as string[]} sources={sources} />
          {typeof obj.method === "string" && METHOD_LABELS[obj.method] ? (
            <span className="text-muted">{tr("（")}{tr(METHOD_LABELS[obj.method])}{tr("）")}</span>
          ) : null}
        </div>
      )}
      {obj.restated === true && (
        <div className="text-bad">
          {tr("已重述，历史值：")}{(obj.prior_values as number[] | undefined)?.map((v) => formatMoney(v)).join("、")}
        </div>
      )}
      {children.length > 0 && (
        <ul className="ml-3 mt-1 space-y-1 border-l border-line pl-2">
          {children.map(([k, v]) => (
            <Node key={k} name={k} value={v} sources={sources} />
          ))}
        </ul>
      )}
    </li>
  );
}

export default function SourceDetails({ inputs, sources }: { inputs: Inputs; sources: Record<string, SourceFiling> }) {
  const tr = useTranslation();
  // 报表科目本身的 inputs 是扁平的（tags / accessions 在顶层），整体作为一个节点显示
  if ("tags" in inputs || "accessions" in inputs) {
    return (
      <ul className="space-y-1 text-xs">
        <Node name={tr("XBRL 取数")} value={inputs} sources={sources} />
      </ul>
    );
  }
  return (
    <ul className="space-y-1 text-xs">
      {Object.entries(inputs).map(([k, v]) => (
        <Node key={k} name={k} value={v} sources={sources} />
      ))}
    </ul>
  );
}
