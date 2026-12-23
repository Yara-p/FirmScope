import { useLanguage } from "../i18n/language";
import { useEffect, useRef, useState, type RefObject } from "react";

// 公司页每个 tab 左侧的小目录（用户 2026-12-06）：自动收集 tab 内容里的板块标题（h2），点击跳转，
// 滚动时高亮当前板块。宽屏在左侧；窄屏（手机，2026-12-15）为左下角 Contents 按钮 + 弹出列表。少于 2 个板块时不显示。

type Item = { el: HTMLElement; label: string };

const clean = (t: string) => t.replace(/^\s*\d+\s*·\s*/, "").replace(/ⓘ/g, "").trim();

// 目录用英文（用户 2026-12-06）；板块标题本身仍是中文。没有对应的保留原文（例如 ticker）。
const EN: [RegExp, string][] = [
  [/^公司画像/, "Profile"],
  [/^业务板块/, "Segments"],
  [/^关键财务/, "Key Financials"],
  [/^财务小结/, "Financial Summary"],
  [/^风险因素/, "Risk Factors"],
  [/^红旗检测/, "Red Flags"],
  [/^未来战略/, "Strategy"],
  [/^综合总结/, "Overall Summary"],
  [/^数据复核/, "Data Checks"],
  [/^行业概况/, "Industry Overview"],
  [/^财务横向对比/, "Peer Comparison"],
  [/^行业财务指标/, "Industry Metrics"],
  [/^行业成员/, "Members"],
  [/^估值指标/, "Valuation Metrics"],
  [/^投资策略/, "Strategies"],
  [/^DCF/, "DCF Scenarios"],
  [/^估值区间汇总/, "Valuation Range"],
  [/^反推隐含增长/, "Implied Growth"],
  [/^总结/, "Summary"],
  [/^债务全景/, "Debt Overview"],
  [/^回收率/, "Recovery"],
  [/^评级与利差/, "Ratings & Spreads"],
  [/^信用总结/, "Credit Summary"],
  [/^买股还是买债/, "Stock vs Bond"],
  [/^债券清单/, "Bond List"],
  [/^到期墙/, "Maturity Wall"],
  [/^条款与保护/, "Covenants"],
  [/^投资总结/, "Investment Summary"],
  [/^通用/, "General"],
];
const navLabel = (t: string) => {
  const c = clean(t);
  return EN.find(([re]) => re.test(c))?.[1] ?? c;
};

export default function SectionNav({ root, resetKey }: { root: RefObject<HTMLElement | null>; resetKey: string }) {
  const lang = useLanguage();
  const contents = lang === "zh" ? "目录" : "Contents";
  const [items, setItems] = useState<Item[]>([]);
  const [active, setActive] = useState(0);
  // 点击后短时间内锁定高亮：页面到底滚不动时，点中的板块仍然高亮
  const pinned = useRef(0);
  const [open, setOpen] = useState(false); // 窄屏弹出列表
  useEffect(() => setOpen(false), [resetKey]); // 换 tab 时收起

  // 内容是异步加载的：监听 DOM 变化重新收集标题
  useEffect(() => {
    const host = root.current;
    if (!host) return;
    const collect = () => {
      const hs = [...host.querySelectorAll<HTMLElement>("h2")].filter((h) => h.offsetParent !== null);
      setItems((old) => {
        const next = hs.map((el) => ({ el, label: (lang === "mix" ? navLabel : clean)(el.textContent ?? "") })).filter((x) => x.label);
        const same = old.length === next.length && old.every((o, i) => o.el === next[i].el && o.label === next[i].label);
        return same ? old : next;
      });
    };
    collect();
    const mo = new MutationObserver(collect);
    mo.observe(host, { childList: true, subtree: true, characterData: true });
    return () => mo.disconnect();
  }, [root, resetKey, lang]);

  // 当前板块 = 最后一个顶部已滚过视口上方 1/4 的标题
  useEffect(() => {
    if (items.length < 2) return;
    const onScroll = () => {
      if (Date.now() < pinned.current) return;
      // 判定线在冻结顶栏下方：取 视口 1/4 与 顶栏高度 + 32px 的较大者
      const bar = document.querySelector("header")?.getBoundingClientRect().bottom ?? 0;
      const y = Math.max(window.innerHeight / 4, bar + 32);
      let k = 0;
      items.forEach((it, i) => {
        if (it.el.getBoundingClientRect().top <= y) k = i;
      });
      setActive(k);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [items]);

  if (items.length < 2) return null;
  const go = (i: number) => {
    pinned.current = Date.now() + 1000;
    setActive(i);
    setOpen(false);
    items[i].el.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  return (
    <>
    <div className="lg:hidden" data-no-selection-menu>
      {open && <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} aria-hidden />}
      {open && (
        <ul
          aria-label={contents}
          className="fixed bottom-[calc(4.25rem+env(safe-area-inset-bottom))] left-[calc(1rem+env(safe-area-inset-left))] z-50 max-h-[60vh] w-52 overflow-y-auto rounded-xl border border-line bg-card p-1 text-sm shadow-2xl"
        >
          {items.map((it, i) => (
            <li key={i}>
              <button
                type="button"
                onClick={() => go(i)}
                className={`block w-full rounded-lg px-3 py-2 text-left ${i === active ? "bg-neutral-soft font-semibold text-ink" : "text-muted"}`}
              >
                {it.label}
              </button>
            </li>
          ))}
        </ul>
      )}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="fixed bottom-[calc(1rem+env(safe-area-inset-bottom))] left-[calc(1rem+env(safe-area-inset-left))] z-30 flex h-12 max-w-[55vw] items-center gap-1.5 rounded-full border border-line bg-card px-4 text-sm shadow-lg"
      >
        <span aria-hidden>☰</span>
        <span className="truncate">{items[active]?.label ?? contents}</span>
      </button>
    </div>
    <nav aria-label={contents} className="sticky top-[calc(var(--topbar-h)+1rem)] hidden max-h-[calc(100vh-var(--topbar-h)-2rem)] w-32 shrink-0 self-start overflow-y-auto lg:block">
      <div className="mb-1 px-2 text-[11px] text-muted">{contents}</div>
      <ul className="space-y-0.5 text-xs">
        {items.map((it, i) => (
          <li key={i}>
            <button
              type="button"
              onClick={() => go(i)}
              className={`relative block w-full rounded-md px-2 py-1 text-left leading-snug transition-colors ${
                i === active
                  ? "bg-card font-semibold text-ink shadow-[var(--sh-1)] before:absolute before:inset-y-1.5 before:left-0 before:w-0.5 before:rounded-full before:bg-[image:var(--brand)]"
                  : "text-muted hover:bg-card/60 hover:text-ink"
              }`}
            >
              {it.label}
            </button>
          </li>
        ))}
      </ul>
    </nav>
    </>
  );
}
