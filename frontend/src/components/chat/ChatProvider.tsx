import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useAi } from "../../lib/ai";
import { useLocation } from "react-router-dom";
import {
  ChatHttpError,
  createSession,
  deleteSession,
  getSession,
  listSessions,
  stopGeneration,
  streamMessage,
  type ChatMsg,
  type ChatSessionInfo,
  type Quote,
} from "../../lib/chat";

// AI 对话的全局状态（SPEC 6.4，用户 2026-12-04 简化）：划词“解释 / 引用” → 聊天窗口 → 历史按公司保存。
// 不自动注入页面上下文，只带划词引用的文字。

export type View = "collapsed" | "float" | "full";
export type Size = { w: number; h: number };

const KEY_VIEW = "firmscope.chat.view";
const KEY_SIZE = "firmscope.chat.size";
const KEY_LAST = "firmscope.chat.last.";
export const DEFAULT_SIZE: Size = { w: 400, h: 560 };
const NARROW = 640;

function load<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}
function save(key: string, v: unknown) {
  try {
    if (v === null) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(v));
  } catch {
    /* 隐私模式等：不记忆也能用 */
  }
}

const isNarrow = () => window.innerWidth < NARROW;

type Ctx = {
  pageTicker: string | null; // 当前页面的公司
  scope: string | null; // 对话归属：公司 ticker 或 null（通用）
  setScope: (t: string | null) => void;
  view: View;
  setView: (v: View) => void;
  size: Size;
  setSize: (s: Size) => void;
  unread: boolean;
  sessions: ChatSessionInfo[];
  sessionsVersion: number;
  notesVersion: number;
  bumpNotes: () => void;
  active: ChatSessionInfo | null;
  messages: ChatMsg[];
  loading: boolean;
  streaming: boolean;
  streamText: string;
  draft: string;
  setDraft: (s: string) => void;
  quotes: Quote[];
  removeQuote: (i: number) => void;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
  addQuote: (q: Quote, text?: string) => void;
  openSession: (id: number, ticker: string | null) => void;
  newChat: () => void;
  send: () => Promise<void>;
  stop: () => void;
  remove: (id: number) => Promise<void>;
  error: string | null;
};

const ChatContext = createContext<Ctx | null>(null);

export function useChat(): Ctx {
  const c = useContext(ChatContext);
  if (!c) throw new Error("useChat 必须在 ChatProvider 内使用");
  return c;
}

