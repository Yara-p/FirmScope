import { createContext, useContext } from "react";

// 科目 / 指标 id → 英文显示名（后端 /info 的 names 字段）；界面上指标名一律用英文
export const NamesContext = createContext<Record<string, string>>({});

export function useMetricLabel() {
  const names = useContext(NamesContext);
  return (key: string): string | null => {
    if (names[key]) return names[key];
    // inputs 里的组合键：avg_equity、equity_end、net_debt_begin、avg_accounts_receivable
    if (key.startsWith("avg_") && names[key.slice(4)]) return `Average ${names[key.slice(4)]}`;
    const m = key.match(/^(.*)_(end|begin)$/);
    if (m && names[m[1]]) return `${names[m[1]]}（${m[2] === "end" ? "期末" : "期初"}）`;
    return null;
  };
}
