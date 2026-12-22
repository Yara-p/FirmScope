"""按 config/llm_routing.yaml 把任务路由到 provider + 模型。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.config import load_yaml_config
from app.llm.base import LLMJsonResult, LLMNotConfigured, LLMProvider, LLMRequest
from app.llm.claude import ClaudeProvider
from app.llm import settings as llm_settings
from app.llm.settings import CLAUDE_PROVIDERS, load_override, override_tasks


@dataclass(frozen=True)
class Route:
    provider: str
    model: str
    effort: str | None
    max_tokens: int


def resolve_route(task: str, routing: dict[str, Any] | None = None, *, session: Session | None = None,
                  override: dict[str, str | None] | None = None) -> Route:
    """yaml 路由，再叠加用量面板选的模型 / effort（只对 ui_override.tasks 里的 Claude 任务）。
    effort 传给 claude_api 和 claude_code（--effort）；ollama 不带。"""
    routing = routing or load_yaml_config("llm_routing")
    merged = {**routing["defaults"], **(routing.get("tasks", {}).get(task) or {})}
    if merged["provider"] in CLAUDE_PROVIDERS and task in override_tasks(routing):
        if override is None:
            override = load_override(session) if session is not None else llm_settings.load_override_default()
        if override.get("model"):
            merged["model"] = override["model"]
        if override.get("effort"):
            merged["effort"] = override["effort"]
    return Route(
        provider=merged["provider"],
        model=merged["model"],
        effort=merged.get("effort") if merged["provider"] in CLAUDE_PROVIDERS else None,
        max_tokens=int(merged["max_tokens"]),
    )


_providers: dict[str, LLMProvider] = {}


def get_provider(name: str) -> LLMProvider:
    if name not in _providers:
        if name == "claude_api":
            _providers[name] = ClaudeProvider()
        elif name == "claude_code":
            from app.llm.claude_code import ClaudeCodeProvider
            _providers[name] = ClaudeCodeProvider()
        elif name == "ollama":
            from app.llm.ollama import OllamaProvider
            _providers[name] = OllamaProvider()
        else:
            raise LLMNotConfigured(f"未知的 LLM provider：{name}")
    return _providers[name]


def complete_json(request: LLMRequest, schema: dict[str, Any]) -> LLMJsonResult:
    route = resolve_route(request.task)
    return get_provider(route.provider).complete_json(
        request, schema,
        model=request.model or route.model,
        effort=request.effort or route.effort,
        max_tokens=request.max_tokens or route.max_tokens,
    )


def stream_chat(request: LLMRequest) -> Iterator[str]:
    route = resolve_route(request.task)
    return get_provider(route.provider).stream_chat(
        request,
        model=request.model or route.model,
        effort=request.effort or route.effort,
        max_tokens=request.max_tokens or route.max_tokens,
    )
