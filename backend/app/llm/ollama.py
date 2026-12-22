"""本地模型 provider（Ollama /api/chat，SPEC 6.1 可选项）。

- 结构化输出：format 传 JSON schema，再用 jsonschema 校验；不通过重试一次。
- num_ctx 按输入长度设置：Ollama 默认上下文很小，超出部分会被静默截断，所以这里显式给足，
  并在 prompt_eval_count 明显少于估算值时报错，不接受“读了一半原文”的结果。
- think 关闭（qwen3 系列默认会先输出思考过程，耗时且不需要）。
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import jsonschema

from app.config import get_settings, load_yaml_config
from app.llm.base import LLMError, LLMJsonResult, LLMNotConfigured, LLMParseError, LLMProvider, LLMRequest, LLMUsage

_PARSE_ATTEMPTS = 2


def _cfg() -> dict[str, Any]:
    return load_yaml_config("llm_routing").get("ollama") or {}


def estimate_tokens(text: str) -> int:
    """偏保守的估算：英文约 3.5 字符 / token，中文约 1 字 / token。"""
    cjk = sum(1 for ch in text if "一" <= ch <= "鿿")
    return int(cjk + (len(text) - cjk) / 3.5) + 1


def context_size(prompt_tokens: int, max_tokens: int, cap: int) -> int:
    need = prompt_tokens + max_tokens + 512
    size = 4096
    while size < need:
        size *= 2
    if size > cap:
        raise LLMError(f"输入约 {prompt_tokens} tokens，超出本地模型上下文上限 {cap}（config/llm_routing.yaml ollama.max_ctx）")
    return size


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, post: Callable[..., Any] | None = None):
        self._post = post or httpx.post

    def complete_json(self, request: LLMRequest, schema: dict[str, Any], *, model: str, effort: str | None,
                      max_tokens: int) -> LLMJsonResult:
        cfg = _cfg()
        system = "\n\n".join(x for x in (request.stable_system, request.system) if x)
        messages = ([{"role": "system", "content": system}] if system else []) + \
                   [{"role": m.role, "content": m.content} for m in request.messages]
        est = estimate_tokens(" ".join(m["content"] for m in messages))
        out_tokens = min(max_tokens, int(cfg.get("max_output_tokens", 4096)))
        body = {"model": model, "stream": False, "think": False, "messages": messages, "format": schema,
                "options": {"temperature": 0, "num_ctx": context_size(est, out_tokens, int(cfg.get("max_ctx", 32768))),
                            "num_predict": out_tokens}}
        url = f"{get_settings().ollama_base_url.rstrip('/')}/api/chat"
        total = LLMUsage()
        last: Exception | None = None
        for _ in range(_PARSE_ATTEMPTS):
            t0 = time.monotonic()
            try:
                r = self._post(url, json=body, timeout=float(cfg.get("timeout_seconds", 1800)))
            except httpx.ConnectError as e:
                raise LLMNotConfigured(f"连不上 Ollama（{url}）：{e}") from e
            if r.status_code != 200:
                raise LLMError(f"Ollama 返回 {r.status_code}：{r.text[:300]}")
            d = r.json()
            total = LLMUsage(total.input_tokens + int(d.get("prompt_eval_count") or 0),
                             total.output_tokens + int(d.get("eval_count") or 0))
            if d.get("prompt_eval_count") and d["prompt_eval_count"] < est * 0.5:
                raise LLMError(f"Ollama 只读入 {d['prompt_eval_count']} tokens（估算 {est}），原文可能被截断")
            if d.get("done_reason") == "length":
                last = LLMParseError("输出达到 num_predict 上限被截断")
                continue
            try:
                out = json.loads(d.get("message", {}).get("content") or "")
                jsonschema.validate(out, schema)
            except (json.JSONDecodeError, jsonschema.ValidationError) as e:
                last = e
                continue
            res = LLMJsonResult(data=out, model=f"ollama:{model}", usage=total)
            res.duration_s = time.monotonic() - t0  # type: ignore[attr-defined]
            return res
        raise LLMParseError(f"本地模型结构化输出校验失败（重试 {_PARSE_ATTEMPTS} 次）：{str(last)[:300]}")

    def stream_chat(self, request: LLMRequest, *, model: str, effort: str | None, max_tokens: int,
                    control: object = None) -> Iterator[str]:
        raise LLMNotConfigured("Ollama 聊天未实现")
