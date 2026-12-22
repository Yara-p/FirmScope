"""AI 功能就绪检查（app/llm/access.py）：订阅登录优先、API key 备选、都没有时锁住，且不返回任何凭据。"""

from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.llm import access, claude_code
from app.llm.access import LLMNotReady, route_for_call
from app.llm.router import Route


def _settings(key=None):
    return SimpleNamespace(anthropic_api_key=SecretStr(key) if key else None)


def _patch_cli(monkeypatch, *, found=True, status=None, key=None):
    def find():
        if not found:
            raise claude_code.LLMNotConfigured("找不到 Claude Code CLI")
        return "/x/claude"
    monkeypatch.setattr(claude_code, "find_cli", find)
    monkeypatch.setattr(claude_code.ClaudeCodeProvider, "auth_status", lambda self: status or {"loggedIn": False})
    monkeypatch.setattr(access, "get_settings", lambda: _settings(key))


def test_no_cli_no_key_is_locked(monkeypatch):
    _patch_cli(monkeypatch, found=False)
    st = access._check()
    assert st["ready"] is False and st["mode"] is None and st["reason"] == "no_cli" and not st["cli_found"]


def test_subscription_login_preferred_over_api_key(monkeypatch):
    _patch_cli(monkeypatch, status={"loggedIn": True, "authMethod": "claude.ai"}, key="k")
    st = access._check()
    assert st["ready"] and st["mode"] == "subscription" and st["reason"] is None


def test_api_key_fallback_and_no_secret_in_status(monkeypatch):
    _patch_cli(monkeypatch, status={"loggedIn": True, "authMethod": "console_api_key"}, key="secret-value")
    st = access._check()
    assert st["ready"] and st["mode"] == "api_key" and st["reason"] == "not_subscription"
    assert "secret-value" not in repr(st)


def test_not_logged_in(monkeypatch):
    _patch_cli(monkeypatch, status={"loggedIn": False})
    st = access._check()
    assert not st["ready"] and st["reason"] == "not_logged_in" and st["reason_text"]


def _status(monkeypatch, **kw):
    st = {"ready": True, "mode": "subscription", "api_key_configured": False, "reason_text": None, **kw}
    monkeypatch.setattr(access, "ai_status", lambda force=False: dict(st))


ROUTE = Route(provider="claude_code", model="claude-sonnet-5-5", effort="medium", max_tokens=100)


def test_route_for_call(monkeypatch):
    _status(monkeypatch)
    assert route_for_call(ROUTE) == ROUTE
    _status(monkeypatch, mode="api_key", api_key_configured=True)
    r = route_for_call(ROUTE)
    assert r.provider == "claude_api" and r.model == ROUTE.model and r.effort == "medium"
    _status(monkeypatch, ready=False, mode=None, reason_text="Claude Code 还没有登录")
    with pytest.raises(LLMNotReady, match="还没有登录"):
        route_for_call(ROUTE)
    ollama = Route(provider="ollama", model="nomic-embed-text", effort=None, max_tokens=100)
    assert route_for_call(ollama) == ollama          # 本地模型不检查


def test_run_json_task_locked_but_cache_still_served(monkeypatch, db_session):
    from app.llm import service
    from app.models import LLMCache

    _status(monkeypatch, ready=False, mode=None, reason_text="没有找到 Claude Code")
    schema = {"type": "object"}
    ctx = service.TaskContext(None, "MSFT", "acc")
    with pytest.raises(LLMNotReady):
        service.run_json_task(db_session, task="extract_risk_factors", prompt_version="v1", system="s", prompt="p",
                              schema=schema, ctx=ctx)
    route = service.resolve_route("extract_risk_factors", session=db_session)
    db_session.add(LLMCache(task_type="extract_risk_factors", input_hash=service.input_hash("s", "p", schema),
                            model=route.model, prompt_version="v1", output={"ok": True}, usage={}))
    db_session.commit()
    res = service.run_json_task(db_session, task="extract_risk_factors", prompt_version="v1", system="s", prompt="p",
                                schema=schema, ctx=ctx)
    assert res.data == {"ok": True} and res.called is False


def test_auth_endpoint_and_locked_extract(monkeypatch, client, db_session):
    from app.models import Company

    _status(monkeypatch, ready=False, mode=None, reason="no_cli", reason_text="没有找到 Claude Code", checked_at=1.0)
    body = client.get("/api/llm/auth?refresh=true").json()
    assert body["ready"] is False and body["reason"] == "no_cli" and "checked_at" not in body
    db_session.add(Company(cik="0000789019", ticker="MSFT", name="MICROSOFT CORP"))
    db_session.commit()
    r = client.post("/api/company/MSFT/extract")
    assert r.status_code == 503 and r.json()["code"] == "ai_not_ready" and r.json()["retryable"] is False


def test_clean_env_drops_api_key():
    env = claude_code.clean_env({"ANTHROPIC_API_KEY": "x", "CLAUDE_CODE_SIMPLE": "1", "PATH": "p"})
    assert env == {"PATH": "p"}


def test_damodaran_period_label():
    from datetime import date

    from app.pipeline.setup_data import damodaran_period
    assert damodaran_period(date(2026, 12, 15)) == "2026"
    assert damodaran_period(date(2027, 1, 10)) == "2026"   # 1 月官网可能还没更新
