import { useId } from "react";

// FirmScope 标识（2026-12-08 新视觉）：瞄准镜 + 雷达扫描 + 上行折线；文字 Firm 常规 + Scope 渐变粗体
export function LogoMark({ size = 28 }: { size?: number }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg className="fs-mark shrink-0" width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <defs>
        <linearGradient id={`${id}g`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#6366f1" />
          <stop offset=".5" stopColor="#3b82f6" />
          <stop offset="1" stopColor="#22d3ee" />
        </linearGradient>
        <linearGradient id={`${id}s`} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#22d3ee" stopOpacity="0" />
          <stop offset="1" stopColor="#22d3ee" stopOpacity=".55" />
        </linearGradient>
      </defs>
      <rect x="1.5" y="1.5" width="29" height="29" rx="9" fill="#0b1020" />
      <rect x="1.5" y="1.5" width="29" height="29" rx="9" fill="none" stroke={`url(#${id}g)`} strokeWidth="1.5" />
      <circle cx="16" cy="16" r="9.5" fill="none" stroke={`url(#${id}g)`} strokeWidth="1.6" />
      <circle cx="16" cy="16" r="5" fill="none" stroke="#22d3ee" strokeOpacity=".35" strokeWidth="1" />
      <path className="fs-sweep" d="M16 16 L25.5 16 A9.5 9.5 0 0 0 22.7 9.3 Z" fill={`url(#${id}s)`} />
      <path d="M10.5 19.5 L14 16 L16.5 18 L21.5 12.5" fill="none" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="21.5" cy="12.5" r="1.6" fill="#22d3ee" />
    </svg>
  );
}

export default function Logo() {
  return (
    <span className="flex items-center gap-2 whitespace-nowrap font-[family-name:var(--font-brand)] text-[17px] font-medium leading-none tracking-[-0.03em]">
      <LogoMark />
      <span>
        Firm<strong className="fs-brand-text font-bold">Scope</strong>
      </span>
    </span>
  );
}
