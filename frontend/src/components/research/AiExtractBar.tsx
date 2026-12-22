import { useTranslation } from "../../i18n/language";
import { useEffect, useState } from "react";
import { useAi } from "../../lib/ai";
import { isUnavailable, type Research } from "../../lib/research";

// 「AI 抽取」（分发给朋友，用户 2026-12-15）：不用命令行，在页面上让 Claude 整理最新申报
// （公司画像、风险因素、管理层讨论、小结等）。已完成的任务命中缓存跳过。进度复用后台更新状态 GET /updates。

type Upd = { status: string; message: string | null };

export default function AiExtractBar({
  ticker,
  research,
  onDone,
}: {
  ticker: string;
  research: Research;
  onDone: () => void;
}) {
  const tr = useTranslation();
  const { ensure } = useAi();
  const [running, setRunning] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const t = encodeURIComponent(ticker);

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => {
      fetch(`/api/company/${t}/updates`)
        .then((r) => r.json() as Promise<Upd>)
        .then((u) => {
          if (u.status === "updating") return;
          setRunning(false);
          setMsg(u.status === "failed" ? `未完成：${u.message ?? ""}` : u.message);
          onDone();
        })
        .catch(() => undefined);
    }, 5000);
    return () => window.clearInterval(id);
  }, [running, t, onDone]);

  const jobs = research.status.jobs.filter((j) => !j.task.startsWith("_"));
  const done = jobs.filter((j) => j.status === "done" || j.status === "skipped").length;
  const failed = jobs.some((j) => j.status === "failed");
  const notStarted = isUnavailable(research.profile);
  if (!running && !msg && !notStarted && !failed && !research.status.pause) return null;

  const start = () => {
    if (!ensure()) return;
    setMsg(null);
    fetch(`/api/company/${t}/extract`, { method: "POST" })
      .then(async (r) => {
        const b = (await r.json().catch(() => ({}))) as Upd & { detail?: string };
        if (!r.ok) throw new Error(b.detail ?? `${r.status}`);
        setRunning(true);
      })
      .catch((e: Error) => setMsg(e.message));
  };

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-line bg-card px-3 py-2 text-xs">
      <span className="font-medium">{tr("AI 抽取")}</span>
      <span className="text-muted">
        {tr(running
          ? "进行中，约几分钟；可以离开页面"
          : notStarted && done === 0
            ? "用 Claude 整理画像、风险、小结"
            : "部分未完成")}
      </span>
      <button
        type="button"
        disabled={running}
        onClick={start}
        className="ml-auto rounded bg-good px-2.5 py-0.5 text-white disabled:opacity-50"
      >
        {tr(running ? "抽取中…" : done > 0 ? "继续" : "开始")}
      </button>
      {msg && <div className="w-full text-muted">{msg}</div>}
    </div>
  );
}
