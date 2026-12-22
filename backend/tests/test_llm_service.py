"""llm_cache 去重、llm_usage 记录、限流暂停（SPEC 6.2、6.5、6.1 额度保护）。"""

import pytest
from sqlalchemy import select

from app.llm import service
from app.llm.base import LLMJsonResult, LLMRateLimited, LLMUsage
from app.models import LLMCache, LLMUsageRow

SCHEMA = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}


class Provider:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.calls = 0

    def complete_json(self, request, schema, *, model, effort, max_tokens):
        self.calls += 1
        return self.behaviour()


def _ok():
    return LLMJsonResult({"a": "x"}, "claude-haiku-5-5", LLMUsage(100, 20, 5, 1), cost_usd=0.002, session_id="s")


@pytest.fixture(autouse=True)
def tmp_inflight(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "inflight_path", lambda: tmp_path / "inflight.json")


def _run(db, p):
    return service.run_json_task(db, task="extract_risk_factors", prompt_version="v1", system="s", prompt="p",
                                 schema=SCHEMA, ctx=service.TaskContext(None, "MSFT", "acc"), provider_override=p)


def test_cache_dedup_and_usage_rows(db_session):
    p = Provider(_ok)
    r1 = _run(db_session, p)
    r2 = _run(db_session, p)
    assert r1.called and not r2.called and p.calls == 1
    assert db_session.execute(select(LLMCache)).scalars().all().__len__() == 1
    rows = db_session.execute(select(LLMUsageRow).order_by(LLMUsageRow.id)).scalars().all()
    assert [r.cache_hit for r in rows] == [False, True]
    assert rows[0].input_tokens == 100 and rows[0].cost_usd == 0.002 and rows[0].provider == "claude_code"


def test_rate_limit_pauses_queue(db_session):
    def limited():
        raise LLMRateLimited("limit", "3:45pm", None)

    with pytest.raises(LLMRateLimited):
        _run(db_session, Provider(limited))
    assert service.pause_state(db_session) is not None
    p = Provider(_ok)
    with pytest.raises(LLMRateLimited):
        service.run_json_task(db_session, task="extract_risk_factors", prompt_version="v1", system="s",
                              prompt="other", schema=SCHEMA, ctx=service.TaskContext(), provider_override=p)
    assert p.calls == 0                                   # 暂停期间不再调用
    row = db_session.execute(select(LLMUsageRow).where(LLMUsageRow.rate_limited.is_(True))).scalar_one()
    assert row.resets_at_text == "3:45pm"
