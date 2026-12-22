import { useTranslation } from "../i18n/language";
import { useEffect, useState } from "react";
import { useChat } from "../components/chat/ChatProvider";
import { listSessions, type ChatSessionInfo } from "../lib/chat";

// “AI 对话” tab（用户 2026-12-04：替代“我的注释”）：这家公司的历史对话 + 通用对话，点开在聊天窗口继续。

function fmt(iso: string) {
  return new Date(iso).toLocaleString("zh-CN", { year: "numeric", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function Group({
  title,
  ticker,
  items,
  onDelete,
}: {
  title: string;
  ticker: string | null;
  items: ChatSessionInfo[] | null;
  onDelete: (s: ChatSessionInfo) => void;
}) {
  const tr = useTranslation();
  const { openSession, active } = useChat();
  return (
    <section className="space-y-2" data-module={title}>
      <h2 className="text-base font-bold">{title}</h2>
      {items === null ? (
        <div className="text-sm text-muted">{tr("加载中…")}</div>
      ) : items.length === 0 ? (
        <div className="rounded-lg border border-dashed border-line p-4 text-sm text-muted">{tr("暂无对话")}</div>
      ) : (
        <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line bg-card">
          {items.map((s) => (
            <li key={s.id} className={`group flex items-start gap-3 px-4 py-3 ${s.id === active?.id ? "bg-good-soft/40" : ""}`}>
              <button type="button" onClick={() => openSession(s.id, ticker)} className="min-w-0 flex-1 text-left">
                <div className="flex items-baseline gap-2">
                  <span className="truncate text-sm font-medium">{s.title}</span>
                  <span className="num shrink-0 text-xs text-muted">
                    {fmt(s.updated_at)} · {s.message_count ?? 0} {tr("条")}
                  </span>
                </div>
                {s.preview && <div className="mt-0.5 line-clamp-2 text-xs text-muted">{s.preview}</div>}
              </button>
              <button
                type="button"
                onClick={() => onDelete(s)}
                className="shrink-0 text-xs text-muted opacity-0 hover:text-down focus:opacity-100 group-hover:opacity-100"
              >
                {tr("删除")}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function ChatHistoryTab({ ticker }: { ticker: string }) {
  const tr = useTranslation();
  const { sessionsVersion, remove, setScope, newChat, setView } = useChat();
  const [company, setCompany] = useState<ChatSessionInfo[] | null>(null);
  const [general, setGeneral] = useState<ChatSessionInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listSessions(ticker)
      .then(setCompany)
      .catch((e: Error) => setError(e.message));
    listSessions(null)
      .then(setGeneral)
      .catch((e: Error) => setError(e.message));
  }, [ticker, sessionsVersion]);

  const del = (s: ChatSessionInfo) => {
    if (window.confirm(`删除对话“${s.title}”？`)) void remove(s.id).catch((e: Error) => setError(e.message));
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm text-muted">
          {tr(window.matchMedia("(pointer: coarse)").matches ? "长按选字 → 解释 / 引用，或直接提问" : "选中文字后右键 → 解释 / 引用，或直接提问")}
        </span>
        <button
          type="button"
          onClick={() => {
            setScope(ticker);
            newChat();
            setView(window.innerWidth < 640 ? "full" : "float");
          }}
          className="shrink-0 whitespace-nowrap rounded-lg bg-good px-3 py-1.5 text-sm text-white"
        >
          {tr("+ 新对话")}
        </button>
      </div>
      {error && <div className="text-sm text-down">{tr("无法加载：")}{tr(error)}</div>}
      <Group title={ticker} ticker={ticker} items={company} onDelete={del} />
      <Group title={tr("通用")} ticker={null} items={general} onDelete={del} />
    </div>
  );
}
