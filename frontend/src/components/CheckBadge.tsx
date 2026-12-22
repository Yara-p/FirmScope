import { useTranslation } from "../i18n/language";
import { useRef, useState } from "react";
import type { CheckSummary } from "../lib/checks";
import { formatCheckValue, formatDiff } from "../lib/checks";

// 阶段 8：指标卡 / 表格单元上的复核图标。只有不一致（mismatch）才显示 ⚠；
// 一致、口径不同（换口径能对上）、没核对过都不显示任何标记（用户 2026-12-08）。
// 悬停或键盘聚焦显示两个来源的数值和原因。
// 提示框用 fixed 定位：财务表在横向滚动容器里，absolute 会被裁掉。
const W = 288;

export default function CheckBadge({ check }: { check?: CheckSummary | null; align?: "left" | "right" }) {
  const tr = useTranslation();
  const btn = useRef<HTMLButtonElement>(null);
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null);
  if (check?.status !== "mismatch") return null;
  const warn = true;
  const label = "需要核对";

  const show = () => {
    const r = btn.current?.getBoundingClientRect();
    if (!r) return;
    const left = Math.max(8, Math.min(r.left, window.innerWidth - W - 8));
    setPos({ top: r.bottom + 4, left });
  };
  const hide = () => setPos(null);

  return (
    <span className="inline-flex" onMouseEnter={show} onMouseLeave={hide}>
      <button
        ref={btn}
        type="button"
        aria-label={tr(`复核：${label}`)}
        onFocus={show}
        onBlur={hide}
        onKeyDown={(e) => e.key === "Escape" && hide()}
        className={`rounded px-0.5 text-[11px] leading-none ${warn ? "text-bad" : "text-good"}`}
      >
        {warn ? "⚠" : "✓"}
      </button>
      {pos && (
        <span
          role="tooltip"
          style={{ top: pos.top, left: pos.left, width: W }}
          className="fixed z-50 rounded-lg border border-line bg-card p-2.5 text-left text-[11px] font-normal leading-relaxed text-ink shadow-lg"
        >
          <span className={`block font-medium ${warn ? "text-bad" : "text-good"}`}>{label} · SEC XBRL vs FMP</span>
          {check.items.map((it, i) => (
            <span key={i} className="mt-1.5 block border-t border-line pt-1.5">
              <span className="block text-muted">
                {it.name} · {it.period_label}
              </span>
              <span className="num grid grid-cols-[auto_1fr] gap-x-2">
                <span className="text-muted">SEC XBRL</span>
                <span>{formatCheckValue(it.primary_value, it.unit)}</span>
                <span className="text-muted">FMP</span>
                <span>
                  {formatCheckValue(it.compare_value, it.unit)}
                  <span className="ml-1 text-muted">({formatDiff(it)})</span>
                </span>
              </span>
              {it.status !== "ok" && it.reason && (
                <span className={`block ${it.status === "mismatch" ? "text-bad" : ""}`}>{it.reason}</span>
              )}
            </span>
          ))}
          {check.note && <span className="mt-1.5 block text-muted">{check.note}</span>}
        </span>
      )}
    </span>
  );
}
