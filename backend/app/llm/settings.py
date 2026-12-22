"""用量面板里选的 Claude 模型 / effort（用户 2026-12-08）。

- 只作用于 config/llm_routing.yaml 的 ui_override.tasks（解读、总结、聊天）；批量抽取保持 yaml 路由。
- 只对 Claude provider（claude_code / claude_api）生效；ollama 任务不受影响。
- None = 默认（按 yaml）。存在 app_settings 表，批处理进程也读得到。
- 可选值见官方文档 https://code.claude.com/docs/en/model-config （--model 接受完整 ID；--effort low…max）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.config import load_yaml_config
from app.models import AppSetting

KEY = "llm_override"
MODELS = [
    {"id": "claude-opus-5-5", "label": "Opus 5.5"},
    {"id": "claude-sonnet-5-5", "label": "Sonnet 5.5"},
    {"id": "claude-haiku-5-5", "label": "Haiku 5.5"},
]
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
CLAUDE_PROVIDERS = ("claude_code", "claude_api")


def override_tasks(routing: dict[str, Any] | None = None) -> list[str]:
    routing = routing or load_yaml_config("llm_routing")
    return list((routing.get("ui_override") or {}).get("tasks") or [])


def _clean(value: Any) -> dict[str, str | None]:
    v = value if isinstance(value, dict) else {}
    model = v.get("model") if v.get("model") in {m["id"] for m in MODELS} else None
    effort = v.get("effort") if v.get("effort") in EFFORTS else None
    return {"model": model, "effort": effort}


def load_override(session: Session) -> dict[str, str | None]:
    row = session.get(AppSetting, KEY)
    return _clean(row.value if row else None)


def load_override_default() -> dict[str, str | None]:
    """没有传 session 的调用方：用应用自己的数据库（测试里被 conftest 替换掉）。"""
    from app.db import SessionLocal
    with SessionLocal() as s:
        return load_override(s)


def save_override(session: Session, model: str | None, effort: str | None) -> dict[str, str | None]:
    if model is not None and model not in {m["id"] for m in MODELS}:
        raise ValueError(f"不支持的模型：{model}")
    if effort is not None and effort not in EFFORTS:
        raise ValueError(f"不支持的 effort：{effort}")
    row = session.get(AppSetting, KEY)
    value = {"model": model, "effort": effort}
    if row is None:
        session.add(AppSetting(key=KEY, value=value))
    else:
        row.value = value
    session.commit()
    return value
