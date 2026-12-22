"""AI 功能是否可用（分发给朋友，用户 2026-12-15）。

每个人在自己电脑上用自己的账号：
- 首选：本机官方 Claude Code CLI 已用 Claude 订阅登录（authMethod = claude.ai）→ 走 claude -p，消耗订阅额度。
  FirmScope 只读 `claude auth status` 的状态字段，不经手、不保存任何凭据；登录由用户在官方 CLI / 浏览器里完成。
- 备选：没有订阅登录，但 backend/.env 填了自己的 ANTHROPIC_API_KEY → 改走 Anthropic API，按用量计费。
- 都没有 → AI 功能锁住（抛 LLMNotReady）；SEC 数据、指标、红旗等非 AI 功能不受影响。

状态缓存 60 秒（`claude auth status` 要起一个子进程）；前端“重新检测”传 force=True。
"""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import replace
from typing import Any

from app.config import get_settings
from app.llm.base import LLMNotConfigured

CACHE_SECONDS = 60
CLAUDE_CODE = "claude_code"
CLAUDE_API = "claude_api"


class LLMNotReady(LLMNotConfigured):
    """AI 功能未就绪：Claude Code 未安装 / 未用订阅登录，且没有 API key。"""

    code = "ai_not_ready"


_REASON_TEXT = {
    "no_cli": "没有找到 Claude Code",
    "not_logged_in": "Claude Code 还没有登录",
    "not_subscription": "Claude Code 登录的不是 Claude 订阅账号",
    "check_failed": "无法读取 Claude Code 登录状态",
}


def _check() -> dict[str, Any]:
    from app.llm.claude_code import ClaudeCodeProvider, find_cli

    out: dict[str, Any] = {"cli_found": False, "cli_path": None, "logged_in": False, "auth_method": None,
                           "subscription": False, "message": None}
    try:
        out["cli_path"] = find_cli()
        out["cli_found"] = True
        st = ClaudeCodeProvider().auth_status()
    except LLMNotConfigured as e:
        out["message"] = str(e)
        reason = "no_cli"
    except Exception as e:  # noqa: BLE001 — 子进程超时等：当作未就绪，原因给前端
        out["message"] = f"{type(e).__name__}: {str(e)[:200]}"
        reason = "check_failed"
    else:
        out["logged_in"] = bool(st.get("loggedIn"))
        out["auth_method"] = st.get("authMethod")
        out["subscription"] = out["logged_in"] and st.get("authMethod") == "claude.ai"
        reason = None if out["subscription"] else ("not_subscription" if out["logged_in"] else "not_logged_in")

    api_key = get_settings().anthropic_api_key
    out["api_key_configured"] = bool(api_key and api_key.get_secret_value().strip())
    if out["subscription"]:
        out.update(ready=True, mode="subscription", reason=None)
    elif out["api_key_configured"]:
        out.update(ready=True, mode="api_key", reason=reason)
    else:
        out.update(ready=False, mode=None, reason=reason)
    out["reason_text"] = _REASON_TEXT.get(reason) if reason else None
    # 运行 FirmScope 的电脑的系统（手机上打开引导时，安装命令要按电脑显示）
    out["host_os"] = "windows" if os.name == "nt" else "mac" if sys.platform == "darwin" else "linux"
    out["checked_at"] = time.time()
    return out


_lock = threading.Lock()
_cached: dict[str, Any] | None = None


def ai_status(force: bool = False) -> dict[str, Any]:
    """返回 {ready, mode: subscription | api_key | None, reason, cli_found, logged_in, ...}；只含状态，不含凭据。"""
    global _cached
    with _lock:
        if not force and _cached is not None and time.time() - _cached["checked_at"] < CACHE_SECONDS:
            return dict(_cached)
    st = _check()
    with _lock:
        _cached = st
    return dict(st)


def clear_cache() -> None:
    global _cached
    with _lock:
        _cached = None


def require_ready(status: dict[str, Any] | None = None) -> dict[str, Any]:
    st = status or ai_status()
    if not st.get("ready"):
        why = st.get("reason_text") or "Claude 未就绪"
        raise LLMNotReady(f"AI 功能未开启：{why}。请先安装 Claude Code，在终端运行 claude 登录你自己的 Claude 订阅，"
                          "再回到页面点“重新检测”；没有订阅也可以在 backend/.env 填自己的 ANTHROPIC_API_KEY（按用量计费）")
    return st


def route_for_call(route: Any) -> Any:
    """真正调用前：Claude 任务检查是否就绪；只有 API key 时把 claude_code 换成 claude_api（模型 ID 两边一致）。
    ollama 等本地任务不检查。"""
    if route.provider not in (CLAUDE_CODE, CLAUDE_API):
        return route
    st = require_ready()
    if route.provider == CLAUDE_CODE and st["mode"] == "api_key":
        return replace(route, provider=CLAUDE_API)
    if route.provider == CLAUDE_API and not st["api_key_configured"]:
        raise LLMNotReady("这个任务配置为走 Anthropic API，但 backend/.env 没有 ANTHROPIC_API_KEY")
    return route
