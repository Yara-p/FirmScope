import { useTranslation } from "../../i18n/language";
import { useState } from "react";
import { citationLabel } from "../Citations";
import { SENIORITY_LABEL, type BondRow } from "../../lib/credit";

// 债券清单（债务附注 / XBRL，规则解析）+ 单只债券分析。价格只有手动输入的报价；没输入时按面值 100 估算并注明。

const SOURCE_LABEL: Record<BondRow["source"], string> = { xbrl: "XBRL", table: "附注表格", llm: "LLM 抽取，待核对" };
// 本地日期（toISOString 是 UTC，晚上会变成明天，被后端“不能晚于今天”拒绝）
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

function maturityText(b: BondRow): string {
  if (b.maturity_date) return b.maturity_date;
  if (b.maturity_year === null) return "—";
  return b.maturity_year_max && b.maturity_year_max !== b.maturity_year ? `${b.maturity_year}–${b.maturity_year_max}` : `${b.maturity_year}`;
}

function couponText(b: BondRow): string {
  if (b.coupon === null) return b.rate_type === "floating" ? "浮动" : "—";
  const f = (x: number) => (x * 100).toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
  return b.coupon_max !== null && b.coupon_max !== b.coupon ? `${f(b.coupon)}–${f(b.coupon_max)}` : f(b.coupon);
}

function signed(v: number | undefined) {
  if (v === undefined) return <span className="text-muted">—</span>;
  return <span className={v >= 0 ? "text-up" : "text-down"}>{`${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%`}</span>;
}

function PriceCell({
  b,
  onSave,
  onClear,
}: {
  b: BondRow;
  onSave: (price: number, date: string) => Promise<void>;
  onClear: () => Promise<void>;
}) {
  const tr = useTranslation();
  const [edit, setEdit] = useState(false);
  const [price, setPrice] = useState(b.manual_price ? String(b.manual_price.price) : "");
  const [date, setDate] = useState(b.manual_price?.date ?? today());
  const [err, setErr] = useState<string | null>(null);
  if (b.analysis?.matured) return <span className="text-muted">{tr("已到期")}</span>;
  if (!edit) {
    return (
      <button type="button" className="text-left hover:text-good" onClick={() => setEdit(true)} title={tr("输入券商报价（% 面值）")}>
        {b.manual_price ? (
          <span className="num">
            {b.manual_price.price.toFixed(2)}
            <span className="ml-1 text-[11px] text-muted">{b.manual_price.date}</span>
          </span>
        ) : (
          <span className="text-muted">{tr("输入报价")}</span>
        )}
      </button>
    );
  }
  const save = () => {
    const p = Number(price);
    if (!Number.isFinite(p) || p <= 0 || p > 300) return setErr("价格为面值的 %（0–300）");
    onSave(p, date)
      .then(() => setEdit(false))
      .catch((e: Error) => setErr(e.message));
  };
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-1">
        <input
          className="num w-16 rounded border border-line px-1 py-0.5"
          value={price}
          inputMode="decimal"
          placeholder="98.50"
          onChange={(e) => setPrice(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && save()}
          autoFocus
        />
        <input type="date" className="rounded border border-line px-1 py-0.5" value={date} max={today()} onChange={(e) => setDate(e.target.value)} />
      </div>
      <div className="flex gap-2">
        <button type="button" className="text-good" onClick={save}>
          {tr("保存")}
        </button>
        {b.manual_price && (
          <button type="button" className="text-muted" onClick={() => onClear().then(() => setEdit(false)).catch((e: Error) => setErr(e.message))}>
            {tr("清除")}
          </button>
        )}
        <button type="button" className="text-muted" onClick={() => setEdit(false)}>
          {tr("取消")}
        </button>
      </div>
      {err && <span className="text-bad">{err}</span>}
    </div>
  );
}

