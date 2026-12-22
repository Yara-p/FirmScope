export type Health = {
  status: "ok" | "degraded";
  database: boolean;
  configured: { sec_user_agent: boolean; anthropic_api_key: boolean; fmp_api_key: boolean };
};

/** 后端统一错误格式（阶段 8）：{detail, retryable}；detail 是给人看的中文原因 */
export class ApiError extends Error {
  status: number;
  retryable: boolean;
  constructor(message: string, status: number, retryable: boolean) {
    super(message);
    this.status = status;
    this.retryable = retryable;
  }
}

async function toError(res: Response): Promise<ApiError> {
  const body = await res
    .json()
    .then((b: { detail?: unknown; retryable?: unknown }) => b)
    .catch(() => null);
  const detail = body && typeof body.detail === "string" ? body.detail : null;
  const retryable = body && typeof body.retryable === "boolean" ? body.retryable : res.status >= 500;
  const fallback =
    res.status === 502 || res.status === 504 ? "后端没有响应（是否已启动 uvicorn？）" : `${res.status} ${res.statusText}`;
  return new ApiError(detail ?? fallback, res.status, retryable);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError("无法连接后端（是否已启动 uvicorn？）", 0, true);
  }
  if (!res.ok) throw await toError(res);
  return (await res.json()) as T;
}

export const getJson = <T,>(path: string) => request<T>(path);
export const postJson = <T,>(path: string, body?: unknown) =>
  request<T>(path, {
    method: "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

export const fetchHealth = () => getJson<Health>("/health");
