import { useTranslation } from "../i18n/language";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

// 板块级“展开全部 ⓘ”（用户 2026-12-06）：每个带 ⓘ 的板块标题旁一键展开 / 收起板块内所有解释。
// 板块内的 ⓘ 用 useInfoOpen / useInfoSet 读取开关；开关变化时全部跟随，之后仍可逐个点开或收起。

type Ctx = { all: boolean; version: number };
const InfoCtx = createContext<Ctx>({ all: false, version: 0 });

export function useInfoScope() {
  const tr = useTranslation();
  const [st, setSt] = useState<Ctx>({ all: false, version: 0 });
  const toggle = (
    <button
      type="button"
      onClick={() => setSt((s) => ({ all: !s.all, version: s.version + 1 }))}
      className="text-xs text-muted hover:text-good"
      title={tr(st.all ? "收起本板块所有解释" : "展开本板块所有解释")}
    >
      {tr(st.all ? "收起解释" : "展开解释")}
    </button>
  );
  return { value: st, toggle };
}

export function InfoScopeProvider({ value, children }: { value: Ctx; children: ReactNode }) {
  return <InfoCtx.Provider value={value}>{children}</InfoCtx.Provider>;
}

/** 单个 ⓘ 的开关，跟随板块“展开解释” */
export function useInfoOpen(): [boolean, () => void] {
  const { all, version } = useContext(InfoCtx);
  const [open, setOpen] = useState(all);
  useEffect(() => {
    if (version) setOpen(all);
  }, [all, version]);
  return [open, () => setOpen((v) => !v)];
}

/** 一组 ⓘ（按 key），跟随板块“展开解释” */
export function useInfoSet(): { isOpen: (k: string) => boolean; toggle: (k: string) => void; any: boolean } {
  const { all, version } = useContext(InfoCtx);
  // flipped = 与 all 相反的 key
  const [st, setSt] = useState<{ all: boolean; flipped: Set<string> }>({ all, flipped: new Set() });
  useEffect(() => {
    if (version) setSt({ all, flipped: new Set() });
  }, [all, version]);
  const isOpen = (k: string) => (st.all ? !st.flipped.has(k) : st.flipped.has(k));
  const toggle = (k: string) =>
    setSt((s) => {
      const f = new Set(s.flipped);
      if (f.has(k)) f.delete(k);
      else f.add(k);
      return { ...s, flipped: f };
    });
  return { isOpen, toggle, any: st.all || st.flipped.size > 0 };
}
