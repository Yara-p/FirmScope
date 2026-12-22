"""结构化 LLM 任务的统一入口：缓存 → 调用 → 记录用量（SPEC 6.2、6.5）。

- llm_cache 按（任务、输入哈希、模型、prompt 版本）去重；命中缓存也写一条 llm_usage（cache_hit = True）。
- 遇到限流写一条 rate_limited 记录；之后在恢复时间之前，所有调用直接抛 LLMRateLimited（整个队列暂停）。
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings, load_yaml_config
from app.llm.base import ChatMessage, LLMError, LLMRateLimited, LLMRequest
from app.llm.access import route_for_call
from app.llm.router import get_provider, resolve_route
from app.models import LLMCache, LLMUsageRow


@dataclass
class TaskContext:
    company_id: int | None = None
    ticker: str | None = None
    accession_number: str | None = None


@dataclass
class TaskResult:
    data: dict[str, Any]
    cache: LLMCache
    called: bool          # True = 真正调用了 LLM；False = 命中缓存


def inflight_path() -> Path:
    """LLM 请求进行中的标记文件（右上角圆环的动画用；批处理在另一个进程里跑，所以用文件）。"""
    return get_settings().data_dir / "llm_inflight.json"


def pid_alive(pid: int) -> bool:
    """进程是否还在运行。Windows 上不能用 os.kill(pid, 0)：signal 0 即 CTRL_C_EVENT，会向该进程组发送 Ctrl+C
    （2026-12-04 实测会把后端自己和 claude 子进程一起结束）。"""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def input_hash(system: str, prompt: str, schema: dict[str, Any]) -> str:
    blob = json.dumps({"system": system, "prompt": prompt, "schema": schema}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def pause_state(session: Session, now: datetime | None = None) -> dict[str, Any] | None:
    """最近一次限流还没恢复时返回 {since, resets_at, resets_at_text, message}；否则 None。"""
    now = now or datetime.now(UTC)
    row = session.execute(
        select(LLMUsageRow).where(LLMUsageRow.rate_limited.is_(True)).order_by(LLMUsageRow.created_at.desc()).limit(1)
    ).scalar_one_or_none()
    if row is None:
        return None
    # 限流之后已有成功调用，说明已经恢复
    later_ok = session.execute(
        select(LLMUsageRow.id).where(LLMUsageRow.created_at > row.created_at, LLMUsageRow.cache_hit.is_(False),
                                     LLMUsageRow.rate_limited.is_(False), LLMUsageRow.error.is_(None)).limit(1)
    ).first()
    if later_ok:
        return None
    resets = _aware(row.resets_at)
    if resets is None:
        minutes = float((load_yaml_config("llm_routing").get("claude_code") or {})
                        .get("rate_limit_default_pause_minutes", 60))
        until = _aware(row.created_at) + timedelta(minutes=minutes)
    else:
        until = resets
    if until <= now:
        return None
    return {"since": _aware(row.created_at).isoformat(), "resets_at": resets.isoformat() if resets else None,
            "resets_at_text": row.resets_at_text, "paused_until": until.isoformat(), "message": row.error}


def _usage_row(ctx: TaskContext, task: str, provider: str, model: str, **kw: Any) -> LLMUsageRow:
    return LLMUsageRow(task_type=task, company_id=ctx.company_id, ticker=ctx.ticker,
                       accession_number=ctx.accession_number, provider=provider, model=model, **kw)


def run_json_task(session: Session, *, task: str, prompt_version: str, system: str, prompt: str,
                  schema: dict[str, Any], ctx: TaskContext, provider_override: Any = None) -> TaskResult:
    route = resolve_route(task, session=session)
    h = input_hash(system, prompt, schema)
    hit = session.execute(select(LLMCache).where(
        LLMCache.task_type == task, LLMCache.input_hash == h, LLMCache.model == route.model,
        LLMCache.prompt_version == prompt_version)).scalar_one_or_none()
    if hit is not None:
        session.add(_usage_row(ctx, task, route.provider, route.model, cache_hit=True))
        session.commit()
        return TaskResult(hit.output, hit, called=False)

    paused = pause_state(session)
    if paused:
        raise LLMRateLimited(f"批处理已暂停：Claude 订阅额度用尽或被限流，预计 {paused['paused_until']} 后恢复",
                             paused.get("resets_at_text"))

    if provider_override is None:
        # 未登录 Claude 且没有 API key → LLMNotReady；只有 API key → 改走 claude_api（app/llm/access.py）
        route = route_for_call(route)
    provider = provider_override or get_provider(route.provider)
    request = LLMRequest(task=task, messages=[ChatMessage("user", prompt)], stable_system=system)
    t0 = time.monotonic()
    marker = inflight_path()
    try:
        marker.write_text(json.dumps({"task": task, "ticker": ctx.ticker, "model": route.model, "pid": os.getpid(),
                                      "started_at": datetime.now(UTC).isoformat()}), encoding="utf-8")
    except OSError:
        pass
    try:
        result = provider.complete_json(request, schema, model=route.model, effort=route.effort,
                                        max_tokens=route.max_tokens)
    except LLMRateLimited as e:
        session.add(_usage_row(ctx, task, route.provider, route.model, rate_limited=True,
                               resets_at=e.resets_at if isinstance(e.resets_at, datetime) else None,
                               resets_at_text=e.resets_at_text, error=str(e)[:1000],
                               duration_ms=int((time.monotonic() - t0) * 1000)))
        session.commit()
        raise
    except LLMError as e:
        u = getattr(e, "usage", None)
        session.add(_usage_row(ctx, task, route.provider, route.model, error=str(e)[:1000],
                               input_tokens=getattr(u, "input_tokens", 0), output_tokens=getattr(u, "output_tokens", 0),
                               cache_read_tokens=getattr(u, "cache_read_input_tokens", 0),
                               cache_creation_tokens=getattr(u, "cache_creation_input_tokens", 0),
                               cost_usd=getattr(e, "cost_usd", None),
                               duration_ms=int((time.monotonic() - t0) * 1000)))
        session.commit()
        raise
    finally:
        marker.unlink(missing_ok=True)
    usage = {"input_tokens": result.usage.input_tokens, "output_tokens": result.usage.output_tokens,
             "cache_read_input_tokens": result.usage.cache_read_input_tokens,
             "cache_creation_input_tokens": result.usage.cache_creation_input_tokens,
             "cost_usd": result.cost_usd, "answered_model": result.model}
    cache = LLMCache(task_type=task, input_hash=h, model=route.model, prompt_version=prompt_version,
                     output=result.data, usage=usage)
    session.add(cache)
    session.add(_usage_row(ctx, task, route.provider, result.model,
                           input_tokens=result.usage.input_tokens, output_tokens=result.usage.output_tokens,
                           cache_read_tokens=result.usage.cache_read_input_tokens,
                           cache_creation_tokens=result.usage.cache_creation_input_tokens,
                           cost_usd=result.cost_usd, session_id=result.session_id,
                           rate_limit_info=result.rate_limit,
                           duration_ms=int((time.monotonic() - t0) * 1000)))
    session.commit()
    return TaskResult(result.data, cache, called=True)