export default function BondTable({
  rows,
  onSave,
  onClear,
}: {
  rows: BondRow[];
  onSave: (id: number, price: number, date: string) => Promise<void>;
  onClear: (id: number) => Promise<void>;
}) {
  const tr = useTranslation();
  // 已到期的不显示；口径说明收在表头 title 和板块 ⓘ 里
  const list = rows.filter((r) => !r.analysis?.matured);
  return (
    <div>
      <div className="max-h-[32rem] overflow-auto rounded-xl border border-line bg-card">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-card text-muted">
            <tr className="border-b border-line text-left">
              <th className="px-2 py-1.5 font-normal">{tr("债券")}</th>
              <th className="px-2 py-1.5 font-normal" title={tr("年票息率")}>Coupon（%）</th>
              <th className="px-2 py-1.5 font-normal" title={tr("只有到期年份的按年中估算")}>Maturity</th>
              <th className="px-2 py-1.5 text-right font-normal">Principal（$B）</th>
              <th className="px-2 py-1.5 font-normal">Seniority</th>
              <th className="px-2 py-1.5 font-normal" title={tr("券商报价，面值的 %；没有免费的个券成交价")}>{tr("报价（% 面值）")}</th>
              <th className="px-2 py-1.5 text-right font-normal" title={tr("按报价计算；没有报价不算")}>YTM（%）</th>
              <th className="px-2 py-1.5 text-right font-normal" title={tr("YTM − 同期限国债；没有报价不算")}>Spread（bp）</th>
              <th className="px-2 py-1.5 text-right font-normal" title={tr("修正久期；* = 没有报价，按面值 100 估算")}>{tr("Duration（年）")}</th>
              <th className="px-2 py-1.5 text-right font-normal" title={tr("收益率 +1%（利率上升）时价格变化")}>{tr("利率 +1%（价格）")}</th>
              <th className="px-2 py-1.5 text-right font-normal" title={tr("利差 +2%（信用恶化）时价格变化")}>{tr("利差 +2%（价格）")}</th>
            </tr>
          </thead>
          <tbody>
            {list.map((b) => {
              const a = b.analysis;
              const live = a && !a.matured;
              return (
                <tr key={b.id} className="border-b border-line/60 align-top last:border-0">
                  <td className="max-w-[18rem] px-2 py-1.5" title={tr(b.citations.length ? `出处：${b.citations.map(citationLabel).join("；")}` : undefined)}>
                    <div>{b.name}</div>
                    <div className="truncate text-[11px] text-muted" title={tr(b.guaranteed_by ? `担保：${b.guaranteed_by}` : undefined)}>
                      {[b.issuer, b.guaranteed_by && "有担保人", SOURCE_LABEL[b.source]].filter(Boolean).join(" · ")}
                    </div>
                  </td>
                  <td className="num px-2 py-1.5">{couponText(b)}</td>
                  <td className="num px-2 py-1.5">{maturityText(b)}</td>
                  <td className="num px-2 py-1.5 text-right">{b.principal === null ? "—" : (b.principal / 1e9).toFixed(2)}</td>
                  <td className="px-2 py-1.5">
                    <span className={b.seniority === "unknown" ? "text-muted" : ""}>{SENIORITY_LABEL[b.seniority] ?? b.seniority}</span>
                    {b.seniority === "unknown" && b.class_label && <div className="text-[11px] text-muted">{tr("按")} {b.class_label} {tr("计")}</div>}
                  </td>
                  <td className="px-2 py-1.5">
                    <PriceCell key={`${b.id}-${b.manual_price?.price ?? ""}`} b={b} onSave={(p, d) => onSave(b.id, p, d)} onClear={() => onClear(b.id)} />
                  </td>
                  <td className="num px-2 py-1.5 text-right">
                    {live && !a.assumed_par && a.ytm !== undefined ? (a.ytm * 100).toFixed(2) : "—"}
                  </td>
                  <td className="num px-2 py-1.5 text-right">{live && !a.assumed_par && a.spread != null ? Math.round(a.spread * 10000) : "—"}</td>
                  <td className="num px-2 py-1.5 text-right">{live && a.modified_duration !== undefined ? a.modified_duration.toFixed(1) : "—"}
                    {live && a.assumed_par && <span className="text-muted" title={tr("没有报价，按面值 100 估算")}>*</span>}</td>
                  <td className="num px-2 py-1.5 text-right">{live ? signed(a.rate_up) : "—"}</td>
                  <td className="num px-2 py-1.5 text-right">{live ? signed(a.spread_up) : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
