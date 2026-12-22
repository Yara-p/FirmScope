"""AI 对话：claude_code 流式解析、prompt 拼接、对话 API（SSE、停止、软上限、历史）。不调用真实 CLI。"""

from __future__ import annotations

import io
import json
import threading
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db import get_session_factory
from app.llm import chat as chat_service
from app.llm import claude_code as cc
from app.llm.base import ChatControl, ChatDone, ChatMessage, LLMRateLimited, LLMRequest, LLMUsage
from app.main import app
from app.models import ChatMessageRow, ChatSession, Company, LLMUsageRow


# ---------------------------------------------------------------- claude_code 流式解析

def _line(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")


def _delta(text: str) -> bytes:
    return _line({"type": "stream_event", "event": {"type": "content_block_delta",
                                                     "delta": {"type": "text_delta", "text": text}}})


RESULT_OK = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.01, "session_id": "s1",
             "usage": {"input_tokens": 3, "output_tokens": 7, "cache_read_input_tokens": 100,
                       "cache_creation_input_tokens": 50},
             "modelUsage": {"claude-sonnet-5-5": {"outputTokens": 7}}}


class FakeProc:
    def __init__(self, lines: list[bytes], returncode: int = 0, block: threading.Event | None = None):
        self.stdin = io.BytesIO()
        self.stdin.close = lambda: None  # type: ignore[method-assign]  # 保留写入内容供断言
        self._lines = lines
        self._block = block
        self.returncode = returncode
        self.killed = False
        self.stdout = self._iter()

    def _iter(self):
        for i, line in enumerate(self._lines):
            if self._block is not None and i == 1:
                self._block.wait(5)
                if self.killed:
                    return
            yield line

    def wait(self, timeout=None):
        return -9 if self.killed else self.returncode

    def poll(self):
        return self.wait()

    def kill(self):
        self.killed = True
        if self._block is not None:
            self._block.set()


class FakePopen:
    def __init__(self, proc: FakeProc):
        self.proc = proc
        self.cmd: list[str] | None = None

    def __call__(self, cmd, **kw):
        self.cmd = cmd
        self.kw = kw
        return self.proc


@pytest.fixture(autouse=True)
def fake_cli(monkeypatch, tmp_path):
    monkeypatch.setattr(cc, "find_cli", lambda: "claude")
    monkeypatch.setattr(cc, "workdir", lambda: tmp_path)


REQ = LLMRequest(task="chat", messages=[ChatMessage("user", "ROE 是什么")], stable_system="框架")


def test_stream_chat_yields_deltas_then_done():
    popen = FakePopen(FakeProc([_line({"type": "system", "subtype": "init"}), _delta("ROE "), _delta("= Net Income"),
                                _line({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}),
                                _line(RESULT_OK)]))
    parts = list(cc.ClaudeCodeProvider(popen=popen).stream_chat(REQ, model="claude-sonnet-5-5", effort=None,
                                                                 max_tokens=100))
    assert parts[:2] == ["ROE ", "= Net Income"]
    done = parts[-1]
    assert isinstance(done, ChatDone) and not done.stopped
    assert done.usage == LLMUsage(3, 7, 100, 50)
    assert done.cost_usd == 0.01 and done.rate_limit == {"status": "allowed"}
    assert "--include-partial-messages" in popen.cmd and "--no-session-persistence" in popen.cmd
    assert "--append-system-prompt-file" in popen.cmd
    assert popen.proc.stdin.getvalue().decode("utf-8") == "ROE 是什么"
    assert not any(k.upper().startswith("ANTHROPIC_") for k in popen.kw["env"])


def test_stream_chat_rate_limited_text_raises():
    popen = FakePopen(FakeProc([b"You've hit your session limit \xc2\xb7 resets 3:45pm\n"], returncode=1))
    with pytest.raises(LLMRateLimited):
        list(cc.ClaudeCodeProvider(popen=popen).stream_chat(REQ, model="m", effort=None, max_tokens=1))


def test_stream_chat_error_result_raises():
    from app.llm.base import LLMError
    err = {**RESULT_OK, "is_error": True, "subtype": "error_during_execution", "result": "boom"}
    popen = FakePopen(FakeProc([_line(err)], returncode=1))
    with pytest.raises(LLMError, match="boom"):
        list(cc.ClaudeCodeProvider(popen=popen).stream_chat(REQ, model="m", effort=None, max_tokens=1))


def test_stream_chat_cancel_kills_process():
    block = threading.Event()
    proc = FakeProc([_delta("一"), _delta("二"), _line(RESULT_OK)], block=block)
    control = ChatControl()
    gen = cc.ClaudeCodeProvider(popen=FakePopen(proc)).stream_chat(REQ, model="m", effort=None, max_tokens=1,
                                                                    control=control)
    assert next(gen) == "一"
    control.cancel()
    rest = list(gen)
    assert proc.killed
    assert len(rest) == 1 and isinstance(rest[0], ChatDone) and rest[0].stopped


