import { useSyncExternalStore } from "react";
import labels from "./en.json";
import terms from "./zh.json";
import { explanations } from "./explain";

type Language = "en" | "zh" | "mix";
const key = "firmscope-language";
function normalize(value: string | null): Language {
  return value === "zh" || value === "mix" ? value : "en";
}
let current: Language = "en";
try { current = normalize(localStorage.getItem(key)); } catch { /* storage may be blocked */ }
const listeners = new Set<() => void>();
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
function apply(lang: Language) {
  current = lang;
  document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
  listeners.forEach(notify => notify());
}
if (typeof window !== "undefined") {
  apply(current);
  window.addEventListener("storage", event => {
    if (event.key === key) apply(normalize(event.newValue));
  });
}
export function setLanguage(value: string) {
  apply(normalize(value));
  try { localStorage.setItem(key, current); } catch { /* session only */ }
}
export const useLanguage = () => useSyncExternalStore(subscribe, () => current);
export const getLanguage = () => current;

const chinese: Record<string, string> = {
  ...terms,
  "Red Flag Inputs": "风险指标", "Credit Inputs": "信用指标",
  "Revenue 3Y CAGR": "营收三年复合增速", "Revenue 5Y CAGR": "营收五年复合增速",
  "Diluted EPS 3Y CAGR": "稀释每股收益三年复合增速", "Gross Profit Growth YoY": "毛利润同比增速",
  "Operating Income Growth YoY": "营业利润同比增速", "Inventory Growth YoY": "存货同比增速",
  "Equity Multiplier": "权益乘数", "Goodwill / Assets": "商誉占总资产比",
  "FCF / Shareholder Returns": "自由现金流与股东回报之比", "EBITDA / Interest": "息税折旧摊销前利润与利息之比",
  "FCF / Total Debt": "自由现金流与总债务之比", "Credit Facility Capacity": "授信额度",
  "Credit Facility Available": "可用授信", "Long-Term Debt Fair Value": "长期债务公允价值",
  "Debt Maturities: Next 12 Months": "未来12个月到期本金", "Debt Maturities: After Year 5": "五年后到期本金",
  "Debt Maturities: Year 2": "第二年到期本金", "Debt Maturities: Year 3": "第三年到期本金",
  "Debt Maturities: Year 4": "第四年到期本金", "Debt Maturities: Year 5": "第五年到期本金",
  Growth: "成长性", Profitability: "盈利能力", "Cash Flow": "现金流", Reinvestment: "再投资",
  Efficiency: "运营效率", Liquidity: "流动性", Leverage: "杠杆水平", Shareholder: "股东回报",
  "Income Statement": "利润表", "Balance Sheet": "资产负债表", Valuation: "估值", Risk: "风险",
  "Return on Equity": "净资产收益率", "Return on Invested Capital": "投入资本回报率",
  "FCF Margin": "自由现金流率", "SBC / Revenue": "股权激励费用占营收比",
  "Net Debt / EBITDA": "净债务与息税折旧摊销前利润之比", "Debt / EBITDA": "总债务与息税折旧摊销前利润之比",
  "USD billions": "十亿美元", "USD millions": "百万美元", "USD trillions": "万亿美元",
  "AR Growth YoY": "应收账款同比增速", "OCF": "经营现金流", "Average": "平均",
  "EBITDA": "息税折旧摊销前利润", "R&D": "研发", "SBC": "股权激励", "FCF": "自由现金流",
  "attributable to parent": "归属母公司", "B shares": "十亿股", " pp": " 个百分点",
};
const english: Record<string, string> = {
  ...labels,
  "未披露任何 Debt 科目": "No debt line items reported",
  "按报告分部（Segment）": "By reportable segment",
  "按地区（Geography）": "By geography",
  "未导入 Damodaran 数据：在 backend/ 下运行 python -m app.pipeline.benchmarks import damodaran <年份>":
    "Industry benchmarks have not been imported. Run python -m app.pipeline.setup_data on the server.",
  "未导入 Damodaran 数据": "Damodaran data has not been imported",
  "未导入 QFR 数据": "QFR data has not been imported",
  "后端没有响应（是否已启动 uvicorn？）": "The server did not respond. Check that FirmScope is running.",
  "无法连接后端（是否已启动 uvicorn？）": "Could not reach the server. Check that FirmScope is running.",
  "期末 Inventory 仅占 Revenue 的": "closing inventory as a share of sales was only",
  "期末 Inventory 占 Revenue": "closing inventory as a share of sales",
  "个财年 OCF 低于 Net Income": "fiscal years, operating cash flow was below net income",
  "Accounts Receivable 增速快于 Revenue": "Receivables growth exceeds sales growth",
  "Inventory 增速快于 Revenue": "Inventory growth exceeds sales growth",
  "Operating Cash Flow 长期低于 Net Income": "Operating cash flow trails net income",
  "Goodwill Impairment / Goodwill 占比": "Goodwill impairment and asset share",
  "Diluted Shares 持续上升": "Persistent share dilution",
  "（期初期末平均）": " (average of opening and closing balances)",
  "上财年": "prior fiscal year", "本财年": "current fiscal year", "时不计算": "excluded",
  "标签（按优先级）": "tags in priority order", "未披露时": "if unreported", "公司申报值": "as reported",
  "无法判断：": "Cannot assess · ", "未披露": "Not reported · ", "缺少": "Missing",
  "可能没有有息负债": "possibly no interest-bearing debt", "可能不分红": "possibly no dividends",
  "本期或上年缺数据": "Missing current or prior year", "上年值 ≤ 0，同比无意义": "Prior value is nonpositive",
  "不在 0–50% 之间（可能有一次性税务项目），暂不计算": "outside 0–50%, possibly due to one-off tax items. Excluded.",
  "截至": "through", "的 TTM": " TTM", "增速": "growth", "，差 ": ", gap ",
  "个百分点": "pp", "未超过阈值": "within threshold", "超过阈值": "above threshold",
  "但上一财年差": "prior-year gap", "仅占": "only", "占 Revenue 的": "of revenue", "占 Revenue": "as a share of revenue",
  "低于重要性门槛": "below materiality threshold", "基数太小，不判断": "base too small to assess",
  "不低于": "at or above", "低于": "below", "已连续": "For", "个财年": "fiscal years",
  "近 3 个财年 XBRL 中未发现 Goodwill Impairment": "No goodwill impairment found in three years of XBRL data",
  "未申报该科目（公司通常只在发生减值时申报）": "no disclosure (typically reported only when impaired)",
  "申报为": "reported", "未上升": "No increase", "同比": "YoY", "日": "day",
  "占": "as a share of", " 未达": " below", "连续": "For", "出现": "Reported",
  "暂无数据（": "Unavailable (", "（期末）": " (period end)", "（期初）": " (period start)",
};

