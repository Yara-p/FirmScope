import { useTranslation } from "../../i18n/language";
import { useAi } from "../../lib/ai";
import type { AiBlock, AiSummary } from "../../lib/valuation";

// AI 小结（估值 / 策略各一段，一次生成）。数字由程序按生成时的快照填入；按需点按钮生成。

const TONE_CLS: Record<AiBlock["points"][number]["tone"], string> = {
  positive: "border-l-up",
  negative: "border-l-down",
  mixed: "border-l-line",
};

export default function AiSummaryCard({
  summary,
  block,
  busy,
  error,
  onGenerate,
}: {
  summary: AiSummary | null;
  block: "valuation" | "strategies";
  busy: boolean;
  error: string | null;
  onGenerate: () => void;
}) {
  const tr = useTranslation();
  const b = summary?.[block];
  const { ensure } = useAi();
  return (
    <div className="rounded-xl border border-line bg-card p-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="font-medium text-ink">{tr("AI 小结")}</span>
        {summary && (
          <span className="text-muted">
            {tr("基于")} {summary.price_day} {tr("股价")}{summary.model && ` · ${summary.model}`}
          </span>
        )}
        <button
          type="button"
          disabled={busy}
          onClick={() => ensure() && onGenerate()}
          className="ml-auto rounded border border-line px-2 py-0.5 text-muted hover:border-good hover:text-good disabled:opacity-50"
        >
          {tr(busy ? "生成中…" : summary ? "重新生成" : "生成")}
        </button>
      </div>
      {error && <div className="mt-1 text-xs text-down">{tr(error)}</div>}
      {!b ? (
        !busy && <div className="mt-1 text-xs text-muted">{tr("尚未生成（调用 Claude，约半分钟；估值和策略小结一起生成）")}</div>
      ) : (
        <div className="mt-2 space-y-2">
          {b.headline && <div className="text-sm font-medium">{b.headline}</div>}
          {b.points.map((p) => (
            <div key={p.title} className={`border-l-2 pl-2 text-sm ${TONE_CLS[p.tone]}`}>
              <span className="font-medium">{p.title}</span>
              <span className="text-ink/80">{tr("：")}{p.text}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