# ---------------------------------------------------------------- prompt 拼接

def _msg(role, content, quotes=None, status="done"):
    return ChatMessageRow(role=role, content=content, quotes=quotes, status=status)


def test_build_prompt_single_message_with_quote():
    p = chat_service.build_prompt([_msg("user", "解释一下", [{"text": "Net Debt / EBITDA", "ticker": "MSFT",
                                                             "module": "关键财务"}])])
    assert p == "引用（MSFT · 关键财务）：\n> Net Debt / EBITDA\n\n解释一下"


def test_build_prompt_includes_history_and_skips_errors():
    p = chat_service.build_prompt([
        _msg("user", "第一问"), _msg("assistant", "第一答"),
        _msg("user", "第二问"), _msg("assistant", "", status="error"),
        _msg("user", "第三问"),
    ])
    assert p.startswith("以下是我们最近的对话记录")
    assert "【我】\n第一问" in p and "【你】\n第一答" in p and "【我】\n第二问" in p
    assert p.count("【你】") == 1
    assert p.endswith("现在请回答我的新消息：\n\n第三问")


def test_response_language_is_selected_per_message():
    assert "Answer in English" in chat_service.framework_text()
    assert "用简体中文回答" in chat_service.framework_text("zh")
    assert "用英文名" in chat_service.framework_text("mix")
    assert "Answer in English" in chat_service.framework_text("en")


def test_framework_text_has_notes_and_metric_formulas():
    t = chat_service.framework_text()
    assert "避坑清单" in t and "实战速查表" in t
    assert "Return on Invested Capital：NOPAT / Average Invested Capital" in t


# ---------------------------------------------------------------- API

class FakeChatProvider:
    def __init__(self, parts):
        self.parts = parts
        self.requests: list[LLMRequest] = []

    def stream_chat(self, request, *, model, effort, max_tokens, control=None):
        self.requests.append(request)
        yield from self.parts


@pytest.fixture
def api(client, db_session, monkeypatch):
    factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    app.dependency_overrides[get_session_factory] = lambda: factory
    db_session.add(Company(cik="0000789019", ticker="MSFT", name="MICROSOFT CORP", sic="7372"))
    db_session.commit()
    provider = FakeChatProvider(["**ROE** ", "是净资产收益率。",
                                 ChatDone(model="claude-sonnet-5-5", usage=LLMUsage(10, 20, 0, 0), cost_usd=0.002)])
    monkeypatch.setattr(chat_service, "get_provider", lambda name: provider)
    monkeypatch.setattr(chat_service, "inflight_path", lambda: Path(db_session.get_bind().url.database + ".inflight"))
    return client, provider, factory


def _events(resp) -> list[dict]:
    return [json.loads(chunk[len("data: "):]) for chunk in resp.text.split("\n\n") if chunk.startswith("data: ")]


def test_chat_flow_saves_history_and_usage(api):
    client, provider, factory = api
    sid = client.post("/api/chat/sessions", json={"ticker": "msft"}).json()["id"]
    r = client.post(f"/api/chat/sessions/{sid}/messages",
                    json={"content": "解释一下", "quotes": [{"text": "ROE", "module": "关键财务", "ticker": "MSFT"}]})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    evs = _events(r)
    assert [e["type"] for e in evs] == ["user", "delta", "delta", "done"]
    assert evs[-1]["message"]["content"] == "**ROE** 是净资产收益率。"
    # 系统提示词带框架和公司；prompt 带引用
    req = provider.requests[0]
    assert "避坑清单" in req.stable_system and "MICROSOFT CORP（MSFT" in req.system
    assert req.messages[0].content.startswith("引用（MSFT · 关键财务）")

    detail = client.get(f"/api/chat/sessions/{sid}").json()
    assert detail["session"]["title"] == "解释一下"
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][0]["quotes"][0]["text"] == "ROE"
    with factory() as s:
        u = s.execute(select(LLMUsageRow)).scalar_one()
        assert (u.task_type, u.ticker, u.input_tokens, u.output_tokens) == ("chat", "MSFT", 10, 20)

    listed = client.get("/api/chat/sessions", params={"ticker": "MSFT"}).json()
    assert listed[0]["id"] == sid and listed[0]["message_count"] == 2 and listed[0]["preview"].startswith("ROE")
    from app.api.chat import _plain
    assert _plain("**一句话：** ROE\n- 第一点\n\n`x`") == "一句话： ROE 第一点 x"
    assert client.get("/api/chat/sessions", params={"scope": "general"}).json() == []

    # 第二轮带上历史
    client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "那 ROIC 呢"})
    assert "【我】" in provider.requests[1].messages[0].content


