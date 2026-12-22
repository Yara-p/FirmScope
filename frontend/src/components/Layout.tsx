import { useTranslation } from "../i18n/language";
import { useEffect, useRef, useState } from "react";
import { Link, Outlet } from "react-router-dom";
import Logo from "./Logo";
import ShareMenu from "./ShareMenu";
import ThemeToggle from "./ThemeToggle";
import LanguageSwitch from "./LanguageSwitch";
import UsageRing from "./UsageRing";
import { TopbarContext } from "./Topbar";
import { ChatProvider } from "./chat/ChatProvider";
import ChatWindow from "./chat/ChatWindow";
import SelectionMenu from "./chat/SelectionMenu";

// 顶栏实际高度写进 --topbar-h：左侧目录的 sticky 位置、标题滚动定位、目录高亮判定都按它算
function useTopbarHeight() {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const set = () => document.documentElement.style.setProperty("--topbar-h", `${el.offsetHeight}px`);
    set();
    const ro = new ResizeObserver(set);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return ref;
}

// 指标卡（.fs-card）悬停：抬起 2px + 随鼠标倾斜 ≤3° + 光斑位置。整页一个委托监听；
// 触屏和 prefers-reduced-motion 下不做。
function useCardTilt() {
  useEffect(() => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");
    const fine = window.matchMedia("(hover: hover) and (pointer: fine)");
    let cur: HTMLElement | null = null;
    let frame = 0;
    let last: PointerEvent | null = null;
    const reset = () => {
      if (cur) cur.style.transform = "";
      cur = null;
    };
    const apply = () => {
      frame = 0;
      const e = last;
      if (!e) return;
      const card = (e.target as Element | null)?.closest?.<HTMLElement>(".fs-card") ?? null;
      if (card !== cur) reset();
      if (!card) return;
      cur = card;
      const r = card.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5;
      const y = (e.clientY - r.top) / r.height - 0.5;
      card.style.setProperty("--mx", `${(x + 0.5) * 100}%`);
      card.style.setProperty("--my", `${(y + 0.5) * 100}%`);
      card.style.transform = `perspective(900px) translateY(-2px) rotateX(${(-y * 4).toFixed(2)}deg) rotateY(${(x * 5).toFixed(2)}deg)`;
    };
    const onMove = (e: PointerEvent) => {
      if (still.matches || !fine.matches) return reset();
      last = e;
      if (!frame) frame = requestAnimationFrame(apply);
    };
    document.addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("pointerleave", reset);
    return () => {
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerleave", reset);
      if (frame) cancelAnimationFrame(frame);
      reset();
    };
  }, []);
}

export default function Layout() {
  const tr = useTranslation();
  const header = useTopbarHeight();
  const [chip, setChip] = useState<HTMLElement | null>(null);
  const [tabs, setTabs] = useState<HTMLElement | null>(null);
  useCardTilt();

  return (
    <ChatProvider>
    <TopbarContext.Provider value={{ chip, tabs }}>
    <div className="min-h-screen">
      <div className="fs-bg" aria-hidden />
      <header ref={header} className="fs-topbar sticky top-0 z-40 border-b border-line">
        <div className="mx-auto flex max-w-[1180px] flex-wrap items-center gap-x-3 px-4">
          <div className="flex h-12 min-w-0 flex-1 basis-0 items-center gap-3 md:h-14 md:flex-none md:basis-auto">
            <Link to="/" aria-label={tr("FirmScope 首页")} className="shrink-0 transition-opacity hover:opacity-85 max-[350px]:[&_svg+span]:hidden">
              <Logo />
            </Link>
            <div ref={setChip} className="flex min-w-0 items-center gap-3 empty:hidden" />
          </div>
          <div
            ref={setTabs}
            className="order-last -mx-4 min-w-0 basis-[calc(100%+2rem)] px-4 pb-2 empty:hidden md:order-none md:mx-0 md:flex-1 md:basis-0 md:px-0 md:pb-0"
          />
          <div className="ml-auto flex h-12 items-center gap-0.5 sm:gap-2 md:h-14">
            <ThemeToggle />
            <UsageRing />
            <ShareMenu />
            <LanguageSwitch />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-[1180px] pl-[max(1rem,env(safe-area-inset-left))] pr-[max(1rem,env(safe-area-inset-right))] pt-6 pb-[calc(5rem+env(safe-area-inset-bottom))] md:pb-6">
        <Outlet />
      </main>
      <SelectionMenu />
      <ChatWindow />
    </div>
    </TopbarContext.Provider>
    </ChatProvider>
  );
}
