"""阶段 0 冒烟测试：骨架能启动、配置能读、接口和迁移一致。不含任何财务数字。"""

from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from app.config import BACKEND_DIR, load_yaml_config
from app.data_sources.base import DataUnavailable, resolve_providers
from app.llm.base import ChatMessage, LLMRefusal, LLMRequest, LLMTruncated
from app.llm.claude import ClaudeProvider
from app.llm.router import resolve_route
from app.models import Base


def test_health_reports_config_without_secrets(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["database"] is True
    assert set(body["configured"]) == {"sec_user_agent", "anthropic_api_key", "fmp_api_key"}
    assert all(isinstance(v, bool) for v in body["configured"].values())


@pytest.mark.parametrize("name", ["sources", "llm_routing", "thresholds"])
def test_yaml_configs_load(name):
    assert load_yaml_config(name)


def test_llm_routing_task_override_and_default():
    assert resolve_route("extract_risk_factors").model == "claude-haiku-5-5"
    fallback = resolve_route("some_unlisted_task")
    defaults = load_yaml_config("llm_routing")["defaults"]
    assert fallback.model == defaults["model"]
    assert resolve_route("risk_dedup_embedding").effort is None  # ollama 任务不带 effort


def test_resolve_providers_skips_unimplemented():
    import app.data_sources.sec  # noqa: F401  注册 SEC 数据源

    assert [p.name for p in resolve_providers("financial_facts")] == ["sec_xbrl"]
    import app.data_sources.alphavantage  # noqa: F401  注册股价数据源

    assert [p.name for p in resolve_providers("prices")] == ["alphavantage"]
    assert resolve_providers("treasury_yields") == []  # FRED 尚未实现
    with pytest.raises(KeyError):
        resolve_providers("no_such_field")


def test_data_unavailable_carries_reason():
    e = DataUnavailable("该公司未披露存货", provider="sec_xbrl")
    assert e.reason == "该公司未披露存货" and e.provider == "sec_xbrl"


def test_migrations_match_models(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    tables = set(inspect(create_engine(url)).get_table_names()) - {"alembic_version"}
    assert tables == set(Base.metadata.tables)


# ---- ClaudeProvider：用假客户端验证请求构造和错误处理，不发真实请求 ----

class _FakeStream:
    def __init__(self, message):
        self._m = message
        self.text_stream = iter([b.text for b in message.content if b.type == "text"])

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self._m


class _FakeMessages:
    def __init__(self, messages):
        self._messages = list(messages)
        self.calls = []

    def stream(self, **params):
        self.calls.append(params)
        return _FakeStream(self._messages.pop(0))


def _msg(text, stop="end_turn", model="claude-haiku-5-5"):
    usage = SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop,
                           stop_details=None, model=model, usage=usage)


def _provider(*messages):
    fake = _FakeMessages(messages)
    client = SimpleNamespace(messages=fake, beta=SimpleNamespace(messages=fake))
    return ClaudeProvider(client=client), fake


REQ = LLMRequest(task="t", stable_system="框架", system="本次", messages=[ChatMessage("user", "hi")])


def test_complete_json_builds_schema_and_cache_breakpoint():
    p, fake = _provider(_msg('{"a": 1}'))
    out = p.complete_json(REQ, {"type": "object"}, model="claude-haiku-5-5", effort="low", max_tokens=100)
    assert out.data == {"a": 1}
    call = fake.calls[0]
    assert call["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": {"type": "object"}}}
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in call["system"][1]
    assert "fallbacks" not in call


def test_complete_json_enables_server_fallback_for_supported_models():
    p, fake = _provider(_msg('{}', model="claude-sonnet-5-5"))
    p.complete_json(REQ, {"type": "object"}, model="claude-sonnet-5-5", effort=None, max_tokens=100)
    assert fake.calls[0]["fallbacks"] == "default"


def test_complete_json_retries_then_raises_on_bad_json():
    from app.llm.base import LLMParseError

    p, _ = _provider(_msg("not json"), _msg("still not"))
    with pytest.raises(LLMParseError):
        p.complete_json(REQ, {"type": "object"}, model="claude-haiku-5-5", effort=None, max_tokens=100)


@pytest.mark.parametrize("stop,exc", [("refusal", LLMRefusal), ("max_tokens", LLMTruncated)])
def test_stop_reasons_raise(stop, exc):
    p, _ = _provider(_msg("{}", stop=stop))
    with pytest.raises(exc):
        p.complete_json(REQ, {"type": "object"}, model="claude-haiku-5-5", effort=None, max_tokens=100)


def test_stream_chat_yields_text():
    p, _ = _provider(_msg("你好"))
    parts = list(p.stream_chat(REQ, model="claude-haiku-5-5", effort=None, max_tokens=100))
    assert "".join(x for x in parts if isinstance(x, str)) == "你好"
    assert type(parts[-1]).__name__ == "ChatDone"
