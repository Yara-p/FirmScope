"""用量面板的模型 / effort 选择：只覆盖 ui_override.tasks 的 Claude 任务；claude_code 带 --effort；接口读写。"""

import json
import subprocess
from pathlib import Path

import pytest

from app.config import load_yaml_config
from app.llm import claude_code as cc
from app.llm.base import ChatMessage, LLMRequest
from app.llm.router import resolve_route
from app.llm.settings import load_override, save_override

ROUTING = load_yaml_config("llm_routing")


def test_default_follows_yaml_and_passes_effort_to_claude_code():
    r = resolve_route("extract_risk_factors", override={"model": None, "effort": None})
    assert (r.provider, r.model, r.effort) == ("claude_code", "claude-haiku-5-5", "low")
    assert resolve_route("chat", override={"model": None, "effort": None}).effort == "medium"
    assert resolve_route("risk_dedup_embedding", override={"model": "claude-opus-5-5", "effort": "max"}).effort is None


def test_override_applies_only_to_ui_tasks():
    ov = {"model": "claude-opus-5-5", "effort": "high"}
    assert "chat" in ROUTING["ui_override"]["tasks"]
    chat = resolve_route("chat", override=ov)
    assert (chat.model, chat.effort) == ("claude-opus-5-5", "high")
    ext = resolve_route("extract_risk_factors", override=ov)
    assert (ext.model, ext.effort) == ("claude-haiku-5-5", "low")
    emb = resolve_route("risk_dedup_embedding", override=ov)
    assert emb.provider == "ollama" and emb.model == "nomic-embed-text"


def test_partial_override_keeps_other_field():
    r = resolve_route("summarize_company", override={"model": None, "effort": "xhigh"})
    assert (r.model, r.effort) == ("claude-sonnet-5-5", "xhigh")


def test_route_reads_saved_setting_from_session(db_session):
    assert load_override(db_session) == {"model": None, "effort": None}
    save_override(db_session, "claude-haiku-5-5", "low")
    r = resolve_route("explain_metric", session=db_session)
    assert (r.model, r.effort) == ("claude-haiku-5-5", "low")
    with pytest.raises(ValueError):
        save_override(db_session, "gpt-x", None)
    with pytest.raises(ValueError):
        save_override(db_session, None, "ultracode")


def test_api_get_put(client):
    r = client.get("/api/llm/settings").json()
    assert r["model"] is None and r["effort"] is None
    assert [m["id"] for m in r["models"]] == ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
    assert r["efforts"] == ["low", "medium", "high", "xhigh", "max"]
    assert r["default"] == {"model": "claude-sonnet-5-5", "effort": "medium"}
    r = client.put("/api/llm/settings", json={"model": "claude-opus-5-5", "effort": "high"}).json()
    assert (r["model"], r["effort"]) == ("claude-opus-5-5", "high")
    assert client.put("/api/llm/settings", json={"model": "nope"}).status_code == 422
    r = client.put("/api/llm/settings", json={"model": None, "effort": None}).json()
    assert (r["model"], r["effort"]) == (None, None)


class _Runner:
    def __init__(self):
        self.cmd = None

    def __call__(self, cmd, **kw):
        self.cmd = cmd
        out = {"type": "result", "subtype": "success", "is_error": False, "result": "",
               "structured_output": {"a": "x"}, "usage": {}, "modelUsage": {"claude-opus-5-5": {"outputTokens": 1}}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out).encode(), b"")


def test_claude_code_passes_effort_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(cc, "find_cli", lambda: "claude.exe")
    monkeypatch.setattr(cc, "workdir", lambda: tmp_path)
    p = cc.ClaudeCodeProvider(runner=_Runner())
    assert "--effort" not in p.build_command("claude.exe", model="m", schema=None, system_file=None)
    runner = _Runner()
    req = LLMRequest(task="chat", messages=[ChatMessage("user", "hi")])
    r = cc.ClaudeCodeProvider(runner=runner).complete_json(
        req, {"type": "object"}, model="claude-opus-5-5", effort="high", max_tokens=1)
    assert runner.cmd[runner.cmd.index("--effort") + 1] == "high"
    assert runner.cmd[runner.cmd.index("--model") + 1] == "claude-opus-5-5"
    assert r.model == "claude-opus-5-5"
