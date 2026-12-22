import { useTranslation } from "../i18n/language";
import { useEffect, useState } from "react";
import { fetchIngest, startIngest, type IngestStatus } from "../lib/industry";

// 搜索到尚未入库的公司：下载 SEC 数据并计算指标（只跑数字管道，不调用 LLM）
export default function IngestPanel({ ticker }: { ticker: string }) {
  const tr = useTranslation();
  const [st, setSt] = useState<IngestStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchIngest(ticker).then(setSt, () => setSt(null));
  }, [ticker]);

  useEffect(() => {
    if (st?.status === "done") {
      window.location.reload();
      return;
    }
    if (st?.status !== "running") return;
    const id = window.setInterval(() => fetchIngest(ticker).then(setSt, () => undefined), 2000);
    return () => window.clearInterval(id);
  }, [st?.status, ticker]);

  const start = () => {
    setError(null);
    startIngest(ticker).then(setSt, (e: Error) => setError(e.message));
  };

  return (
    <section className="rounded-lg border border-line bg-card p-5 text-sm">
      <div className="font-medium">{ticker} {tr("尚未入库")}</div>
      <p className="mt-1 text-muted">{tr("从 SEC 下载申报列表和 XBRL 财务数据，计算指标。公司画像、风险等 AI 整理在入库后点「AI 抽取」。")}</p>
      {st?.status === "running" ? (
        <p className="mt-3 text-muted">{st.message}…</p>
      ) : (
        <button
          type="button"
          onClick={start}
          className="mt-3 rounded-md bg-good px-3 py-1.5 text-sm font-medium text-white hover:opacity-90"
        >
          {tr("下载并计算")}
        </button>
      )}
      {st?.status === "failed" && <p className="mt-2 text-bad">{tr("失败：")}{st.message}</p>}
      {error && <p className="mt-2 text-bad">{tr(error)}</p>}
    </section>
  );
}
