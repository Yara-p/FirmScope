// 深色模式（阶段 8；用户 2026-12-08：默认跟随系统，顶栏可手动切换）。
// <html data-theme="light|dark"> 决定实际配色；选择存在 localStorage（读写失败时回退到跟随系统）。
// index.html 里有一段同样逻辑的内联脚本，首屏渲染前就设好，避免闪白。

export type ThemeMode = "system" | "light" | "dark";
const KEY = "firmscope-theme";
const media = () => window.matchMedia("(prefers-color-scheme: dark)");

export function getMode(): ThemeMode {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

export function resolved(mode: ThemeMode = getMode()): "light" | "dark" {
  return mode === "system" ? (media().matches ? "dark" : "light") : mode;
}

function apply(mode: ThemeMode) {
  const t = resolved(mode);
  document.documentElement.dataset.theme = t;
  document.documentElement.style.colorScheme = t;
  // iPhone 主屏幕 App 的状态栏颜色跟顶栏底色（--topbar-bg）一致
  document.querySelector<HTMLMetaElement>('meta[name="theme-color"]')?.setAttribute("content", t === "dark" ? "#0b0f17" : "#ffffff");
}

export function setMode(mode: ThemeMode) {
  try {
    if (mode === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, mode);
  } catch {
    /* 隐私模式等：只在本次会话生效 */
  }
  apply(mode);
  window.dispatchEvent(new CustomEvent("firmscope-theme", { detail: mode }));
}

export function initTheme() {
  apply(getMode());
  media().addEventListener("change", () => getMode() === "system" && apply("system"));
}
