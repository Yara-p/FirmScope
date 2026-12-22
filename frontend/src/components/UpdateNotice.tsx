import { useTranslation } from "../i18n/language";
import { useEffect, useState } from "react";
import { getJson } from "../lib/api";

// 用户 2026-12-04：打开已入库的公司时，没有新的 10-K / 10-Q 就直接用上次的内容（这里什么都不显示）；
// 有新申报则后台自动更新（XBRL 指标 + 已抽取过的公司接着跑 LLM 抽取），完成后刷新页面。

type UpdateState = {
  ticker: string;
  status: "idle" | "up_to_date" | "updating" | "done" | "failed" | "check_failed";
  message: string | null;
  new_filings: { form: string; filing_date: string }[];
  run_extract?: boolean;
};

const url = (t: string) => `/api/company/${encodeURIComponent(t)}/updates`;

export default function UpdateNotice({ ticker }: { ticker: string }) {
  const tr = useTranslation();
  const [st, setSt] = useState<UpdateState | null>(null);

  useEffect(() => {
    let alive = true;
    fetch(url(ticker), { method: "POST" })
      .then((r) => (r.ok ? (r.json() as Promise<UpdateState>) : null))
      .then((s) => alive && setSt(s), () => undefined);
    return () => {
      alive = false;
    };
  }, [ticker]);

  useEffect(() => {
    if (st?.status === "done") {
      window.location.reload();
      return;
    }
    if (st?.status !== "updating") return;
    const id = window.setInterval(
      () => getJson<UpdateState>(`/company/${encodeURIComponent(ticker)}/updates`).then(setSt, () => undefined),
      5000,
    );
    return () => window.clearInterval(id);
  }, [st?.status, ticker]);

  if (!st || st.status === "up_to_date" || st.status === "idle" || st.status === "check_failed") return null;
  const filings = st.new_filings.map((f) => `${f.form} ${f.filing_date}`).join("、");
  if (st.status === "failed")
    return (
      <div role="alert" className="rounded-lg border border-bad bg-bad-soft px-3 py-2 text-xs text-bad">
        {tr("更新失败：")}{st.message}{tr("（当前显示上次的内容）")}
      </div>
    );
  return (
    <div className="rounded-lg border border-line bg-good-soft px-3 py-2 text-xs text-good">
      {tr(filings ? `发现新申报 ${filings}` : st.message)}{tr("，正在后台更新")}
      {tr(st.run_extract ? "（XBRL 指标 + LLM 抽取）" : "（XBRL 指标）")}{tr("，完成后自动刷新。当前显示上次的内容。")}
    </div>
  );
}