export function ChatProvider({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  const pageTicker = /^\/company\/([^/]+)/.exec(pathname)?.[1]?.toUpperCase() ?? null;
  const { ensure: ensureAi } = useAi();

  const [scope, setScopeState] = useState<string | null>(pageTicker);
  const [view, setViewState] = useState<View>(() => {
    const v = load<View>(KEY_VIEW, "collapsed");
    return v === "float" && isNarrow() ? "full" : v;
  });
  const [size, setSizeState] = useState<Size>(() => load(KEY_SIZE, DEFAULT_SIZE));
  const [unread, setUnread] = useState(false);
  const [sessions, setSessions] = useState<ChatSessionInfo[]>([]);
  const [sessionsVersion, setSessionsVersion] = useState(0);
  const [notesVersion, setNotesVersion] = useState(0);
  const [active, setActive] = useState<ChatSessionInfo | null>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [loading, setLoading] = useState(false);
  const [streamingId, setStreamingId] = useState<number | null>(null);
  const [streamText, setStreamText] = useState("");
  const [draft, setDraft] = useState("");
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const activeIdRef = useRef<number | null>(null);
  const viewRef = useRef(view);
  viewRef.current = view;

  const setView = useCallback((v: View) => {
    setViewState(v);
    save(KEY_VIEW, v);
    if (v !== "collapsed") setUnread(false);
  }, []);
  const setSize = useCallback((s: Size) => {
    setSizeState(s);
    save(KEY_SIZE, s);
  }, []);

  // 进入另一家公司的页面时，对话归属跟着切换
  useEffect(() => {
    setScopeState(pageTicker);
  }, [pageTicker]);

  const refreshSessions = useCallback((sc: string | null) => {
    listSessions(sc)
      .then(setSessions)
      .catch(() => setSessions([]));
    setSessionsVersion((n) => n + 1);
  }, []);

  const activate = useCallback((s: ChatSessionInfo | null, sc: string | null) => {
    activeIdRef.current = s?.id ?? null;
    setActive(s);
    save(KEY_LAST + (sc ?? "_general"), s?.id ?? null);
  }, []);

  const loadSession = useCallback(
    (id: number, sc: string | null) => {
      setLoading(true);
      activeIdRef.current = id;
      getSession(id)
        .then((d) => {
          if (activeIdRef.current !== id) return;
          activate(d.session, sc);
          setMessages(d.messages);
          setError(null);
        })
        .catch(() => {
          // 对话被删掉了：回到新对话
          if (activeIdRef.current === id) {
            activate(null, sc);
            setMessages([]);
          }
        })
        .finally(() => setLoading(false));
    },
    [activate],
  );

  // 归属切换：恢复该归属上次打开的对话
  useEffect(() => {
    refreshSessions(scope);
    const last = load<number | null>(KEY_LAST + (scope ?? "_general"), null);
    setStreamText("");
    if (last) loadSession(last, scope);
    else {
      activeIdRef.current = null;
      setActive(null);
      setMessages([]);
    }
  }, [scope, refreshSessions, loadSession]);

  const setScope = useCallback((t: string | null) => setScopeState(t), []);

  const open = useCallback(() => {
    if (viewRef.current === "collapsed") setView(isNarrow() ? "full" : "float");
  }, [setView]);

  const focusInput = () => window.setTimeout(() => inputRef.current?.focus(), 30);

  const addQuote = useCallback(
    (q: Quote, text?: string) => {
      setQuotes((qs) => [...qs, q]);
      if (text !== undefined) setDraft((d) => (d.trim() ? d : text));
      open();
      focusInput();
    },
    [open],
  );

  const openSession = useCallback(
    (id: number, ticker: string | null) => {
      if (ticker !== scope) {
        save(KEY_LAST + (ticker ?? "_general"), id);
        setScopeState(ticker);
      } else loadSession(id, ticker);
      open();
    },
    [scope, loadSession, open],
  );

  const newChat = useCallback(() => {
    activate(null, scope);
    setMessages([]);
    setStreamText("");
    setError(null);
    focusInput();
  }, [activate, scope]);

  const send = useCallback(async () => {
    const content = draft.trim();
    if ((!content && quotes.length === 0) || streamingId !== null) return;
    if (!ensureAi()) return; // 未登录 Claude 且没有 API key：弹出登录引导，不发送
    setError(null);
    const sc = scope;
    let session = active;
    try {
      if (!session) {
        session = await createSession(sc);
        activate(session, sc);
      }
    } catch (e) {
      setError((e as Error).message);
      return;
    }
    const sid = session.id;
    const body = { content, quotes };
    const sentDraft = draft;
    const sentQuotes = quotes;
    setDraft("");
    setQuotes([]);
    setStreamingId(sid);
    setStreamText("");
    const onEvent = (e: Parameters<Parameters<typeof streamMessage>[2]>[0]) => {
      const here = activeIdRef.current === sid;
      if (e.type === "user") {
        if (here) {
          setMessages((m) => [...m, e.message]);
          setActive(e.session);
        }
      } else if (e.type === "delta") {
        if (here) setStreamText((t) => t + e.text);
      } else {
        if (here) {
          setMessages((m) => [...m, e.message]);
          setStreamText("");
        }
        if (viewRef.current === "collapsed") setUnread(true);
      }
    };
    try {
      try {
        await streamMessage(sid, body, onEvent);
      } catch (e) {
        if (e instanceof ChatHttpError && e.code === "over_soft_limit" && window.confirm(e.message)) {
          await streamMessage(sid, { ...body, confirm_over_limit: true }, onEvent);
        } else throw e;
      }
    } catch (e) {
      // 发送失败（没有进入流式）：把输入还给我
      setDraft(sentDraft);
      setQuotes(sentQuotes);
      setError((e as Error).message);
    } finally {
      setStreamingId(null);
      setStreamText("");
      refreshSessions(sc);
    }
  }, [draft, quotes, streamingId, scope, active, activate, refreshSessions, ensureAi]);

  const stop = useCallback(() => {
    if (streamingId !== null) stopGeneration(streamingId).catch(() => undefined);
  }, [streamingId]);

  const remove = useCallback(
    async (id: number) => {
      await deleteSession(id);
      if (activeIdRef.current === id) newChat();
      refreshSessions(scope);
    },
    [newChat, refreshSessions, scope],
  );

  const value: Ctx = {
    pageTicker,
    scope,
    setScope,
    view,
    setView,
    size,
    setSize,
    unread,
    sessions,
    sessionsVersion,
    notesVersion,
    bumpNotes: () => setNotesVersion((n) => n + 1),
    active,
    messages,
    loading,
    streaming: streamingId !== null && streamingId === active?.id,
    streamText,
    draft,
    setDraft,
    quotes,
    removeQuote: (i) => setQuotes((qs) => qs.filter((_, j) => j !== i)),
    inputRef,
    addQuote,
    openSession,
    newChat,
    send,
    stop,
    remove,
    error,
  };
  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}
