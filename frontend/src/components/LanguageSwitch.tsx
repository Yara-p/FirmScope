import { useLayoutEffect, useRef } from "react";
import { setLanguage, useLanguage } from "../i18n/language";

export default function LanguageSwitch() {
  const language = useLanguage();
  const anchor = useRef<{element: HTMLElement; top: number} | null>(null);
  // Text can wrap differently after translation. Keep the visible research
  // row at the same height, including when rows above it are expanded.
  useLayoutEffect(() => {
    const saved = anchor.current;
    anchor.current = null;
    if (saved?.element.isConnected) {
      const delta = saved.element.getBoundingClientRect().top - saved.top;
      if (Math.abs(delta) > 1) window.scrollBy({top: delta, behavior: "instant"});
    }
  }, [language]);
  function switchLanguage(next: string) {
    if (window.scrollY > 0) {
      const header = document.querySelector("header")?.getBoundingClientRect().bottom ?? 0;
      const candidates = document.querySelectorAll<HTMLElement>("[data-module] :is(h2,h3,article,li,tr,summary)");
      for (const element of candidates) {
        const {top,bottom} = element.getBoundingClientRect();
        if (bottom <= header || top >= innerHeight) continue;
        anchor.current = {element,top};
        break;
      }
    }
    setLanguage(next);
  }
  return (
    <select
      aria-label={language === "en" ? "Language" : "语言"}
      value={language}
      onChange={event => switchLanguage(event.currentTarget.value)}
      className="h-8 max-w-24 cursor-pointer rounded-lg border border-line bg-card px-1.5 text-xs font-medium text-ink focus-visible:outline-good"
    >
      <option value="en">English</option>
      <option value="zh">中文</option>
      <option value="mix">Mix</option>
    </select>
  );
}
