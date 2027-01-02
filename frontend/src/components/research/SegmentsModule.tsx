import {useLanguage} from "../../i18n/language";
import MetricInfo from "../MetricInfo";
import { useTranslation } from "../../i18n/language";
import { useInfoOpen } from "../InfoExpand";
import { InfoButton } from "../valuation/Section";
import { Expandable, ExpandScope } from "./Expand";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { formatMoney, moneyScale } from "../../lib/format";
import type { FilingRef, Ratio, SegmentGroup, SegmentItem, Segments } from "../../lib/research";

// 业务板块（SPEC 8.3-2）：数字来自该 10-K 的 XBRL 实例（分部 / 产品 / 地区维度），文字说明来自 LLM。
// 用户 2026-12-03：饼图展示占比，少文字多可视化；原文 / XBRL 没有的项直接不显示；
// 标明是产品还是服务；图中已写 Revenue 的不再另加占比说明；每项可展开看“是什么、什么功能、原文亮点”。

const PALETTE = ["#2563eb", "#0ea5e9", "#14b8a6", "#8b5cf6", "#f59e0b", "#ec4899", "#64748b", "#84cc16", "#06b6d4", "#a3a3a3"];

function pct(r: Ratio | number | null, signed = false): string {
  const v = typeof r === "number" || r === null ? r : r.value;
  if (v === null) return "—";
  const x = v * 100;
  return `${signed && x > 0 ? "+" : ""}${x.toFixed(1)}%`;
}

function Change({ r }: { r: Ratio }) {
  if (r.value === null) return null;
  const up = r.value >= 0;
  return (
    <span className={`num text-xs font-medium ${up ? "text-up" : "text-down"}`}>
      {up ? "▲" : "▼"} {pct(Math.abs(r.value))}
    </span>
  );
}

function Donut({ group, size = 180, total }: { group: SegmentGroup; size?: number; total?: string }) {
  const tr = useTranslation();
  const data = group.items.map((s, i) => ({ name: tr(s.name), value: s.share.value ?? 0, color: PALETTE[i % PALETTE.length] }));
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie
            data={data}
            dataKey="value"
            nameKey="name"
            innerRadius="62%"
            outerRadius="100%"
            paddingAngle={1.5}
            stroke="none"
            isAnimationActive={false}
          >
            {data.map((d) => (
              <Cell key={d.name} fill={d.color} />
            ))}
          </Pie>
          <Tooltip
            content={({ active, payload }) =>
              active && payload?.length ? (
                <div className="rounded border border-line bg-card px-2 py-1 text-xs shadow-sm">
                  {payload[0].name}{tr("：")}<span className="num">{pct(payload[0].value as number)}</span>
                </div>
              ) : null
            }
          />
        </PieChart>
      </ResponsiveContainer>
      {total && (
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-[11px] text-muted">{tr("Revenue")}</span>
          <span className="num text-sm font-bold">{total}</span>
        </div>
      )}
    </div>
  );
}

const KIND: Record<string, { label: string; cls: string }> = {
  product: { label: "产品", cls: "bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300" },
  service: { label: "服务", cls: "bg-teal-50 text-teal-700" },
  mixed: { label: "产品 + 服务", cls: "bg-neutral-soft text-muted" },
};

