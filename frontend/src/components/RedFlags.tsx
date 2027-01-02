import MetricInfo from "./MetricInfo";
import { useTranslation, ruleText } from "../i18n/language";
import { formatMoney } from "../lib/format";
import { useInfoOpen } from "./InfoExpand";
import { useState } from "react";
import type { FlagStatus, RedFlag, SourceFiling } from "../lib/companyInfo";
import { useMetricLabel } from "../lib/names";
import { CitationList } from "./Citations";
import type { FlagReasoning, SummaryValue } from "../lib/research";
import { Filled } from "./research/SummaryModules";
import SourceDetails from "./SourceDetails";
import { InfoButton } from "./valuation/Section";

// 状态同时用颜色和文字（SPEC 8.3-5、12）：警示 = 橙，关注 = 橙色描边，正常 = 蓝，不适用 / 暂无数据 = 灰
const BADGE: Record<FlagStatus, string> = {
  alert: "bg-bad text-white",
  watch: "border border-bad bg-bad-soft text-bad",
  ok: "bg-good-soft text-good",
  not_applicable: "border border-line bg-card text-neutral",
  unavailable: "bg-neutral-soft text-neutral",
};
const ICON: Record<FlagStatus, string> = { alert: "▲", watch: "●", ok: "✓", not_applicable: "○", unavailable: "–" };

function fmtEvidence(metricId: string, v: number): string {
  if (metricId.endsWith("_yoy") || metricId.endsWith("_change") || metricId.endsWith("_to_assets")) {
    return `${(v * 100).toFixed(1)}%`;
  }
  return formatMoney(v);
}

function FlagRow({
  flag,
  sources,
  reason,
  values,
}: {
  flag: RedFlag;
  sources: Record<string, SourceFiling>;
  reason?: FlagReasoning;
  values?: Record<string, SummaryValue>;
}) {
  const tr = useTranslation();
  const [open, toggleOpen] = useInfoOpen();
  const metricLabel = useMetricLabel();
  return (
    <li className="py-3">
      <div className="flex flex-wrap items-start gap-3">
        <span className={`inline-flex w-20 shrink-0 items-center justify-center gap-1 rounded px-2 py-0.5 text-xs font-medium ${BADGE[flag.status]}`}>
          <span aria-hidden>{ICON[flag.status]}</span>
          {tr(flag.status_label)}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-1">
            <span className="text-sm font-medium">{tr(flag.name)}</span>
            <InfoButton open={open} onClick={toggleOpen} title={tr("规则、依据与出处")} />
          </div>
          {reason ? (
            <>
              <p className="text-sm leading-6">
                <Filled text={reason.reasoning} values={values ?? {}} />
              </p>
              {reason.impact && (
                <p className="text-sm leading-6">
                  <span className="mr-1 font-medium text-bad">{tr("影响")}</span>
                  <Filled text={reason.impact} values={values ?? {}} />
                </p>
              )}
            </>
          ) : (
            <div className="text-sm">{tr(flag.summary)}</div>
          )}
          {open && (
            <div className="mt-1 space-y-0.5 text-xs text-muted">
              {reason && <div>{tr("结果：")}{tr(flag.summary)}</div>}
              {flag.rule && <div>{tr("规则：")}{ruleText(flag.id, flag.rule)}</div>}
            </div>
          )}
          {open && flag.citations.length > 0 && (
            <div className="mt-2 border-t border-line pt-2">
              <CitationList citations={flag.citations} />
            </div>
          )}
          {open && flag.evidence.length > 0 && (
            <ul className="mt-2 space-y-2 border-t border-line pt-2">
              {flag.evidence.map((e) => (
                <li key={`${e.metric_id}-${e.fiscal_year}`} className="text-xs">
                  <div>
                    <span className="float-right"><MetricInfo id={e.metric_id} label={tr(metricLabel(e.metric_id)??e.metric_id)}/></span><span className="font-medium">{tr(metricLabel(e.metric_id) ?? e.metric_id)}</span> FY{e.fiscal_year}{tr("：")}
                    {e.value === null ? (
                      <span className="text-muted">{tr("暂无（")}{tr(e.unavailable_reason)}{tr("）")}</span>
                    ) : (
                      <span className="num">{fmtEvidence(e.metric_id, e.value)}</span>
                    )}
                  </div>
                  {e.inputs && (
                    <div className="ml-3 mt-1">
                      <SourceDetails inputs={e.inputs} sources={sources} />
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </li>
  );
}

// 用户 2026-12-03：只显示有问题的项（警示 / 关注），正常和不适用的收起
export default function RedFlags({
  flags,
  sources,
  reasoning,
  values,
}: {
  flags: RedFlag[];
  sources: Record<string, SourceFiling>;
  /** 每条红旗的 LLM 推理（与财务小结同一次调用生成；数字由占位符从 XBRL 填入） */
  reasoning?: Record<string, FlagReasoning>;
  values?: Record<string, SummaryValue>;
}) {
  const tr = useTranslation();
  const [showAll, setShowAll] = useState(false);
  const problems = flags.filter((f) => f.status === "alert" || f.status === "watch");
  const rest = flags.length - problems.length;
  const shown = showAll ? flags : problems;
  return (
    <div className="rounded-lg border border-line bg-card px-4">
      {shown.length > 0 ? (
        <ul className="divide-y divide-line">
          {shown.map((f) => (
            <FlagRow key={f.id} flag={f} sources={sources} reason={reasoning?.[f.id]} values={values} />
          ))}
        </ul>
      ) : (
        <div className="py-3 text-sm">
          <span className="text-good">✓</span> {tr("未发现红旗")}
        </div>
      )}
      {rest > 0 && (
        <div className="border-t border-line py-2 text-xs text-muted">
          {tr(showAll ? "" : `另有 ${rest} 项检查正常或不适用。`)}
          <button type="button" onClick={() => setShowAll((v) => !v)} className="ml-1 text-good hover:underline">
            {tr(showAll ? "只看问题项" : "查看全部")}
          </button>
          {flags[0]?.as_of_fiscal_year && <span className="ml-2">{tr("评估期 FY")}{flags[0].as_of_fiscal_year}</span>}
        </div>
      )}
    </div>
  );
}