def test_general_session_and_delete(api):
    client, _, factory = api
    sid = client.post("/api/chat/sessions", json={"ticker": None}).json()["id"]
    client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "PEG 是什么"})
    assert client.get("/api/chat/sessions", params={"scope": "general"}).json()[0]["ticker"] is None
    assert client.delete(f"/api/chat/sessions/{sid}").status_code == 200
    with factory() as s:
        assert s.execute(select(ChatMessageRow)).first() is None
        assert s.execute(select(ChatSession)).first() is None


def test_empty_message_rejected(api):
    client, _, _ = api
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    assert client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "  "}).status_code == 422


def test_soft_limit_requires_confirmation(api, monkeypatch, db_session):
    client, _, _ = api
    monkeypatch.setattr(chat_service, "load_yaml_config", lambda name: {"usage": {"soft_limit_tokens_5h": 100}})
    db_session.add(LLMUsageRow(task_type="chat", provider="claude_code", model="m", input_tokens=150))
    db_session.commit()
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    r = client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "hi"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "over_soft_limit"
    r = client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "hi", "confirm_over_limit": True})
    assert r.status_code == 200 and _events(r)[-1]["type"] == "done"


def test_provider_error_saved_as_error_message(api, monkeypatch):
    client, _, factory = api
    from app.llm.base import LLMError

    class Boom:
        def stream_chat(self, *a, **k):
            yield "部分"
            raise LLMError("网络断了")

    monkeypatch.setattr(chat_service, "get_provider", lambda name: Boom())
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    evs = _events(client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "hi"}))
    assert evs[-1]["type"] == "error" and evs[-1]["message"]["content"] == "部分"
    with factory() as s:
        assert s.execute(select(LLMUsageRow)).scalar_one().error == "网络断了"


def test_pid_alive_does_not_signal(monkeypatch):
    """Windows 上 os.kill(pid, 0) 会发送 Ctrl+C；pid_alive 不能调用它。"""
    import os

    from app.llm.service import pid_alive
    if os.name == "nt":
        monkeypatch.setattr(os, "kill", lambda *a: (_ for _ in ()).throw(AssertionError("不应调用 os.kill")))
    assert pid_alive(os.getpid())
    assert not pid_alive(0)


# ---------------------------------------------------------------- 整理到笔记

class FakeJsonProvider:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def complete_json(self, request, schema, *, model, effort, max_tokens):
        import jsonschema

        from app.llm.base import LLMJsonResult
        jsonschema.validate(self.data, schema)
        self.calls.append(request)
        return LLMJsonResult(data=self.data, model=model, usage=LLMUsage(5, 6, 0, 0), cost_usd=0.001)


NOTE = {"title": "订阅收入确认", "key_points": [{"term": "Deferred Revenue", "explanation": "已收款未确认的收入"},
                                             {"term": " ", "explanation": ""}],
        "discussion": ["订阅按期确认", "  "], "conclusion": "看 Deferred Revenue 增速"}


def test_summarize_session_to_note_and_list(api, monkeypatch):
    client, _, factory = api
    from app.llm import service
    fake = FakeJsonProvider(NOTE)
    monkeypatch.setattr(service, "get_provider", lambda name: fake)
    sid = client.post("/api/chat/sessions", json={"ticker": "MSFT"}).json()["id"]
    assert client.post(f"/api/notes/from-session/{sid}").status_code == 422   # 还没有回答
    client.post(f"/api/chat/sessions/{sid}/messages",
                json={"content": "订阅怎么确认收入", "quotes": [{"text": "云服务订阅", "module": "公司画像"}]})
    r = client.post(f"/api/notes/from-session/{sid}")
    assert r.status_code == 200
    n = r.json()
    assert n["title"] == "订阅收入确认" and n["ticker"] == "MSFT" and n["message_count"] == 2
    assert n["key_points"] == [{"term": "Deferred Revenue", "explanation": "已收款未确认的收入"}]
    assert n["discussion"] == ["订阅按期确认"] and n["conversation_start"] and n["conversation_end"]
    prompt = fake.calls[0].messages[0].content
    assert "MICROSOFT CORP（MSFT）" in prompt and "【我】" in prompt and "云服务订阅" in prompt
    assert fake.calls[0].task == "summarize_chat_note"

    # 再次整理：同一段对话覆盖同一份笔记，内容没变时命中缓存不调用
    r2 = client.post(f"/api/notes/from-session/{sid}").json()
    assert r2["id"] == n["id"] and len(fake.calls) == 1
    assert [x["id"] for x in client.get("/api/notes", params={"ticker": "MSFT"}).json()] == [n["id"]]
    assert client.get(f"/api/notes/by-session/{sid}").json()["id"] == n["id"]
    assert client.get("/api/notes", params={"scope": "general"}).json() == []

    # 删除对话后笔记保留；可以改名、删除
    client.delete(f"/api/chat/sessions/{sid}")
    kept = client.get("/api/notes", params={"ticker": "MSFT"}).json()[0]
    assert kept["session_id"] is None
    assert client.patch(f"/api/notes/{n['id']}", json={"title": "新名字"}).json()["title"] == "新名字"
    assert client.delete(f"/api/notes/{n['id']}").status_code == 200
    assert client.get("/api/notes", params={"ticker": "MSFT"}).json() == []


