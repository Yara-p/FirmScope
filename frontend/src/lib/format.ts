import type { Change, Direction, Unit } from "./companyInfo";

// 数值格式（SPEC 12）：金额按 billion / million USD（用户 2026-12-03：单位用英文），比率显示 %

export type MoneyScale = { divisor: number; label: string; suffix: string };

export function moneyScale(values: (number | null)[]): MoneyScale {
  const max = Math.max(0, ...values.filter((v): v is number => v !== null).map(Math.abs));
  if (max >= 1e12) return { divisor: 1e12, label: "USD trillions", suffix: "T" };
  return max >= 1e9 ? { divisor: 1e9, label: "USD billions", suffix: "B" } : { divisor: 1e6, label: "USD millions", suffix: "M" };
}

const nf = (digits: number) =>
  new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export function formatMoney(v: number, scale?: MoneyScale): string {
  const s = scale ?? moneyScale([v]);
  const n = nf(s.divisor >= 1e9 ? 2 : 0).format(Math.abs(v) / s.divisor);
  return `${v < 0 ? "−" : ""}$${n}${s.suffix}`;
}

export function formatValue(v: number | null, unit: Unit): string {
  if (v === null) return "—";
  switch (unit) {
    case "ratio":
      return `${nf(1).format(v * 100)}%`;
    case "x":
      return `${nf(2).format(v)}x`;
    case "days":
      return `${nf(0).format(v)} 天`;
    case "USD":
      return formatMoney(v);
    case "USD/shares":
      return `$${nf(2).format(v)}`;
    case "shares":
      return `${nf(2).format(v / 1e9)}B shares`;
  }
}

/** 对迷你图坐标轴 / 提示等需要短格式的地方 */
export function formatShort(v: number | null, unit: Unit): string {
  if (v === null) return "—";
  if (unit === "ratio") return `${nf(1).format(v * 100)}%`;
  if (unit === "x") return `${nf(2).format(v)}x`;
  return formatValue(v, unit);
}

export function formatChange(c: Change): string {
  if (c.value === null) return "—";
  const sign = c.value > 0 ? "+" : c.value < 0 ? "−" : "±";
  const a = Math.abs(c.value);
  switch (c.kind) {
    case "pct":
      return `${sign}${nf(1).format(a * 100)}%`;
    case "pp":
      return `${sign}${nf(1).format(a * 100)} pp`;
    case "x":
      return `${sign}${nf(2).format(a)}x`;
    case "days":
      return `${sign}${nf(0).format(a)} 天`;
    default:
      return `${sign}${a}`;
  }
}

export type Tone = "good" | "bad" | "neutral";

/** 变化方向的好坏：蓝 = 好，橙 = 差，灰 = 中性；同时给出文字 */
export function changeTone(value: number | null, direction: Direction): { tone: Tone; word: string } {
  if (value === null || value === 0 || direction === "neutral") {
    return { tone: "neutral", word: value === null ? "" : value === 0 ? "持平" : value > 0 ? "上升" : "下降" };
  }
  const better = direction === "higher_better" ? value > 0 : value < 0;
  return better ? { tone: "good", word: "改善" } : { tone: "bad", word: "恶化" };
}

export const toneText: Record<Tone, string> = {
  good: "text-good",
  bad: "text-bad",
  neutral: "text-neutral",
};

export const DIRECTION_LABEL: Record<Direction, string> = {
  higher_better: "越高越好",
  lower_better: "越低越好",
  neutral: "无好坏方向",
};

/** 涨跌（用户 2026-12-03：绿涨红跌，只表示数值方向，不表示好坏） */
export function upDown(value: number | null): { cls: string; soft: string; arrow: string } {
  if (value === null || value === 0) return { cls: "text-muted", soft: "bg-neutral-soft text-muted", arrow: "" };
  return value > 0
    ? { cls: "text-up", soft: "bg-up-soft text-up", arrow: "▲" }
    : { cls: "text-down", soft: "bg-down-soft text-down", arrow: "▼" };
}

/** 行业基准汇总值（Damodaran / QFR）的单位 */
export function formatStat(v: number | null, unit: "ratio" | "USD_millions" | "count" | "years" | "x" | "days"): string {
  if (v === null) return "—";
  switch (unit) {
    case "USD_millions":
      return formatMoney(v * 1e6);
    case "count":
      return nf(0).format(v);
    case "years":
      return `${nf(0).format(v)} 年`;
    default:
      return formatValue(v, unit);
  }
}
