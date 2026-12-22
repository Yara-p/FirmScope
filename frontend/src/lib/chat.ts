import { getJson } from "./api";
import { getLanguage } from "../i18n/language";

// /api/chat：AI 对话（按公司保存，ticker 为空 = 通用），回答以 SSE 流式返回

export type Quote = { text: string; module?: string; ticker?: string; path?: string };

export type ChatSessionInfo = {
  id: number;
  title: string;
  ticker: string | null;
  company_name: string | null;
  created_at: string;
  updated_at: string;
  message_count: number | null;
  preview: string | null;
};

export type ChatMsg = {
  id: number;
  role: "user" | "assistant";
  content: string;
  quotes: Quote[];
  status: "done" | "stopped" | "error";
  error: string | null;
  model: string | null;
  created_at: string;
};

export type ChatDetail = { session: ChatSessionInfo; messages: ChatMsg[]; streaming: boolean };

export type ChatEvent =
  | { type: "user"; message: ChatMsg; session: ChatSessionInfo }
  | { type: "delta"; text: string }
  | { type: "done"; message: ChatMsg }
  | { type: "error"; message: ChatMsg };

export class ChatHttpError extends Error {
  constructor(
    message: string,
    public status: number,
    public code: string | null,
  ) {
    super(message);
  }
}

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw await httpError(res);
  return (await res.json()) as T;
}

async function httpError(res: Response): Promise<ChatHttpError> {
  const b = (await res.json().catch(() => null)) as { detail?: unknown } | null;
  const d = b?.detail;
  if (typeof d === "string") return new ChatHttpError(d, res.status, null);
  if (d && typeof d === "object" && "message" in d) {
    const o = d as { message: string; code?: string };
    return new ChatHttpError(o.message, res.status, o.code ?? null);
  }
  return new ChatHttpError(`${res.status} ${res.statusText}`, res.status, null);
}

export const listSessions = (ticker: string | null) =>
  getJson<ChatSessionInfo[]>(
    ticker ? `/chat/sessions?ticker=${encodeURIComponent(ticker)}` : "/chat/sessions?scope=general",
  );
export const getSession = (id: number) => getJson<ChatDetail>(`/chat/sessions/${id}`);
export const createSession = (ticker: string | null) => send<ChatSessionInfo>("POST", "/chat/sessions", { ticker });
export const renameSession = (id: number, title: string) =>
  send<ChatSessionInfo>("PATCH", `/chat/sessions/${id}`, { title });
export const deleteSession = (id: number) => send<{ deleted: number }>("DELETE", `/chat/sessions/${id}`);
export const stopGeneration = (id: number) => send<{ stopped: boolean }>("POST", `/chat/sessions/${id}/stop`);

export function usageChanged() {
  window.dispatchEvent(new Event("firmscope:usage-changed"));
}

/** Send the current language for new replies without changing saved messages. */
export async function streamMessage(
  id: number,
  body: { content: string; quotes: Quote[]; confirm_over_limit?: boolean },
  onEvent: (e: ChatEvent) => void,
): Promise<void> {
  const res = await fetch(`/api/chat/sessions/${id}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, language: getLanguage() }),
  });
  if (!res.ok || !res.body) throw await httpError(res);
  usageChanged();
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      if (chunk.startsWith("data: ")) onEvent(JSON.parse(chunk.slice(6)) as ChatEvent);
    }
  }
  usageChanged();
}