function Detail({ item }: { item: SegmentItem }) {
  const d = item.description;
  if (!d || (!d.text && !d.main_offerings?.length && !d.highlights?.length)) return null;
  return (
    <div className="space-y-1.5">
      {d.text && <div>{d.text}</div>}
      {d.main_offerings?.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {d.main_offerings.map((o) => (
            <span key={o} className="rounded-full bg-neutral-soft px-2 py-px text-[11px] text-ink">
              {o}
            </span>
          ))}
        </div>
      )}
      {(d.highlights?.length ?? 0) > 0 && (
        <ul className="space-y-0.5">
          {d.highlights!.map((h) => (
            <li key={h} className="flex gap-1.5 text-xs">
              <span className="text-up">★</span>
              <span>{h}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ItemRow({ item, color, scale }: { item: SegmentItem; color: string; scale: ReturnType<typeof moneyScale> }) {
  const tr = useTranslation();
  const kind = item.description?.kind ? KIND[item.description.kind] : null;
  const detail = <Detail item={item} />;
  return (
    <li className="py-2">
      <Expandable
        body={item.description ? detail : null}
        head={() => (
          <span className="grid grid-cols-[auto_1fr_auto] items-center gap-x-3">
            <span className="h-3 w-3 rounded-sm" style={{ background: color }} />
            <span className="min-w-0">
              <span className="flex flex-wrap items-center gap-x-2">
                <span className="text-sm font-medium" title={item.name}>{tr(item.name)}</span>
                {kind && <span className={`rounded px-1.5 py-px text-[10px] ${kind.cls}`}>{tr(kind.label)}</span>}
                {item.needs_review && <span className="rounded bg-bad-soft px-1.5 text-[11px] text-bad">{tr("LLM 抽取，待核对")}</span>}
              </span>
              <span className="mt-1 block h-1.5 overflow-hidden rounded-full bg-neutral-soft">
                <span className="block h-full rounded-full" style={{ width: `${(item.share.value ?? 0) * 100}%`, background: color }} />
              </span>
            </span>
            <span className="text-right">
              <span className="num block text-sm font-bold text-ink">{pct(item.share)}</span>
              <span className="flex items-center justify-end gap-2">
                {item.revenue && <span className="num text-xs text-muted">{formatMoney(item.revenue.value, scale)}</span>}
                <Change r={item.yoy} />
              </span>
              {item.margin.value !== null && (
                <span className="num block text-[11px] text-muted">{tr("Operating Margin")} {pct(item.margin)}</span>
              )}
            </span>
          </span>
        )}
      />
    </li>
  );
}

/** 一个维度一张卡：饼图 + 可展开的逐项列表 */
function GroupCard({ group, title, filing, size = 180 }: { group: SegmentGroup; title: string; filing: FilingRef; size?: number }) {
  const tr = useTranslation();
  const en=useLanguage()==="en";
  const values = group.items.map((s) => s.revenue?.value ?? null);
  const scale = moneyScale(values);
  const total = values.reduce<number>((a, v) => a + (v ?? 0), 0);
  const hasDetail = group.items.some((s) => s.description);
  return (
    <ExpandScope>
      {(toggle) => (
        <div className="rounded-lg border border-line bg-card p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
            <span>
              <span className="font-medium text-ink">{title}</span> · FY{filing.fiscal_year}{tr("（截至")} {group.period_end}{tr("）")}
            </span>
            <div className="ml-auto flex flex-wrap items-center gap-2">
              {([["revenue","Revenue"],["segment",en?"Share":"占比"],["revenue_yoy",en?"YoY":"同比"],["operating_margin","Operating Margin"]]).map(([id,label])=>
                (id!=="operating_margin"||group.items.some(s=>s.margin.value!==null))&&<span key={id}>{tr(label)}<MetricInfo id={id} label={tr(label)}/></span>)}
            </div>
            {hasDetail && toggle}
          </div>
          <div className="flex flex-col items-center gap-6 md:flex-row md:items-start">
            {group.complete && <Donut group={group} size={size} total={total ? formatMoney(total, scale) : undefined} />}
            <ul className="w-full flex-1 divide-y divide-line">
              {group.items.map((s, i) => (
                <ItemRow key={s.member} item={s} color={PALETTE[i % PALETTE.length]} scale={scale} />
              ))}
            </ul>
          </div>
          <div className="mt-2">
            <XbrlSources group={group} filing={filing} />
          </div>
        </div>
      )}
    </ExpandScope>
  );
}

function SmallGroup({ group, title }: { group: SegmentGroup; title: string }) {
  const tr = useTranslation();
  const en=useLanguage()==="en";
  if (!group.complete) return null;
  return (
    <div className="flex items-center gap-4 rounded-lg border border-line bg-card p-4">
      <Donut group={group} size={110} />
      <div className="min-w-0 flex-1">
        <div className="mb-1 text-xs font-medium text-muted">{title} · {tr("Revenue")}<MetricInfo id="revenue" label={tr("Revenue")}/><MetricInfo id="segment" label={en?"Share":"占比"}/><MetricInfo id="revenue_yoy" label={en?"YoY":"同比"}/></div>
        <ul className="space-y-0.5 text-xs">
          {group.items.map((s, i) => (
            <li key={s.member} className="flex items-center gap-1.5">
              <span className="h-2 w-2 shrink-0 rounded-sm" style={{ background: PALETTE[i % PALETTE.length] }} />
              <span className="truncate">{tr(s.name)}</span>
              <span className="num ml-auto pl-2 font-medium">{pct(s.share)}</span>
              <span className="w-14 text-right">
                <Change r={s.yoy} />
              </span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function XbrlSources({ group, filing }: { group: SegmentGroup; filing: FilingRef }) {
  const tr = useTranslation();
  const [open, toggleOpen] = useInfoOpen();
  return (
    <div className="text-[11px] text-muted">
      <InfoButton open={open} onClick={toggleOpen} title={tr("口径与数据出处")} />
      {open && (
        <ul className="mt-1 space-y-0.5">
          <li>{tr("占比 = 该项 Revenue / 各项合计（= 合并 Revenue）；同比 = 本期 / 上年 − 1；Operating Margin = 分部 Operating Income / 分部 Revenue")}</li>
          {group.items.map((s) => (
            <li key={s.member}>
              {tr(s.name)}{tr("：")}us-gaap:{s.revenue?.concept}{tr("，")}{s.revenue?.period_start}–{s.revenue?.period_end}{tr("，维度成员")} {s.member}
            </li>
          ))}
          <li>
            {tr("申报：")}{filing.form} {filing.filing_date}
          </li>
        </ul>
      )}
    </div>
  );
}

export default function SegmentsModule({ segments }: { segments: Segments }) {
  const tr = useTranslation();
  const p = segments.primary;
  if (!p) return <div className="text-sm text-muted">{tr("暂无数据：该 10-K 的 XBRL 中没有分部、产品或地区维度的 Revenue。")}</div>;
  const isProductAxis = p.axis === "srt:ProductOrServiceAxis";
  const product = segments.product && segments.product.axis !== p.axis && segments.product.complete ? segments.product : null;
  const geo = segments.geography && segments.geography.axis !== p.axis && segments.geography.complete ? segments.geography : null;
  return (
    <div className="space-y-3">
      <GroupCard group={p} title={tr(isProductAxis ? "按产品 / 服务" : `按${p.axis_label}`)} filing={segments.filing} />
      {product && <GroupCard group={product} title={tr("按产品 / 服务")} filing={segments.filing} size={150} />}
      {geo && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <SmallGroup group={geo} title={tr("地区")} />
        </div>
      )}
    </div>
  );
}
