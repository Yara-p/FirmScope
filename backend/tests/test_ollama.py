"""Ollama provider：请求参数、上下文大小、截断检测、schema 校验。不连接真实 Ollama。"""

import json

import httpx
import pytest

from app.llm import ollama as ol
from app.llm.base import ChatMessage, LLMError, LLMParseError, LLMRequest

SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


class FakePost:
    def __init__(self, replies):
        self.replies = list(replies)
        self.bodies = []

    def __call__(self, url, json=None, timeout=None):
        self.bodies.append(json)
        return httpx.Response(200, json=self.replies.pop(0))


def _reply(content, prompt=50, done="stop"):
    return {"message": {"role": "assistant", "content": content}, "prompt_eval_count": prompt, "eval_count": 7,
            "done_reason": done}


def _req(text="hello world"):
    return LLMRequest(task="t", messages=[ChatMessage("user", text)], stable_system="SYS")


def test_request_body_and_usage():
    post = FakePost([_reply(json.dumps({"text": "短语"}))])
    r = ol.OllamaProvider(post).complete_json(_req(), SCHEMA, model="qwen3.5:9b", effort=None, max_tokens=1000)
    assert r.data == {"text": "短语"} and r.model == "ollama:qwen3.5:9b" and r.usage.input_tokens == 50
    b = post.bodies[0]
    assert b["format"] == SCHEMA and b["think"] is False and b["stream"] is False
    assert b["messages"][0] == {"role": "system", "content": "SYS"}
    assert b["options"]["temperature"] == 0 and b["options"]["num_ctx"] >= 4096


def test_context_grows_with_input_and_has_cap():
    assert ol.context_size(100, 1000, 32768) == 4096
    assert ol.context_size(20000, 4096, 32768) == 32768
    with pytest.raises(LLMError):
        ol.context_size(40000, 4096, 32768)


def test_truncated_prompt_is_rejected():
    post = FakePost([_reply(json.dumps({"text": "x"}), prompt=10)])
    with pytest.raises(LLMError, match="截断"):
        ol.OllamaProvider(post).complete_json(_req("word " * 2000), SCHEMA, model="m", effort=None, max_tokens=100)


def test_schema_violation_retries_then_fails():
    post = FakePost([_reply(json.dumps({"wrong": 1})), _reply("not json")])
    with pytest.raises(LLMParseError):
        ol.OllamaProvider(post).complete_json(_req(), SCHEMA, model="m", effort=None, max_tokens=100)
    assert len(post.bodies) == 2
