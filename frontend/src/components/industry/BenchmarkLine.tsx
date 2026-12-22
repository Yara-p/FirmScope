import { useTranslation } from "../../i18n/language";
import type { Unit } from "../../lib/companyInfo";
import { formatValue } from "../../lib/format";
import { STATUS_CLASS, type Benchmark } from "../../lib/industry";

/** 指标卡上的行业比较：主基准值 + 判断（优势 / 中性 / 劣势） */
export function BenchmarkLine({ b, unit }: { b: Benchmark; unit: Unit }) {
  const tr = useTranslation();
  const primary = b.refs.find((r) => r.source === b.basis && r.value !== null) ?? b.refs.find((r) => r.value !== null);
  if (!primary && b.basis !== "threshold") {
    return <div className="text-[11px] text-muted">{tr("行业：")}{tr(b.unavailable_reason ?? "暂无")}</div>;
  }
  return (
    <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11px] text-muted">
      {primary && (
        <span>
          {tr("行业")} <span className="num text-ink">{tr(formatValue(primary.value, unit))}</span>
          <span className="ml-0.5">{tr("（")}{tr(primary.source_label)}{tr("）")}</span>
        </span>
      )}
      {b.status && (
        <span className={`rounded px-1 py-px font-medium ${STATUS_CLASS[b.status]}`} title={b.rule ?? undefined}>
          {tr(b.status_label)}
        </span>
      )}
      {b.basis === "threshold" && <span>{b.rule}</span>}
    </div>
  );
}

/** ⓘ 展开里的完整行业基准：所有来源、口径、期间 */
export function BenchmarkDetail({ b, unit }: { b: Benchmark; unit: Unit }) {
  const tr = useTranslation();
  if (b.refs.length === 0) return null;
  return (
    <div>
      <div className="text-[11px] text-muted">{tr("行业基准")}</div>
      <ul className="space-y-1">
        {b.refs.map((r) => (
          <li key={r.source}>
            <span className="num font-medium">{tr(formatValue(r.value, unit))}</span>
            <span className="ml-1">
              {tr(r.source_label)}
              {r.industry && ` · ${r.industry}`}
              {r.dataset && ` · ${r.dataset.period}`}
            </span>
            {r.value === null && <span className="ml-1 text-muted">{tr(r.unavailable_reason)}</span>}
            <div className="text-muted">{r.note}</div>
          </li>
        ))}
      </ul>
      {b.company_value && (
        <div className="mt-1 text-muted">
          {tr("比较值：")}{tr(formatValue(b.company_value.value, unit))}{tr("（")}{tr(b.company_value.label)}{tr("）")}
          {b.explain && ` · ${b.explain}`}
        </div>
      )}
    </div>
  );
}
