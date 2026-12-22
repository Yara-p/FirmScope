import { useTranslation } from "../../i18n/language";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

// 折叠展开（用户 2026-12-03：画像、风险、战略默认只显示简洁内容，点击展开描述；可全部展开 / 逐项展开）

const ExpandAll = createContext(false);

/** 模块级“全部展开”开关；子项通过 <Expandable> 跟随 */
export function ExpandScope({ children }: { children: (toggle: ReactNode, all: boolean) => ReactNode }) {
  const tr = useTranslation();
  const [all, setAll] = useState(false);
  const toggle = (
    <button type="button" onClick={() => setAll((v) => !v)} className="text-xs text-good hover:underline">
      {tr(all ? "全部收起" : "全部展开")}
    </button>
  );
  return <ExpandAll.Provider value={all}>{children(toggle, all)}</ExpandAll.Provider>;
}

/** 单项：head 一直显示，点击切换 body；body 为空时不可点 */
export function Expandable({
  head,
  body,
  className = "",
}: {
  head: (open: boolean) => ReactNode;
  body?: ReactNode | null;
  className?: string;
}) {
  const all = useContext(ExpandAll);
  const [open, setOpen] = useState(all);
  useEffect(() => setOpen(all), [all]);
  if (!body) return <div className={className}>{head(false)}</div>;
  return (
    <div className={className}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="group flex w-full items-start gap-1 text-left"
      >
        <span className={`mt-[3px] shrink-0 text-[10px] text-muted transition-transform ${open ? "rotate-90" : ""}`}>▶</span>
        <span className="min-w-0 flex-1 group-hover:text-good">{head(open)}</span>
      </button>
      {open && <div className="mt-0.5 pl-3.5 text-[13px] leading-6 text-muted">{body}</div>}
    </div>
  );
}
