"""claude_code provider：命令参数、环境变量清理、结果解析、限流识别。不真正调用 CLI。"""

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.llm import claude_code as cc
from app.llm.base import ChatMessage, LLMNotConfigured, LLMParseError, LLMRateLimited, LLMRequest

FIX = Path(__file__).resolve().parent / "fixtures" / "llm"
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"],
          "additionalProperties": False}


class FakeRunner:
    def __init__(self, outputs: list[tuple[int, bytes]]):
        self.outputs = list(outputs)
        self.calls: list[dict] = []

    def __call__(self, cmd, **kw):
        self.calls.append({"cmd": cmd, **kw})
        code, out = self.outputs.pop(0)
        return subprocess.CompletedProcess(cmd, code, out, b"")


@pytest.fixture(autouse=True)
def fake_cli(monkeypatch, tmp_path):
    monkeypatch.setattr(cc, "find_cli", lambda: "claude.exe")
    monkeypatch.setattr(cc, "workdir", lambda: tmp_path)


def _req() -> LLMRequest:
    return LLMRequest(task="t", messages=[ChatMessage("user", "hello")], stable_system="SYS")


def _ok(data: dict, cost: float = 0.01) -> tuple[int, bytes]:
    return 0, json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "",
                          "structured_output": data, "session_id": "s1", "total_cost_usd": cost,
                          "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 3,
                                    "cache_creation_input_tokens": 2},
                          "modelUsage": {"claude-haiku-5-5": {"outputTokens": 5}}}).encode()


def test_clean_env_drops_all_claude_and_anthropic_vars():
    env = cc.clean_env({"ANTHROPIC_API_KEY": "x", "ANTHROPIC_AUTH_TOKEN": "y", "ANTHROPIC_BASE_URL": "z",
                        "CLAUDE_CODE_SIMPLE": "1", "CLAUDECODE": "1", "PATH": "p", "USERPROFILE": "u"})
    assert env == {"PATH": "p", "USERPROFILE": "u"}


def test_command_flags_follow_spec():
    p = cc.ClaudeCodeProvider(runner=FakeRunner([]))
    cmd = p.build_command("claude.exe", model="claude-haiku-5-5", schema=SCHEMA, system_file=Path("s.md"))
    assert cmd[:2] == ["claude.exe", "-p"]
    assert cmd[cmd.index("--output-format") + 1] == "stream-json" and "--verbose" in cmd
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--disallowedTools") + 1] == "mcp__*"
    assert "--no-session-persistence" in cmd and "--bare" not in cmd
    assert json.loads(cmd[cmd.index("--json-schema") + 1]) == SCHEMA
    assert cmd[cmd.index("--append-system-prompt-file") + 1] == "s.md"


def test_success_reads_structured_output_and_usage(tmp_path):
    runner = FakeRunner([_ok({"answer": "ok"})])
    r = cc.ClaudeCodeProvider(runner=runner).complete_json(_req(), SCHEMA, model="claude-haiku-5-5", effort=None,
                                                           max_tokens=100)
    assert r.data == {"answer": "ok"} and r.cost_usd == 0.01 and r.session_id == "s1"
    assert (r.usage.input_tokens, r.usage.output_tokens, r.usage.cache_read_input_tokens) == (10, 5, 3)
    call = runner.calls[0]
    assert call["input"] == b"hello"                      # prompt 走 stdin
    assert call["cwd"] == str(tmp_path)
    assert not any(k.upper().startswith(("ANTHROPIC_", "CLAUDE")) for k in call["env"])
    sys_file = Path(call["cmd"][call["cmd"].index("--append-system-prompt-file") + 1])
    assert sys_file.read_text(encoding="utf-8") == "SYS"


def test_schema_violation_retries_then_fails():
    runner = FakeRunner([_ok({"wrong": 1}), _ok({"wrong": 2})])
    with pytest.raises(LLMParseError):
        cc.ClaudeCodeProvider(runner=runner).complete_json(_req(), SCHEMA, model="m", effort=None, max_tokens=1)
    assert len(runner.calls) == 2


def test_real_not_logged_in_output_is_not_configured():
    """真实 CLI 输出（未登录时录制）。"""
    out = (FIX / "cli_not_logged_in.json").read_bytes()
    with pytest.raises(LLMNotConfigured):
        cc.ClaudeCodeProvider(runner=FakeRunner([(1, out)])).complete_json(_req(), SCHEMA, model="m", effort=None,
                                                                           max_tokens=1)


def test_usage_limit_text_is_rate_limited():
    # 文档只给了交互界面的提示格式，这里按该格式构造 CLI 结果（不是财务数据）
    out = json.dumps({"type": "result", "subtype": "success", "is_error": True,
                      "result": "You've hit your session limit · resets 3:45pm"}).encode()
    with pytest.raises(LLMRateLimited) as e:
        cc.ClaudeCodeProvider(runner=FakeRunner([(1, out)])).complete_json(_req(), SCHEMA, model="m", effort=None,
                                                                           max_tokens=1)
    assert e.value.resets_at_text == "3:45pm"
    assert isinstance(e.value.resets_at, datetime)


def test_parse_reset_formats():
    now = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    raw, dt = cc.parse_reset("You've hit your weekly limit · resets Mon 12:00am", now)
    assert raw == "Mon 12:00am" and dt is not None and dt > now
    raw, dt = cc.parse_reset("Claude AI usage limit reached|1764770000", now)
    assert dt == datetime.fromtimestamp(1764770000, UTC)
    assert cc.parse_reset("something else", now) == (None, None)


def test_workdir_inside_repo_is_refused(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(cc, "load_yaml_config", lambda name: {"claude_code": {"workdir": "data/claude_workdir"}})
    with pytest.raises(LLMNotConfigured):
        cc.workdir()


def test_require_subscription():
    cc.require_subscription({"loggedIn": True, "authMethod": "claude.ai"})
    with pytest.raises(LLMNotConfigured):
        cc.require_subscription({"loggedIn": False, "authMethod": "none"})
    with pytest.raises(LLMNotConfigured):
        cc.require_subscription({"loggedIn": True, "authMethod": "api_key"})


def test_parse_stream_reads_result_and_rate_limit():
    from app.llm.claude_code import parse_stream
    # 事件结构来自 2026-12-03 实测的 stream-json 输出（字段名照抄；比例为结构占位，不是财务数据）
    lines = [
        json.dumps({"type": "system", "subtype": "init", "apiKeySource": "none"}),
        json.dumps({"type": "rate_limit_event", "rate_limit_info": {
            "status": "allowed", "rateLimitType": "five_hour", "resetsAt": 1, "overageStatus": "rejected",
            "unifiedWindows": {"five_hour": {"utilization": 0.5, "resetsAt": 1, "status": "allowed"}}}}),
        json.dumps({"type": "assistant", "message": {}}),
        json.dumps({"type": "result", "subtype": "success", "is_error": False, "structured_output": {"a": 1}}),
    ]
    d = parse_stream("\n".join(lines))
    assert d["structured_output"] == {"a": 1}
    assert d["_rate_limit"]["unifiedWindows"]["five_hour"]["utilization"] == 0.5
    assert d["_api_key_source"] == "none"


def test_parse_stream_accepts_single_json_object():
    from app.llm.claude_code import parse_stream
    d = parse_stream(json.dumps({"type": "result", "is_error": False, "result": "x"}))
    assert d["result"] == "x" and "_rate_limit" not in d
    assert parse_stream("not json") is None
