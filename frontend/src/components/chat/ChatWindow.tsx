import { useTranslation } from "../../i18n/language";
import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Link, useNavigate } from "react-router-dom";
import type { ChatMsg, Quote } from "../../lib/chat";
import { summarizeToNote, type Note } from "../../lib/notes";
import { DEFAULT_SIZE, useChat, type Size } from "./ChatProvider";

// 聊天窗口（SPEC 6.4 窗口形态）：默认右下角浮动，拖左 / 上边缘或左上角调整大小，可全屏（左侧历史列表），
// 收起为右下角圆形按钮（有未读标记）。状态和尺寸记在 localStorage。

const MIN: Size = { w: 320, h: 360 };
const PHONE = "(max-width: 639px)"; // 手机：聊天始终全屏，不显示“全屏 / 还原”
const COARSE = "(pointer: coarse)"; // 触屏：Enter 换行，点“发送”发送

function useMedia(q: string): boolean {
  const [m, setM] = useState(() => window.matchMedia(q).matches);
  useEffect(() => {
    const mq = window.matchMedia(q);
    const on = () => setM(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [q]);
  return m;
}

// iPhone 弹出键盘时布局视口不变：全屏聊天按可见区域（visualViewport）定位，输入框不被键盘挡住
function useVisualViewport(on: boolean): { top: number; height: number } | null {
  const [box, setBox] = useState<{ top: number; height: number } | null>(null);
  useEffect(() => {
    const vv = window.visualViewport;
    if (!on || !vv) return setBox(null);
    const set = () => setBox({ top: vv.offsetTop, height: vv.height });
    set();
    vv.addEventListener("resize", set);
    vv.addEventListener("scroll", set);
    return () => {
      vv.removeEventListener("resize", set);
      vv.removeEventListener("scroll", set);
    };
  }, [on]);
  return box;
}
const MARGIN = 16;

function clampSize(s: Size): Size {
  return {
    w: Math.round(Math.min(Math.max(s.w, MIN.w), window.innerWidth - 2 * MARGIN)),
    h: Math.round(Math.min(Math.max(s.h, MIN.h), window.innerHeight - 2 * MARGIN)),
  };
}

function fmtTime(iso: string): string {
  const d = new Date(iso);
  const today = new Date();
  return d.toDateString() === today.toDateString()
    ? d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString("zh-CN", { month: "numeric", day: "numeric" });
}

// ---------------------------------------------------------------- 消息

function QuoteBlock({ q, onRemove }: { q: Quote; onRemove?: () => void }) {
  const tr = useTranslation();
  const navigate = useNavigate();
  const where = [q.ticker, q.module].filter(Boolean).join(" · ");
  const jump = () => {
    if (!q.path) return;
    navigate(q.path);
    if (q.module) {
      window.setTimeout(() => {
        document
          .querySelector(`[data-module="${CSS.escape(q.module!)}"]`)
          ?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 300);
    }
  };
  return (
    <div className="group relative rounded-md border-l-2 border-good/60 bg-good-soft/40 py-1 pl-2 pr-6 text-xs">
      {where && (
        <button
          type="button"
          onClick={jump}
          disabled={!q.path}
          className="mb-0.5 block text-[11px] text-muted hover:text-good disabled:hover:text-muted"
          title={tr(q.path ? "跳回原位置" : undefined)}
        >
          {where}
        </button>
      )}
      <div className="line-clamp-4 whitespace-pre-wrap text-ink/80">{q.text}</div>
      {onRemove && (
        <button
          type="button"
          onClick={onRemove}
          aria-label={tr("删除引用")}
          className="absolute right-1 top-1 rounded px-1 text-muted hover:text-ink"
        >
          ×
        </button>
      )}
    </div>
  );
}

function Markdown({ text }: { text: string }) {
  return (
    <div className="chat-md text-sm leading-6">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const tr = useTranslation();
  const [ok, setOk] = useState(false);
  return (
    <button
      type="button"
      onClick={() =>
        navigator.clipboard
          ?.writeText(text)
          .then(() => {
            setOk(true);
            window.setTimeout(() => setOk(false), 1200);
          })
          .catch(() => undefined)
      }
      className="text-[11px] text-muted hover:text-ink"
    >
      {tr(ok ? "已复制" : "复制")}
    </button>
  );
}

function Bubble({ m }: { m: ChatMsg }) {
  const tr = useTranslation();
  if (m.role === "user") {
    return (
      <div className="ml-8 flex flex-col items-end gap-1">
        {m.quotes.map((q, i) => (
          <div key={i} className="w-full">
            <QuoteBlock q={q} />
          </div>
        ))}
        {m.content && (
          <div className="whitespace-pre-wrap rounded-2xl rounded-br-sm bg-good px-3 py-1.5 text-sm text-white">
            {m.content}
          </div>
        )}
      </div>
    );
  }
  return (
    <div className="mr-4 space-y-1">
      {m.content && <Markdown text={m.content} />}
      <div className="flex items-center gap-3">
        {m.status === "stopped" && <span className="text-[11px] text-muted">{tr("已停止")}</span>}
        {m.status === "error" && <span className="text-[11px] text-down">{tr("出错：")}{m.error}</span>}
        {m.content && <CopyButton text={m.content} />}
      </div>
    </div>
  );
}

function Messages() {
  const tr = useTranslation();
  const { messages, streaming, streamText, loading, active } = useChat();
  const ref = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  useLayoutEffect(() => {
    const el = ref.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [messages, streamText, streaming]);
  useEffect(() => {
    stick.current = true;
  }, [active?.id]);
  return (
    <div
      ref={ref}
      data-module={tr("AI 对话")}
      onScroll={(e) => {
        const el = e.currentTarget;
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
      }}
      className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-3"
    >
      {loading && messages.length === 0 && <div className="text-sm text-muted">{tr("加载中…")}</div>}
      {!loading && messages.length === 0 && !streaming && (
        <div className="pt-6 text-center text-xs leading-6 text-muted">
          {tr(window.matchMedia(COARSE).matches ? "长按选中页面文字，点“解释”或“引用”带进来；" : "在页面上选中文字后右键，选“解释”或“引用”带进来；")}
          <br />
          {tr("也可以直接提问。")}
        </div>
      )}
      {messages.map((m) => (
        <Bubble key={m.id} m={m} />
      ))}
      {streaming && (
        <div className="mr-4">
          {streamText ? <Markdown text={streamText} /> : <span className="animate-pulse text-sm text-muted">{tr("思考中…")}</span>}
        </div>
      )}
    </div>
  );
}

function Composer() {
  const tr = useTranslation();
  const { draft, setDraft, quotes, removeQuote, inputRef, send, stop, streaming, error } = useChat();
  const touch = useMedia(COARSE);
  useLayoutEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [draft, inputRef]);
  return (
    <div className="space-y-2 border-t border-line p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
      {error && <div className="text-xs text-down">{tr(error)}</div>}
      {quotes.length > 0 && (
        <div className="max-h-40 space-y-1 overflow-y-auto">
          {quotes.map((q, i) => (
            <QuoteBlock key={i} q={q} onRemove={() => removeQuote(i)} />
          ))}
        </div>
      )}
      <div className="flex items-end gap-2">
        <textarea
          ref={inputRef}
          rows={1}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && !touch) {
              e.preventDefault();
              void send();
            }
          }}
          placeholder={tr(touch ? "提问…" : "提问…（Enter 发送，Shift+Enter 换行）")}
          enterKeyHint={touch ? "enter" : "send"}
          // 手机上 16px：iOS 聚焦小于 16px 的输入框会自动放大页面
          className="min-h-9 flex-1 resize-none rounded-lg border border-line bg-page px-3 py-1.5 text-base outline-none focus:border-good sm:text-sm"
        />
        {streaming ? (
          <button type="button" onClick={stop} className="h-9 rounded-lg border border-line px-3 text-sm hover:bg-neutral-soft">
            {tr("停止")}
          </button>
        ) : (
          <button
            type="button"
            onClick={() => void send()}
            disabled={!draft.trim() && quotes.length === 0}
            className="h-9 rounded-lg bg-good px-3 text-sm text-white disabled:opacity-40"
          >
            {tr("发送")}
          </button>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- 历史列表

function SessionList({ onPick }: { onPick?: () => void }) {
  const tr = useTranslation();
  const { sessions, active, openSession, remove, scope, newChat } = useChat();
  return (
    <div className="flex h-full flex-col">
      <button
        type="button"
        onClick={() => {
          newChat();
          onPick?.();
        }}
        className="m-2 rounded-lg border border-line px-3 py-1.5 text-left text-sm hover:bg-neutral-soft"
      >
        {tr("+ 新对话")}
      </button>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {sessions.length === 0 && <div className="px-3 py-2 text-xs text-muted">{tr("暂无历史对话")}</div>}
        {sessions.map((s) => (
          <div
            key={s.id}
            className={`group flex items-center gap-1 px-2 ${s.id === active?.id ? "bg-good-soft/60" : "hover:bg-neutral-soft"}`}
          >
            <button
              type="button"
              onClick={() => {
                openSession(s.id, scope);
                onPick?.();
              }}
              className="min-w-0 flex-1 py-1.5 text-left"
            >
              <div className="truncate text-sm">{s.title}</div>
              <div className="num text-[11px] text-muted">{fmtTime(s.updated_at)}</div>
            </button>
            <button
              type="button"
              aria-label={tr("删除对话")}
              onClick={() => {
                if (window.confirm(`删除对话“${s.title}”？`)) void remove(s.id);
              }}
              className="invisible rounded px-1 text-xs text-muted hover:text-down group-hover:visible"
            >
              {tr("删除")}
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- 整理到笔记

type NoteState = { busy: boolean; note: Note | null; error: string | null };

function useNoteAction() {
  const { active, messages, streaming, bumpNotes } = useChat();
  const [st, setSt] = useState<NoteState>({ busy: false, note: null, error: null });
  useEffect(() => setSt({ busy: false, note: null, error: null }), [active?.id]);
  const can = !!active && !streaming && !st.busy && messages.some((m) => m.role === "assistant" && m.content);
  const run = () => {
    if (!active || !can) return;
    const id = active.id;
    setSt({ busy: true, note: null, error: null });
    summarizeToNote(id)
      .then((note) => {
        setSt({ busy: false, note, error: null });
        bumpNotes();
      })
      .catch((e: Error) => setSt({ busy: false, note: null, error: e.message }))
      .finally(() => window.dispatchEvent(new Event("firmscope:usage-changed")));
  };
  return { ...st, can, run, clear: () => setSt({ busy: false, note: null, error: null }) };
}

function NoteBar({ st, link }: { st: ReturnType<typeof useNoteAction>; link: string | null }) {
  const tr = useTranslation();
  if (!st.busy && !st.note && !st.error) return null;
  return (
    <div className="flex items-center gap-2 border-b border-line bg-page px-3 py-1.5 text-xs">
      {st.busy && <span className="animate-pulse text-muted">{tr("正在整理到笔记…")}</span>}
      {st.note && (
        <span className="min-w-0 flex-1 truncate">
          {tr("已存入笔记：")}<span className="font-medium">{st.note.title}</span>
          {link && (
            <Link to={link} className="ml-2 text-good underline">
              {tr("查看")}
            </Link>
          )}
        </span>
      )}
      {st.error && <span className="min-w-0 flex-1 text-down">{st.error}</span>}
      {!st.busy && (
        <button type="button" onClick={st.clear} aria-label={tr("关闭提示")} className="ml-auto text-muted hover:text-ink">
          ×
        </button>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- 窗口

function IconBtn({
  label,
  onClick,
  children,
  active,
  className = "",
}: {
  label: string;
  onClick: () => void;
  children: string;
  active?: boolean;
  className?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      aria-pressed={active}
      className={`grid h-7 w-7 place-items-center rounded-md pointer-coarse:h-9 pointer-coarse:w-9 text-sm text-muted hover:bg-neutral-soft hover:text-ink ${active ? "bg-neutral-soft text-ink" : ""} ${className}`}
    >
      {children}
    </button>
  );
}

type Edge = "left" | "top" | "corner";

export default function ChatWindow() {
  const tr = useTranslation();
  const { view, setView, size, setSize, unread, active, pageTicker, scope, setScope } = useChat();
  const [showHistory, setShowHistory] = useState(false);
  const note = useNoteAction();
  const [live, setLive] = useState<Size | null>(null); // 拖动中的尺寸
  const phone = useMedia(PHONE);
  const vv = useVisualViewport(phone && view !== "collapsed");

  // 手机全屏聊天时，背后的页面不跟着滚
  useEffect(() => {
    if (!phone || view === "collapsed") return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prev;
    };
  }, [phone, view]);
  const drag = useRef<{ edge: Edge; x: number; y: number; start: Size } | null>(null);

  // 窗口变小时尺寸不超出视口
  useEffect(() => {
    const fit = () => setSize(clampSize(size));
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [size, setSize]);

  useEffect(() => {
    if (view !== "full") return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setView("float");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [view, setView]);

  if (view === "collapsed") {
    return (
      <button
        type="button"
        onClick={() => setView(window.innerWidth < 640 ? "full" : "float")}
        aria-label={tr(unread ? "打开 AI 对话（有新回答）" : "打开 AI 对话")}
        className="fab-pos fixed z-50 grid h-12 w-12 place-items-center fs-fab rounded-full text-white transition hover:brightness-110"
      >
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
          <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z" strokeLinejoin="round" />
        </svg>
        {unread && <span className="absolute right-0.5 top-0.5 h-3 w-3 rounded-full border-2 border-white bg-down" />}
      </button>
    );
  }

  const full = view === "full" || phone;
  const cur = clampSize(live ?? size);

  const onDown = (edge: Edge) => (e: RPointerEvent) => {
    e.preventDefault();
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { edge, x: e.clientX, y: e.clientY, start: cur };
  };
  const onMove = (e: RPointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const dx = d.x - e.clientX;
    const dy = d.y - e.clientY;
    setLive(
      clampSize({
        w: d.edge === "top" ? d.start.w : d.start.w + dx,
        h: d.edge === "left" ? d.start.h : d.start.h + dy,
      }),
    );
  };
  const onUp = () => {
    if (drag.current && live) setSize(live);
    drag.current = null;
    setLive(null);
  };
  const handle = { onPointerMove: onMove, onPointerUp: onUp, onPointerCancel: onUp };

  const scopes: (string | null)[] = pageTicker ? [pageTicker, null] : [null];
  if (scope && !scopes.includes(scope)) scopes.unshift(scope);

  return (
    <div
      role="dialog"
      aria-label={tr("AI 对话")}
      className={`fixed z-50 flex flex-col overflow-hidden border border-line bg-card shadow-2xl ${
        full ? "inset-0" : "bottom-4 right-4 rounded-xl"
      }`}
      style={full ? (vv ? { top: vv.top, height: vv.height, bottom: "auto" } : undefined) : { width: cur.w, height: cur.h }}
    >
      {!full && (
        <>
          <div {...handle} onPointerDown={onDown("left")} className="absolute inset-y-3 left-0 z-10 w-1.5 cursor-ew-resize" />
          <div {...handle} onPointerDown={onDown("top")} className="absolute inset-x-3 top-0 z-10 h-1.5 cursor-ns-resize" />
          <div
            {...handle}
            onPointerDown={onDown("corner")}
            onDoubleClick={() => setSize(DEFAULT_SIZE)}
            title={tr("拖动调整大小，双击还原")}
            className="absolute left-0 top-0 z-20 h-3 w-3 cursor-nwse-resize"
          />
        </>
      )}

      <header className={`flex items-center gap-1 border-b border-line px-3 py-2 ${full ? "pt-[max(0.5rem,env(safe-area-inset-top))]" : ""}`}>
        <IconBtn
          label={tr("历史对话")}
          onClick={() => setShowHistory((v) => !v)}
          active={showHistory}
          className={full ? "sm:hidden" : ""}
        >
          ☰
        </IconBtn>
        <div className="min-w-0 flex-1 px-1">
          <div className="truncate text-sm font-medium">{tr(active?.title ?? "新对话")}</div>
          {scopes.length > 1 ? (
            <div className="flex gap-1 text-[11px]">
              {scopes.map((s) => (
                <button
                  key={s ?? "_general"}
                  type="button"
                  onClick={() => setScope(s)}
                  className={`rounded px-1.5 ${s === scope ? "bg-good-soft text-good" : "text-muted hover:text-ink"}`}
                >
                  {tr(s ?? "通用")}
                </button>
              ))}
            </div>
          ) : (
            <div className="text-[11px] text-muted">{tr(scope ?? "通用")}</div>
          )}
        </div>
        <button
          type="button"
          onClick={note.run}
          disabled={!note.can}
          title={tr("把这段对话整理成笔记（存入“我的笔记”）")}
          className="h-7 shrink-0 rounded-md px-2 text-xs text-muted hover:bg-neutral-soft hover:text-ink disabled:opacity-40 disabled:hover:bg-transparent"
        >
          {tr(note.busy ? "整理中…" : "整理到笔记")}
        </button>
        {!phone && (
          <IconBtn label={tr(full ? "还原（Esc）" : "全屏")} onClick={() => setView(full ? "float" : "full")}>
            {full ? "⤡" : "⤢"}
          </IconBtn>
        )}
        <IconBtn label={tr("收起")} onClick={() => setView("collapsed")}>
          —
        </IconBtn>
      </header>
      <NoteBar
        st={note}
        link={(note.note?.ticker ?? pageTicker) ? `/company/${note.note?.ticker ?? pageTicker}/notes` : null}
      />

      <div className="relative flex min-h-0 flex-1">
        {full && (
          <aside className="hidden w-60 shrink-0 border-r border-line sm:block">
            <SessionList />
          </aside>
        )}
        <div className="flex min-w-0 flex-1 flex-col">
          <div className={full ? "mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col" : "flex min-h-0 flex-1 flex-col"}>
            <Messages />
            <Composer />
          </div>
        </div>
        {showHistory && (
          <div className="absolute inset-0 z-10 bg-card">
            <SessionList onPick={() => setShowHistory(false)} />
          </div>
        )}
      </div>
    </div>
  );
}
