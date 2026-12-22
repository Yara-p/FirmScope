"""Claude 实现。

- 结构化输出：output_config.format = json_schema。
- prompt caching：稳定的 system 部分加 cache_control 断点。
- 拒答回退：对支持服务端回退的模型开启 fallbacks="default"（beta），由服务端按拒答类别选择回退模型。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import anthropic

from app.config import get_settings
from app.llm.base import (
    ChatControl,
    ChatDone,
    LLMError,
    LLMJsonResult,
    LLMNotConfigured,
    LLMParseError,
    LLMProvider,
    LLMRefusal,
    LLMRequest,
    LLMTruncated,
    LLMUsage,
)

# 支持服务端拒答回退的模型（以官方文档为准，新增模型时更新）
_SERVER_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1"}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_PARSE_ATTEMPTS = 2


class ClaudeProvider(LLMProvider):
    """Anthropic API key 后端（备用，SPEC 6.1）。"""

    name = "claude_api"

    def __init__(self, client: anthropic.Anthropic | None = None):
        self._client = client

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            key = get_settings().anthropic_api_key
            if key is None:
                raise LLMNotConfigured("backend/.env 中没有 ANTHROPIC_API_KEY")
            self._client = anthropic.Anthropic(api_key=key.get_secret_value())
        return self._client

    # ---- 请求构造 ----

    @staticmethod
    def _system_blocks(request: LLMRequest) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        if request.stable_system:
            blocks.append({"type": "text", "text": request.stable_system, "cache_control": {"type": "ephemeral"}})
        if request.system:
            blocks.append({"type": "text", "text": request.system})
        return blocks

    def _params(self, request: LLMRequest, *, model: str, effort: str | None, max_tokens: int) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
        }
        system = self._system_blocks(request)
        if system:
            params["system"] = system
        if effort:
            params["output_config"] = {"effort": effort}
        return params

    def _messages_api(self, model: str, params: dict[str, Any]):  # noqa: ANN202
        """有服务端回退的模型走 beta 端点并开启 fallbacks。"""
        if model in _SERVER_FALLBACK_MODELS:
            params["betas"] = [_FALLBACK_BETA]
            params["fallbacks"] = "default"
            return self.client.beta.messages
        return self.client.messages

    @staticmethod
    def _check_stop(message: Any) -> None:
        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            raise LLMRefusal(getattr(details, "category", None), getattr(details, "explanation", None))
        if message.stop_reason == "max_tokens":
            raise LLMTruncated("输出达到 max_tokens 上限被截断")

    @staticmethod
    def _usage(message: Any) -> LLMUsage:
        u = message.usage
        return LLMUsage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_read_input_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_creation_input_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        )

    # ---- 接口实现 ----

    def complete_json(self, request: LLMRequest, schema: dict[str, Any], *, model: str, effort: str | None,
                      max_tokens: int) -> LLMJsonResult:
        last_error: Exception | None = None
        for _ in range(_PARSE_ATTEMPTS):
            params = self._params(request, model=model, effort=effort, max_tokens=max_tokens)
            output_config = params.setdefault("output_config", {})
            output_config["format"] = {"type": "json_schema", "schema": schema}
            api = self._messages_api(model, params)
            try:
                with api.stream(**params) as stream:
                    message = stream.get_final_message()
            except anthropic.APIError as e:
                raise LLMError(f"Claude API 错误：{e}") from e
            self._check_stop(message)
            text = "".join(b.text for b in message.content if b.type == "text")
            try:
                data = json.loads(text)
            except json.JSONDecodeError as e:
                last_error = e
                continue
            if not isinstance(data, dict):
                last_error = ValueError("顶层不是 JSON 对象")
                continue
            return LLMJsonResult(data=data, model=message.model, usage=self._usage(message))
        raise LLMParseError(f"结构化输出解析失败（重试 {_PARSE_ATTEMPTS} 次）：{last_error}")

    def stream_chat(self, request: LLMRequest, *, model: str, effort: str | None,
                    max_tokens: int, control: ChatControl | None = None) -> Iterator[str | ChatDone]:
        params = self._params(request, model=model, effort=effort, max_tokens=max_tokens)
        api = self._messages_api(model, params)
        try:
            with api.stream(**params) as stream:
                for text in stream.text_stream:
                    if control is not None and control.cancelled:
                        yield ChatDone(model=model, stopped=True)
                        return
                    yield text
                message = stream.get_final_message()
        except anthropic.APIError as e:
            raise LLMError(f"Claude API 错误：{e}") from e
        self._check_stop(message)
        yield ChatDone(model=message.model, usage=self._usage(message))
