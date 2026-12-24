import { createContext, useContext, type ReactNode } from "react";
import { createPortal } from "react-dom";

// 冻结顶栏的两个插槽（2026-12-08 新视觉）：公司页把“代码徽章”和 tabs 传送进顶栏，与 FirmScope 标题同一行。
// chip：紧跟标识；tabs：宽屏同一行，窄屏（<768px）换到第二行横向滚动。
export type TopbarSlots = { quote: HTMLElement | null; chip: HTMLElement | null; tabs: HTMLElement | null };

export const TopbarContext = createContext<TopbarSlots>({ chip: null, tabs: null, quote:null });

export function TopbarPortal({ slot, children }: { slot: keyof TopbarSlots; children: ReactNode }) {
  const el = useContext(TopbarContext)[slot];
  return el ? createPortal(children, el) : null;
}
