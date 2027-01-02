import { useTranslation } from "../i18n/language";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Cell, Unit } from "../lib/companyInfo";
import { formatShort } from "../lib/format";

// 5 年 FY 迷你趋势：直线段折线图（不平滑，用户 2026-12-03），颜色按同比涨跌（绿涨红跌，与卡片上的同比标签一致）；缺数据的年份断开不连线
export default function Sparkline({ trend, unit, direction, hideYears }: { trend: Cell[]; unit: Unit; direction?: number | null; hideYears?: boolean }) {
  const tr = useTranslation();
  const data = trend.map((c) => ({ fy: `FY${c.fiscal_year}`, value: c.value, reason: c.unavailable_reason }));
  const lastIndex = data.length - 1;
  if (!data.some((d) => d.value !== null)) return <div className="flex h-14 items-center text-xs text-muted">{tr("近 5 年暂无数据")}</div>;
  const color = direction == null || direction === 0 ? "var(--color-neutral)" : direction > 0 ? "var(--color-up)" : "var(--color-down)";

  return (
    <div className="w-full" aria-label={tr(`近 5 个财年趋势：${data.map((d) => `${d.fy} ${formatShort(d.value, unit)}`).join("，")}`)}>
      <div className="h-14">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 6, right: 6, bottom: 2, left: 6 }}>
          <CartesianGrid vertical={false} stroke="var(--color-line)" strokeDasharray="2 3" />
          <XAxis dataKey="fy" hide />
          <YAxis hide domain={["auto", "auto"]} />
          <Tooltip
            cursor={{ stroke: "var(--color-line)" }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as (typeof data)[number];
              return (
                <div className="rounded border border-line bg-card px-2 py-1 text-xs shadow-sm">
                  <span className="text-muted">{p.fy}{tr("：")}</span>
                  <span className="num">{tr(p.value === null ? `暂无（${p.reason}）` : formatShort(p.value, unit))}</span>
                </div>
              );
            }}
          />
          <Line
            type="linear"
            dataKey="value"
            stroke={color}
            strokeWidth={2}
            isAnimationActive={false}
            connectNulls={false}
            dot={(props: { cx?: number; cy?: number; index?: number }) =>
              props.cx != null && props.cy != null ? (
                <circle
                  key={`d${props.index}`}
                  cx={props.cx}
                  cy={props.cy}
                  r={props.index === lastIndex ? 3.5 : 2.5}
                  fill={props.index === lastIndex ? color : "var(--color-card)"}
                  stroke={color}
                  strokeWidth={props.index === lastIndex ? 2 : 1.5}
                />
              ) : (
                <g key={`d${props.index}`} />
              )
            }
            activeDot={{ r: 3.5, fill: color, stroke: "var(--color-card)", strokeWidth: 2 }}
          />
        </LineChart>
      </ResponsiveContainer>
      </div>
      {!hideYears && <div className="num -mt-0.5 flex justify-between text-[10px] text-muted">
        <span>{data[0]?.fy}</span>
        <span>{data[lastIndex]?.fy}</span>
      </div>}
    </div>
  );
}
