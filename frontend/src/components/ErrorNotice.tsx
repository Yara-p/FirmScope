import { useTranslation } from "../i18n/language";
import { ApiError } from "../lib/api";

// 阶段 8 错误兜底：显示中文原因；后端标记可重试时给“重试”按钮
export default function ErrorNotice({ error, onRetry, prefix = "无法加载" }: {
  error: Error | string;
  onRetry?: () => void;
  prefix?: string;
}) {
  const tr = useTranslation();
  const msg = typeof error === "string" ? error : error.message;
  const retryable = typeof error === "string" ? true : error instanceof ApiError ? error.retryable : true;
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg border border-bad bg-bad-soft p-3 text-sm text-bad">
      <span className="min-w-0 flex-1">
        {tr(prefix)}{tr("：")}{tr(msg)}
      </span>
      {onRetry && retryable && (
        <button type="button" onClick={onRetry} className="rounded border border-bad px-2 py-0.5 text-xs hover:bg-card">
          {tr("重试")}
        </button>
      )}
    </div>
  );
}
