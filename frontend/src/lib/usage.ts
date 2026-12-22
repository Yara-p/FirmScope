import { getJson } from "./api";

export type UsageSum = {
  calls: number;
  cache_hits: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
  total_tokens: number;
  cost_usd: number | null;
  by_provider: Record<string, number>;
};

export type SubWindow = {
  name: string;
  label: string;
  used_ratio: number | null;
  remaining_ratio: number | null;
  resets_at: string | null;
  expired: boolean;
  status: string | null;
};

/** Claude 订阅额度快照（最近一次调用时的 rate_limit_event） */
export type Subscription = {
  observed_at: string;
  windows: SubWindow[];
  overage: { status: string | null; disabled_reason: string | null; in_use: boolean | null };
};

export type Usage = {
  note: string;
  subscription: Subscription | null;
  window_5h: UsageSum;
  today: UsageSum;
  window_7d: UsageSum;
  soft_limit_tokens_5h: number | null;
  soft_limit_tokens_7d: number | null;
  warn_ratio: number;
  ratio_5h: number | null;
  pause: { paused_until: string; resets_at: string | null; resets_at_text: string | null; message: string | null } | null;
  last_rate_limited_at: string | null;
  inflight: { task: string; ticker: string | null; model: string; started_at: string } | null;
  daily: { date: string; input_tokens: number; output_tokens: number; cache_tokens: number; calls: number }[];
  by_task: { key: string; calls: number; tokens: number; cost_usd: number }[];
  by_model: { key: string; calls: number; tokens: number; cost_usd: number }[];
  recent: {
    created_at: string;
    task: string;
    ticker: string | null;
    provider: string;
    model: string;
    input_tokens: number;
    output_tokens: number;
    cache_tokens: number;
    cost_usd: number | null;
    cache_hit: boolean;
    rate_limited: boolean;
    error: string | null;
  }[];
};

export type AuthStatus = {
  cli_found: boolean;
  cli_path?: string;
  logged_in: boolean;
  auth_method?: string;
  subscription: boolean;
  message?: string;
};

export const fetchUsage = () => getJson<Usage>("/llm/usage");
export const fetchAuth = () => getJson<AuthStatus>("/llm/auth");

export async function refreshSubscription(): Promise<Subscription | null> {
  const res = await fetch("/api/llm/usage/refresh", { method: "POST" });
  if (!res.ok) {
    const b = (await res.json().catch(() => ({}))) as { detail?: string };
    throw new Error(b.detail ?? `${res.status}`);
  }
  return ((await res.json()) as { subscription: Subscription | null }).subscription;
}

export async function startLogin(): Promise<void> {
  const res = await fetch("/api/llm/auth/login", { method: "POST" });
  if (!res.ok) {
    const b = (await res.json().catch(() => ({}))) as { detail?: string };
    throw new Error(b.detail ?? `${res.status}`);
  }
}

/** 用量面板选的 Claude 模型 / effort；null = 默认（按 config/llm_routing.yaml） */
export type LLMSettings = {
  model: string | null;
  effort: string | null;
  models: { id: string; label: string }[];
  efforts: string[];
  tasks: string[];
  default: { model: string; effort: string | null };
};

export const fetchLLMSettings = () => getJson<LLMSettings>("/llm/settings");

export async function saveLLMSettings(model: string | null, effort: string | null): Promise<LLMSettings> {
  const res = await fetch("/api/llm/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model, effort }),
  });
  if (!res.ok) {
    const b = (await res.json().catch(() => ({}))) as { detail?: string };
    throw new Error(b.detail ?? `${res.status}`);
  }
  return (await res.json()) as LLMSettings;
}

export function fmtTokens(n: number): string {
  if (n >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}k`;
  return String(n);
}
