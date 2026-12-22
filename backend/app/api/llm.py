"""右上角用量圆环的数据（SPEC 6.5）。

- subscription：Claude 订阅额度（5 小时 / 7 天窗口已用比例），取自最近一次调用的 stream-json rate_limit_event
  （2026-12-03 实测存在、官方文档未写明）；只在调用时更新，可用 POST /llm/usage/refresh 发一次极小调用刷新。
- 其余：本 App 自己的调用用量；参考金额是 API 标价估算，不是订阅扣费。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import load_yaml_config
from app.db import get_session
from app.llm.service import inflight_path, pause_state, pid_alive
from app.models import LLMUsageRow

router = APIRouter(prefix="/llm", tags=["llm"])


@router.get("/auth")
def auth_status(refresh: bool = False) -> dict[str, Any]:
    """AI 是否可用（app/llm/access.py）：本机 Claude Code 的位置和登录状态、是否配置了 API key。
    只返回状态，不返回任何凭据。refresh=true 跳过 60 秒缓存（“重新检测”）。"""
    from app.llm.access import ai_status
    st = ai_status(force=refresh)
    st.pop("checked_at", None)
    return st


@router.post("/auth/login")
def auth_login() -> dict[str, Any]:
    """打开新的控制台窗口运行 claude auth login --claudeai，用户在浏览器中完成订阅账号登录。"""
    from fastapi import HTTPException
    from app.llm.base import LLMNotConfigured
    from app.llm.claude_code import ClaudeCodeProvider
    try:
        return ClaudeCodeProvider().start_login()
    except LLMNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e)) from e


class LLMSettingsIn(BaseModel):
    model: str | None = None     # None = 默认（按 yaml 路由）
    effort: str | None = None


def _settings_out(session: Session) -> dict[str, Any]:
    from app.llm.settings import EFFORTS, MODELS, load_override, override_tasks
    from app.llm.router import resolve_route
    routing = load_yaml_config("llm_routing")
    default = resolve_route("chat", routing, override={"model": None, "effort": None})
    return {**load_override(session), "models": MODELS, "efforts": EFFORTS, "tasks": override_tasks(routing),
            "default": {"model": default.model, "effort": default.effort}}


@router.get("/settings")
def get_llm_settings(session: Session = Depends(get_session)) -> dict[str, Any]:
    """用量面板的模型 / effort 选择（只作用于解读、总结、聊天任务）。"""
    return _settings_out(session)


@router.put("/settings")
def put_llm_settings(body: LLMSettingsIn, session: Session = Depends(get_session)) -> dict[str, Any]:
    from fastapi import HTTPException
    from app.llm.settings import save_override
    try:
        save_override(session, body.model or None, body.effort or None)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return _settings_out(session)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _sum(rows: list[LLMUsageRow]) -> dict[str, Any]:
    real = [r for r in rows if not r.cache_hit]
    by_provider: dict[str, int] = {}
    for r in real:
        by_provider[r.provider] = by_provider.get(r.provider, 0) + _tokens(r)
    costs = [r.cost_usd for r in real if r.cost_usd is not None]
    return {
        "calls": len(real), "cache_hits": len(rows) - len(real),
        "input_tokens": sum(r.input_tokens for r in real), "output_tokens": sum(r.output_tokens for r in real),
        "cache_read_tokens": sum(r.cache_read_tokens for r in real),
        "cache_creation_tokens": sum(r.cache_creation_tokens for r in real),
        "total_tokens": sum(_tokens(r) for r in real),
        "cost_usd": sum(costs) if costs else None,
        "by_provider": by_provider,
    }


def _tokens(r: LLMUsageRow) -> int:
    return r.input_tokens + r.output_tokens + r.cache_read_tokens + r.cache_creation_tokens


def _inflight() -> dict[str, Any] | None:
    p = inflight_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    started = datetime.fromisoformat(data["started_at"])
    if datetime.now(UTC) - started > timedelta(hours=1):   # 进程异常退出留下的旧标记
        return None
    try:
        alive = pid_alive(int(data["pid"]))
    except (TypeError, ValueError):
        return None
    return data if alive else None


WINDOW_LABELS = {"five_hour": "5 小时", "seven_day": "7 天", "seven_day_opus": "7 天（Opus）",
                 "seven_day_sonnet": "7 天（Sonnet）"}


def subscription_status(session: Session, now: datetime | None = None) -> dict[str, Any] | None:
    """最近一次带额度快照的调用 → 各窗口已用 / 剩余比例。窗口的 resetsAt 已过则标 expired（之后的用量未知）。"""
    now = now or datetime.now(UTC)
    row = session.execute(select(LLMUsageRow).where(LLMUsageRow.rate_limit_info.is_not(None))
                          .order_by(LLMUsageRow.created_at.desc()).limit(1)).scalar_one_or_none()
    if row is None:
        return None
    info = row.rate_limit_info or {}
    wins = info.get("unifiedWindows") or {}
    if not wins and info.get("rateLimitType"):
        wins = {info["rateLimitType"]: {"utilization": info.get("utilization"), "resetsAt": info.get("resetsAt"),
                                        "status": info.get("status")}}
    out = []
    for name, w in wins.items():
        if not isinstance(w, dict):
            continue
        u = w.get("utilization")
        reset = datetime.fromtimestamp(w["resetsAt"], UTC) if isinstance(w.get("resetsAt"), (int, float)) else None
        out.append({"name": name, "label": WINDOW_LABELS.get(name, name),
                    "used_ratio": float(u) if isinstance(u, (int, float)) else None,
                    "remaining_ratio": (1 - float(u)) if isinstance(u, (int, float)) else None,
                    "resets_at": reset.isoformat() if reset else None,
                    "expired": bool(reset and reset <= now), "status": w.get("status")})
    out.sort(key=lambda w: (w["name"] != "five_hour", w["name"]))
    return {"observed_at": _aware(row.created_at).isoformat(), "windows": out,
            "overage": {"status": info.get("overageStatus"), "disabled_reason": info.get("overageDisabledReason"),
                        "in_use": info.get("isUsingOverage")}}


@router.post("/usage/refresh")
def refresh_subscription(session: Session = Depends(get_session)) -> dict[str, Any]:
    """发一次极小的 Claude Code 调用（只为读取订阅额度快照），记一行 llm_usage（task = quota_probe）。"""
    from fastapi import HTTPException
    from app.llm.base import ChatMessage, LLMError, LLMRequest
    from app.llm.claude_code import ClaudeCodeProvider, require_subscription
    provider = ClaudeCodeProvider()
    model = (load_yaml_config("llm_routing").get("usage") or {}).get("probe_model", "claude-haiku-5-5")
    try:
        require_subscription(provider.auth_status())
        data = provider.run_raw(LLMRequest(task="quota_probe", messages=[ChatMessage("user", "Reply with: ok")]),
                                None, model=model)
    except LLMError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    u = data.get("usage") or {}
    session.add(LLMUsageRow(task_type="quota_probe", provider="claude_code", model=model,
                            input_tokens=int(u.get("input_tokens") or 0), output_tokens=int(u.get("output_tokens") or 0),
                            cache_read_tokens=int(u.get("cache_read_input_tokens") or 0),
                            cache_creation_tokens=int(u.get("cache_creation_input_tokens") or 0),
                            cost_usd=data.get("total_cost_usd"), session_id=data.get("session_id"),
                            rate_limit_info=data.get("_rate_limit")))
    session.commit()
    return {"subscription": subscription_status(session)}


@router.get("/usage")
def usage(session: Session = Depends(get_session)) -> dict[str, Any]:
    now = datetime.now(UTC)
    rows = list(session.execute(select(LLMUsageRow).where(LLMUsageRow.created_at >= now - timedelta(days=14))
                                .order_by(LLMUsageRow.created_at.desc())).scalars())
    for r in rows:
        r.created_at = _aware(r.created_at)
    local_midnight = now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
    w5h = [r for r in rows if r.created_at >= now - timedelta(hours=5)]
    today = [r for r in rows if r.created_at >= local_midnight]
    w7d = [r for r in rows if r.created_at >= now - timedelta(days=7)]
    cfg = load_yaml_config("llm_routing").get("usage") or {}
    lim5, lim7, warn = cfg.get("soft_limit_tokens_5h"), cfg.get("soft_limit_tokens_7d"), float(cfg.get("warn_ratio", 0.8))
    s5 = _sum(w5h)

    daily: dict[str, dict[str, int]] = {}
    for i in range(13, -1, -1):
        d = (now.astimezone() - timedelta(days=i)).date().isoformat()
        daily[d] = {"input_tokens": 0, "output_tokens": 0, "cache_tokens": 0, "calls": 0}
    for r in rows:
        if r.cache_hit:
            continue
        d = r.created_at.astimezone().date().isoformat()
        if d in daily:
            daily[d]["input_tokens"] += r.input_tokens
            daily[d]["output_tokens"] += r.output_tokens
            daily[d]["cache_tokens"] += r.cache_read_tokens + r.cache_creation_tokens
            daily[d]["calls"] += 1

    def breakdown(key: str) -> list[dict[str, Any]]:
        agg: dict[str, dict[str, Any]] = {}
        for r in w7d:
            if r.cache_hit:
                continue
            k = getattr(r, key)
            a = agg.setdefault(k, {"key": k, "calls": 0, "tokens": 0, "cost_usd": 0.0})
            a["calls"] += 1
            a["tokens"] += _tokens(r)
            a["cost_usd"] += r.cost_usd or 0
        return sorted(agg.values(), key=lambda x: -x["tokens"])

    last_limited = next((r for r in rows if r.rate_limited), None)
    return {
        "note": "下表是本 App 自己发出的 LLM 调用用量；参考金额为 API 标价估算，订阅用户不按此扣费",
        "subscription": subscription_status(session, now),
        "window_5h": s5, "today": _sum(today), "window_7d": _sum(w7d),
        "soft_limit_tokens_5h": lim5, "soft_limit_tokens_7d": lim7, "warn_ratio": warn,
        "ratio_5h": (s5["total_tokens"] / lim5) if lim5 else None,
        "pause": pause_state(session),
        "last_rate_limited_at": last_limited.created_at.isoformat() if last_limited else None,
        "inflight": _inflight(),
        "daily": [{"date": d, **v} for d, v in daily.items()],
        "by_task": breakdown("task_type"), "by_model": breakdown("model"),
        "recent": [{"created_at": r.created_at.isoformat(), "task": r.task_type, "ticker": r.ticker,
                    "provider": r.provider, "model": r.model, "input_tokens": r.input_tokens,
                    "output_tokens": r.output_tokens, "cache_tokens": r.cache_read_tokens + r.cache_creation_tokens,
                    "cost_usd": r.cost_usd, "cache_hit": r.cache_hit, "rate_limited": r.rate_limited,
                    "error": r.error} for r in rows[:20]],
    }