function phrases(table: Record<string, string>) {
  const pattern = Object.keys(table).filter(Boolean).sort((a,b) => b.length - a.length)
    .map(s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  const re = new RegExp(pattern, "g");
  return (s: string) => s.replace(re, match => table[match]);
}
const toChinese = phrases(chinese);
// Only use phrase substitution on generated financial descriptions and display labels.
const toEnglish = phrases(english);
export function translate(value: string, lang: Language = current): string {
  if (lang === "mix" || !value) return value;
  if (lang === "zh") return toChinese(value);
  if (Object.hasOwn(english, value)) return english[value];
  if (!/[\u4e00-\u9fff，。；：（）、]/.test(value)) return value;
  const trimmed = value.trim();
  if (Object.hasOwn(english, trimmed)) return value.replace(trimmed, () => english[trimmed]);
  return toEnglish(value);
}

export function useTranslation() {
  const language = useLanguage();
  return <T extends string | null | undefined | boolean>(value: T): string | Exclude<T, string> =>
    typeof value === "string" ? translate(value, language) : value as Exclude<T, string>;
}

export function metricText(id: string, original: string, part: "meaning" | "caution") {
  return current === "en" ? explanations[id]?.[part === "meaning" ? 0 : 1] ?? original : translate(original);
}

export function ruleText(id: string, original: string) {
  // Preserve the configured thresholds from the server, including custom overrides.
  if (current !== "en") return translate(original);
  const [n, minimum] = original.match(/\d+(?:\.\d+)?/g) ?? [];
  if (!n) return translate(original);
  switch (id) {
    case "ar_vs_revenue": return `Flag when receivables growth exceeds sales growth by more than ${n} percentage points.`;
    case "inventory_vs_revenue": return `Flag when inventory growth exceeds sales growth by more than ${n} percentage points.` +
      (minimum ? ` Exclude inventory below ${minimum}% of revenue.` : "");
    case "ocf_below_net_income": return `Watch after one year of operating cash flow below net income. Flag after ${n} consecutive years.`;
    case "goodwill": return `Watch for impairment in the past ${n} years. Goodwill as a share of assets has no universal threshold.`;
    case "diluted_shares_rising": return `Watch after one year of rising diluted shares. Flag after ${n} consecutive years.`;
    default: return translate(original);
  }
}
