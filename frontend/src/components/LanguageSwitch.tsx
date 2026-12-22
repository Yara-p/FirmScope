import { setLanguage, useLanguage } from "../i18n/language";

export default function LanguageSwitch() {
  const language = useLanguage();
  return (
    <select
      aria-label={language === "en" ? "Language" : "语言"}
      value={language}
      onChange={event => setLanguage(event.currentTarget.value)}
      className="h-8 max-w-24 cursor-pointer rounded-lg border border-line bg-card px-1.5 text-xs font-medium text-ink focus-visible:outline-good"
    >
      <option value="en">English</option>
      <option value="zh">中文</option>
      <option value="mix">Mix</option>
    </select>
  );
}
