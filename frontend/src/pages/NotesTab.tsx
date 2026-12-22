import { useTranslation } from "../i18n/language";
import { useEffect, useState } from "react";
import { useChat } from "../components/chat/ChatProvider";
import { deleteNote, listNotes, renameNote, type Note } from "../lib/notes";

// “我的笔记” tab（用户 2026-12-04）：AI 对话整理出的笔记。公司、时间来自对话记录；其余由 LLM 整理。

function fmt(iso: string | null) {
  return iso
    ? new Date(iso).toLocaleString("zh-CN", { year: "numeric", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })
    : "—";
}

function period(n: Note) {
  const a = fmt(n.conversation_start);
  const b = fmt(n.conversation_end);
  return a.slice(0, 10) === b.slice(0, 10) ? `${a} – ${b.slice(-5)}` : `${a} – ${b}`;
}

function NoteCard({ n, open, onToggle, onChanged }: { n: Note; open: boolean; onToggle: () => void; onChanged: () => void }) {
  const tr = useTranslation();
  const { openSession } = useChat();
  const [error, setError] = useState<string | null>(null);
  const rename = () => {
    const t = window.prompt("笔记名称", n.title)?.trim();
    if (t && t !== n.title) renameNote(n.id, t).then(onChanged).catch((e: Error) => setError(e.message));
  };
  const remove = () => {
    if (window.confirm(`删除笔记“${n.title}”？`)) deleteNote(n.id).then(onChanged).catch((e: Error) => setError(e.message));
  };
  const link = "text-xs text-muted hover:text-ink";

  return (
    <article className="rounded-xl border border-line bg-card" data-module={`笔记：${n.title}`}>
      <button type="button" onClick={onToggle} aria-expanded={open} className="flex w-full items-start gap-3 px-4 py-3 text-left">
        <span className="pt-0.5 text-xs text-muted">{open ? "▼" : "▶"}</span>
        <span className="min-w-0 flex-1">
          <span className="block font-medium">{n.title}</span>
          <span className="num mt-0.5 block text-xs text-muted">
            {tr(n.ticker ? `${n.company_name}（${n.ticker}）` : "通用")} · {period(n)}
          </span>
        </span>
      </button>

      {open && (
        <div className="space-y-4 border-t border-line px-4 pb-4 pt-3 text-sm">
          {n.key_points.length > 0 && (
            <section>
              <h3 className="mb-1.5 text-xs font-medium text-muted">{tr("关键知识点")}</h3>
              <dl className="space-y-1.5">
                {n.key_points.map((p) => (
                  <div key={p.term} className="rounded-md bg-page/60 px-3 py-2">
                    <dt className="font-medium">{p.term}</dt>
                    {p.explanation && <dd className="mt-0.5 leading-6 text-ink/80">{p.explanation}</dd>}
                  </div>
                ))}
              </dl>
            </section>
          )}
          {n.discussion.length > 0 && (
            <section>
              <h3 className="mb-1.5 text-xs font-medium text-muted">{tr("讨论内容")}</h3>
              <ul className="list-disc space-y-1 pl-5 leading-6">
                {n.discussion.map((d, i) => (
                  <li key={i}>{d}</li>
                ))}
              </ul>
            </section>
          )}
          {n.conclusion && (
            <section>
              <h3 className="mb-1.5 text-xs font-medium text-muted">{tr("最终结论")}</h3>
              <p className="rounded-md border-l-2 border-good bg-good-soft/40 px-3 py-2 leading-6">{n.conclusion}</p>
            </section>
          )}
          {error && <div className="text-xs text-down">{tr(error)}</div>}
          <div className="flex gap-4 border-t border-line pt-2">
            {n.session_id !== null && (
              <button type="button" className={link} onClick={() => openSession(n.session_id!, n.ticker)}>
                {tr("打开对话")}
              </button>
            )}
            <button type="button" className={link} onClick={rename}>
              {tr("改名")}
            </button>
            <button type="button" className={`${link} hover:text-down`} onClick={remove}>
              {tr("删除")}
            </button>
          </div>
        </div>
      )}
    </article>
  );
}

function Group({ title, items, onChanged }: { title: string; items: Note[] | null; onChanged: () => void }) {
  const tr = useTranslation();
  const [open, setOpen] = useState<Set<number>>(new Set());
  // 默认展开最新一份
  useEffect(() => {
    if (items && items.length > 0) setOpen((o) => (o.size === 0 ? new Set([items[0].id]) : o));
  }, [items]);
  return (
    <section className="space-y-2">
      <h2 className="text-base font-bold">{title}</h2>
      {items === null ? (
        <div className="text-sm text-muted">{tr("加载中…")}</div>
      ) : items.length === 0 ? (
        <div className="rounded-lg border border-dashed border-line p-4 text-sm text-muted">{tr("暂无笔记")}</div>
      ) : (
        items.map((n) => (
          <NoteCard
            key={n.id}
            n={n}
            open={open.has(n.id)}
            onChanged={onChanged}
            onToggle={() =>
              setOpen((o) => {
                const next = new Set(o);
                if (next.has(n.id)) next.delete(n.id);
                else next.add(n.id);
                return next;
              })
            }
          />
        ))
      )}
    </section>
  );
}

export default function NotesTab({ ticker }: { ticker: string }) {
  const tr = useTranslation();
  const { notesVersion, bumpNotes } = useChat();
  const [company, setCompany] = useState<Note[] | null>(null);
  const [general, setGeneral] = useState<Note[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listNotes(ticker)
      .then(setCompany)
      .catch((e: Error) => setError(e.message));
    listNotes(null)
      .then(setGeneral)
      .catch((e: Error) => setError(e.message));
  }, [ticker, notesVersion]);

  return (
    <div className="space-y-6">
      <div className="text-sm text-muted">{tr("在 AI 对话窗口点“整理到笔记”，把一段对话存成笔记")}</div>
      {error && <div className="text-sm text-down">{tr("无法加载：")}{tr(error)}</div>}
      <Group title={ticker} items={company} onChanged={bumpNotes} />
      <Group title={tr("通用")} items={general} onChanged={bumpNotes} />
    </div>
  );
}
