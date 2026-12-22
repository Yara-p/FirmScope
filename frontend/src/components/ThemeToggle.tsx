import { useTranslation } from "../i18n/language";
import { useEffect, useState } from "react";
import { getMode, setMode, type ThemeMode } from "../lib/theme";

// 顶栏主题切换：跟随系统 → 浅色 → 深色 循环
const NEXT: Record<ThemeMode, ThemeMode> = { system: "light", light: "dark", dark: "system" };
const LABEL: Record<ThemeMode, string> = { system: "跟随系统", light: "浅色", dark: "深色" };
const ICON: Record<ThemeMode, string> = { system: "◐", light: "☀", dark: "☾" };

export default function ThemeToggle() {
  const tr = useTranslation();
  const [mode, setLocal] = useState<ThemeMode>(getMode);
  useEffect(() => {
    const on = (e: Event) => setLocal((e as CustomEvent<ThemeMode>).detail);
    window.addEventListener("firmscope-theme", on);
    return () => window.removeEventListener("firmscope-theme", on);
  }, []);
  return (
    <button
      type="button"
      onClick={() => setMode(NEXT[mode])}
      title={tr(`主题：${LABEL[mode]}（点击切换为${LABEL[NEXT[mode]]}）`)}
      aria-label={tr(`主题：${LABEL[mode]}`)}
      className="flex items-center gap-1 rounded-md px-2 py-1 text-xs text-muted hover:bg-neutral-soft hover:text-ink"
    >
      <span aria-hidden className="text-sm leading-none">
        {ICON[mode]}
      </span>
      <span className="hidden sm:inline">{tr(LABEL[mode])}</span>
    </button>
  );
}
