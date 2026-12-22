import { useTranslation } from "../../i18n/language";
import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { useChat } from "./ChatProvider";

// 划词浮动菜单（SPEC 6.4 入口 2，用户 2026-12-04 简化为 解释 / 引用；复制用 Ctrl+C）。
// 电脑：选中文字后右键弹出。触屏（iPhone，2026-12-15）：长按选字不会触发右键，改为选区稳定后
// 在选区下方自动出现（系统自带的拷贝菜单在上方）。“解释”和“引用”都只把选中文字放进聊天输入框，等我确认后再发送。

const MIN_CHARS = 1; // 至少一个字 / 词（用户 2026-12-04）
const MENU_W = 110;
const MAX_CHARS = 4000;

type Sel = { text: string; module: string | null; x: number; y: number };

const coarse = () => window.matchMedia("(pointer: coarse)").matches;
const SETTLE_MS = 350; // 拖动选区手柄时不跟着闪

// 触屏：菜单放在选区下方；下方放不下时放上方
function touchPos(range: Range): { x: number; y: number } | null {
  const r = range.getBoundingClientRect();
  if (!r.width && !r.height) return null;
  const below = r.bottom + 12;
  const y = below + 44 < window.innerHeight ? below : Math.max(8, r.top - 56);
  const w = 140; // 触屏按钮更大
  return { x: Math.min(Math.max(8, r.left + r.width / 2 - w / 2), window.innerWidth - w - 8), y };
}

function editable(node: Node | null): boolean {
  const el = node instanceof Element ? node : node?.parentElement;
  return !!el?.closest("input, textarea, [contenteditable=''], [contenteditable='true'], [data-no-selection-menu]");
}

function moduleOf(node: Node | null): string | null {
  const el = node instanceof Element ? node : node?.parentElement;
  return el?.closest<HTMLElement>("[data-module]")?.dataset.module ?? null;
}

export default function SelectionMenu() {
  const tr = useTranslation();
  const { addQuote, pageTicker } = useChat();
  const { pathname } = useLocation();
  const [sel, setSel] = useState<Sel | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const pressing = useRef(false); // 正在点菜单：此时选区被系统清掉也不隐藏菜单

  useEffect(() => {
    // 选中文字后右键才弹出（用户 2026-12-04）；右键点在选区之外或没有选中文字时保留浏览器自己的右键菜单
    const onContext = (e: MouseEvent) => {
      if (menuRef.current?.contains(e.target as Node)) return e.preventDefault();
      const s = window.getSelection();
      const text = s && !s.isCollapsed && s.rangeCount > 0 ? s.toString().trim() : "";
      if (text.length < MIN_CHARS || editable(s!.anchorNode) || editable(s!.focusNode)) return setSel(null);
      const keyboard = e.button !== 2 || (e.clientX === 0 && e.clientY === 0); // 菜单键 / Shift+F10
      const rects = [...s!.getRangeAt(0).getClientRects()];
      const inside = rects.some(
        (r) => e.clientX >= r.left - 6 && e.clientX <= r.right + 6 && e.clientY >= r.top - 4 && e.clientY <= r.bottom + 4,
      );
      if (!keyboard && !inside) return setSel(null);
      e.preventDefault();
      const anchor = keyboard ? s!.getRangeAt(0).getBoundingClientRect() : null;
      setSel({
        text: text.slice(0, MAX_CHARS),
        module: moduleOf(s!.anchorNode),
        x: Math.min(anchor ? anchor.left : e.clientX, window.innerWidth - MENU_W - 8),
        y: Math.min(anchor ? anchor.bottom + 4 : e.clientY, window.innerHeight - 44),
      });
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSel(null);
    };
    const onDown = (e: MouseEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) setSel(null);
    };
    // 触屏：监听选区变化，停稳后显示；选区消失时隐藏（点菜单按钮的那一下不算）
    let timer = 0;
    const current = () => {
      const s = window.getSelection();
      const text = s && !s.isCollapsed && s.rangeCount > 0 ? s.toString().trim() : "";
      if (text.length < MIN_CHARS || editable(s!.anchorNode) || editable(s!.focusNode)) return null;
      const pos = touchPos(s!.getRangeAt(0));
      return pos && { text: text.slice(0, MAX_CHARS), module: moduleOf(s!.anchorNode), ...pos };
    };
    const onSelChange = () => {
      if (!coarse()) return;
      window.clearTimeout(timer);
      if (pressing.current) return;
      const s = window.getSelection();
      if (!s || s.isCollapsed) return setSel(null);
      timer = window.setTimeout(() => setSel(current()), SETTLE_MS);
    };
    const hide = () => {
      if (!coarse()) return setSel(null);
      // 触屏滚动时选区还在：跟着选区移动，而不是消失
      setSel((old) => (old ? current() : old));
    };
    document.addEventListener("selectionchange", onSelChange);
    document.addEventListener("contextmenu", onContext);
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("selectionchange", onSelChange);
      document.removeEventListener("contextmenu", onContext);
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("scroll", hide, true);
      window.removeEventListener("resize", hide);
    };
  }, []);

  // 菜单出现后聚焦第一项，方向键 / Tab 切换
  useEffect(() => {
    if (!sel) pressing.current = false;
    if (sel && !coarse()) menuRef.current?.querySelector("button")?.focus({ preventScroll: true });
  }, [sel]);

  if (!sel) return null;

  const quote = () => ({
    text: sel.text,
    module: sel.module ?? undefined,
    ticker: pageTicker ?? undefined,
    path: pathname,
  });
  const done = () => {
    pressing.current = false;
    window.getSelection()?.removeAllRanges();
    setSel(null);
  };
  const btn = "px-3 py-1.5 text-xs font-medium pointer-coarse:px-4 pointer-coarse:py-2.5 pointer-coarse:text-sm hover:bg-neutral-soft focus:bg-neutral-soft focus:outline-none";

  return (
    <div
      ref={menuRef}
      data-no-selection-menu
      role="menu"
      aria-label={tr("选中文字操作")}
      onMouseDown={(e) => e.preventDefault()}
      onPointerDown={() => (pressing.current = true)}
      onPointerCancel={() => (pressing.current = false)}
      onKeyDown={(e) => {
        if (e.key === "Escape") setSel(null);
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          const bs = [...(menuRef.current?.querySelectorAll("button") ?? [])];
          const i = bs.indexOf(document.activeElement as HTMLButtonElement);
          bs[(i + (e.key === "ArrowRight" ? 1 : bs.length - 1)) % bs.length]?.focus();
        }
      }}
      className="fixed z-[60] flex select-none divide-x divide-line overflow-hidden rounded-lg border border-line bg-card shadow-lg"
      style={{ left: Math.max(8, sel.x), top: Math.max(8, sel.y) }}
    >
      <button
        type="button"
        role="menuitem"
        className={btn}
        onClick={() => {
          addQuote(quote(), "解释一下");
          done();
        }}
      >
        {tr("解释")}
      </button>
      <button
        type="button"
        role="menuitem"
        className={btn}
        onClick={() => {
          addQuote(quote());
          done();
        }}
      >
        {tr("引用")}
      </button>
    </div>
  );
}