# ---------------------------------------------------------------- 历史压缩（用户 2026-12-08）

def test_build_prompt_with_summary_and_recent():
    p = chat_service.build_prompt([_msg("user", "第五问"), _msg("assistant", "第五答"), _msg("user", "第六问")],
                                  summary="之前聊了 ROE 和 ROIC")
    assert p.startswith("更早对话的摘要")
    assert "之前聊了 ROE 和 ROIC" in p and "【我】\n第五问" in p
    assert p.endswith("现在请回答我的新消息：\n\n第六问")
    # 只有摘要、没有最近记录时也带上摘要
    assert "之前聊了" in chat_service.build_prompt([_msg("user", "新问题")], summary="之前聊了")


def _seed_turns(factory, sid, n_pairs):
    from app.models import ChatMessageRow as Row
    with factory() as s:
        for i in range(n_pairs):
            s.add(Row(session_id=sid, role="user", content=f"问{i}"))
            s.add(Row(session_id=sid, role="assistant", content=f"答{i}"))
        s.commit()


def test_short_history_sent_verbatim_without_summary(api, monkeypatch):
    client, provider, factory = api
    monkeypatch.setattr(chat_service, "history_settings", lambda: (4, 4))
    sid = client.post("/api/chat/sessions", json={"ticker": "MSFT"}).json()["id"]
    _seed_turns(factory, sid, 3)                     # 6 条 < 4 + 4：不摘要
    client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "新问题"})
    prompt = provider.requests[-1].messages[0].content
    assert "更早对话的摘要" not in prompt and "【我】\n问0" in prompt


def test_long_history_folds_into_summary(api, monkeypatch):
    client, provider, factory = api
    from app.llm import service
    fake = FakeJsonProvider({"summary": "讨论过 Free Cash Flow 的口径"})
    monkeypatch.setattr(service, "get_provider", lambda name: fake)
    monkeypatch.setattr(chat_service, "history_settings", lambda: (4, 4))
    sid = client.post("/api/chat/sessions", json={"ticker": "MSFT"}).json()["id"]
    _seed_turns(factory, sid, 5)                     # 10 条 ≥ 4 + 4：前 6 条并入摘要，原样带最近 4 条
    client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "新问题"})
    assert len(fake.calls) == 1 and fake.calls[0].task == "summarize_chat_history"
    folded = fake.calls[0].messages[0].content
    assert "问0" in folded and "答2" in folded and "问3" not in folded
    prompt = provider.requests[-1].messages[0].content
    assert "讨论过 Free Cash Flow 的口径" in prompt
    assert "【我】\n问0" not in prompt and "【我】\n问3" in prompt and "【你】\n答4" in prompt
    with factory() as s:
        chat = s.get(ChatSession, sid)
        assert chat.history_summary == "讨论过 Free Cash Flow 的口径" and chat.history_summary_upto
        usage = s.query(LLMUsageRow).filter_by(task_type="summarize_chat_history").one()
        assert usage.ticker == "MSFT"

    # 下一轮：摘要之后只有 4 + 2 条 < 8，不再调用摘要
    client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "再问"})
    assert len(fake.calls) == 1
    assert "讨论过 Free Cash Flow 的口径" in provider.requests[-1].messages[0].content


def test_summary_failure_falls_back_to_verbatim(api, monkeypatch):
    client, provider, factory = api
    from app.llm import service
    from app.llm.base import LLMError

    class Boom:
        def complete_json(self, *a, **k):
            raise LLMError("超时")

    monkeypatch.setattr(service, "get_provider", lambda name: Boom())
    monkeypatch.setattr(chat_service, "history_settings", lambda: (4, 4))
    sid = client.post("/api/chat/sessions", json={"ticker": "MSFT"}).json()["id"]
    _seed_turns(factory, sid, 5)
    evs = _events(client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "新问题"}))
    assert evs[-1]["type"] == "done"
    prompt = provider.requests[-1].messages[0].content
    assert "【我】\n问0" in prompt and "更早对话的摘要" not in prompt
