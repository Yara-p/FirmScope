import {guide} from "../metric-guide";
import {useLanguage} from "../i18n/language";
import MetricInfo from "./MetricInfo";
import { useTranslation } from "../i18n/language";
import { Fragment, useState } from "react";
import type { CompanyInfo, SourceFiling } from "../lib/companyInfo";
import { formatChange, formatValue, moneyScale, upDown } from "../lib/format";
import SourceDetails from "./SourceDetails";
import CheckBadge from "./CheckBadge";

type Financials = NonNullable<CompanyInfo["financials"]>;

export default function FinancialTable({ data, sources }: { data: Financials; sources: Record<string, SourceFiling> }) {
  const tr = useTranslation();
  const en = useLanguage()==="en";
  const [openRow, setOpenRow] = useState<string | null>(null);
  // 金额行统一用表头的单位；EPS、股数这类非金额行按自己的单位显示（如 $13.64、7.47B shares）
  const scale = moneyScale(data.rows.filter((r) => r.unit === "USD").flatMap((r) => r.cells.map((c) => c.value)));
  const digits = scale.divisor === 1e9 ? 1 : 0;

  return (
    <div className="overflow-x-auto rounded-lg border border-line bg-card">
      <table className="w-max min-w-full text-sm sm:w-full sm:min-w-[560px]">
        <thead>
          <tr className="border-b border-line text-xs text-muted">
            {/* 手机：科目名列冻结在左侧，横向滑动只滑数字 */}
            <th className="sticky left-0 z-10 bg-card px-4 py-2 text-left font-normal max-sm:w-32 max-sm:px-2">{tr(scale.label)}{tr("（GAAP，财年）")}</th>
            {data.years.map((y) => (
              <th key={y} className="num px-4 py-2 text-right font-medium text-ink">
                FY{y}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((row, i) => (
            <Fragment key={row.metric_id}>
              {row.group && row.group !== data.rows[i - 1]?.group && (
                <tr className="border-b border-line bg-page/60">
                  <td colSpan={data.years.length + 1} className="px-4 py-1 text-[11px] font-medium tracking-wide text-muted">
                    {tr(row.group)}
                  </td>
                </tr>
              )}
              <tr className="border-b border-line last:border-0">
                <td className="sticky left-0 z-10 bg-card px-4 py-2 max-sm:max-w-32 max-sm:px-2">
                  <div className="flex items-start justify-between gap-1"><button
                    type="button"
                    className="text-left hover:underline"
                    onClick={() => setOpenRow(openRow === row.metric_id ? null : row.metric_id)}
                    aria-expanded={openRow === row.metric_id}
                    title={tr("查看口径与出处")}
                  >
                    {tr(row.name_en)}
                  </button><MetricInfo id={row.metric_id} label={tr(row.name_en)}/></div>
                </td>
                {row.cells.map((c) => {
                  const ud = upDown(c.yoy.value);
                  return (
                    <td key={c.fiscal_year} className="px-4 py-2 text-right align-top max-sm:px-2.5">
                      {c.value === null ? (
                        <span className="text-xs text-muted" title={tr(c.unavailable_reason ?? "")}>
                          {tr("暂无数据（")}{tr(c.unavailable_reason)}{tr("）")}
                        </span>
                      ) : (
                        <div className="num flex items-baseline justify-end gap-0.5 font-medium">
                          <CheckBadge check={c.check} align="right" />
                          {row.unit === "USD"
                            ? (c.value / scale.divisor).toLocaleString("en-US", {
                                minimumFractionDigits: digits,
                                maximumFractionDigits: digits,
                              })
                            : tr(formatValue(c.value, row.unit))}
                        </div>
                      )}
                      <div className={`num text-xs ${ud.cls}`}>
                        {c.yoy.value === null ? "—" : `${ud.arrow} ${formatChange(c.yoy).replace(/^[+−]/, "")}`}
                      </div>
                    </td>
                  );
                })}
              </tr>
              {openRow === row.metric_id && (
                <tr className="border-b border-line bg-page/60">
                  <td colSpan={data.years.length + 1} className="px-4 py-3">
                    <div className="mb-2 text-xs">
                      <span className="text-muted">{tr("公式：")}</span>
                      {row.metric_id==="ebitda"?guide.ebitda[en?0:1]:tr(row.formula)}{tr("；同比 = 本期 / 上年 − 1（上年 ≤ 0 时不计算）")}
                    </div>
                    <div className="grid gap-4 md:grid-cols-3">
                      {row.cells.map((c) => (
                        <div key={c.fiscal_year}>
                          <div className="num mb-1 text-xs font-medium">FY{c.fiscal_year}</div>
                          {c.inputs ? (
                            <SourceDetails inputs={c.inputs} sources={sources} />
                          ) : (
                            <div className="text-xs text-muted">{tr(c.unavailable_reason)}</div>
                          )}
                        </div>
                      ))}
                    </div>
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
