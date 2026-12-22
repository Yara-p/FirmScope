import { getJson } from "./api";

// /api/notes：我的笔记（由 AI 对话整理）

export type Note = {
  id: number;
  session_id: number | null;
  ticker: string | null;
  company_name: string | null;
  title: string;
  key_points: { term: string; explanation: string }[];
  discussion: string[];
  conclusion: string;
  conversation_start: string | null;
  conversation_end: string | null;
  message_count: number;
  created_at: string;
  updated_at: string;
};

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const b = (await res.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(typeof b?.detail === "string" ? b.detail : `${res.status} ${res.statusText}`);
  }
  return (await res.json()) as T;
}

export const listNotes = (ticker: string | null) =>
  getJson<Note[]>(ticker ? `/notes?ticker=${encodeURIComponent(ticker)}` : "/notes?scope=general");
export const noteForSession = (id: number) => getJson<Note | null>(`/notes/by-session/${id}`);
export const summarizeToNote = (sessionId: number) => send<Note>("POST", `/notes/from-session/${sessionId}`);
export const renameNote = (id: number, title: string) => send<Note>("PATCH", `/notes/${id}`, { title });
export const deleteNote = (id: number) => send<{ deleted: number }>("DELETE", `/notes/${id}`);
