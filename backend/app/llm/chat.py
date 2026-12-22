"""AI 对话（SPEC 6.4，用户 2026-12-04 简化为：划词“解释 / 引用” → 聊天 → 保存历史）。

- 不自动注入页面上下文：只带我划词引用的文字（附公司、模块）和对话历史。
- 系统提示词 = 学习笔记整理的框架（knowledge/chat_framework.md）+ 本 App 的指标口径（metrics.yaml）+ 当前公司名。
- 本地库是历史的唯一来源，每轮把历史拼进 prompt。
- 省 token（用户 2026-12-08）：只原样带最近几轮；更早的内容压成一段滚动摘要（存 chat_sessions.history_summary）。
  原样部分超过 recent_messages + summarize_batch 条时，才把最近窗口之外的部分并入摘要（一次小模型调用），
  所以不是每轮都摘要。摘要失败（限流、出错）时退回原样发送，不影响回答。参数在 config/llm_routing.yaml 的 chat 段。
- 每次调用写一行 llm_usage（task = chat），右上角圆环据此更新。
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.metrics import load_metric_defs
from app.config import load_yaml_config
from app.llm.base import ChatControl, ChatDone, ChatMessage, LLMError, LLMRateLimited, LLMRequest
from app.llm.access import LLMNotReady, route_for_call
from app.llm.router import get_provider, resolve_route
from app.llm.service import inflight_path, pause_state
from app.models import ChatMessageRow, ChatSession, Company, LLMUsageRow

TASK = "chat"
FRAMEWORK_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "chat_framework.md"
SUMMARY_TASK = "summarize_chat_history"
SUMMARY_PROMPT_VERSION = "1"
SUMMARY_MAX_CHARS = 600
SUMMARY_SYSTEM = "你负责压缩一段对话的早期内容，供后续对话参考。只整理对话里实际出现的内容，不补充、不推断。"
SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["summary"],
    "properties": {"summary": {"type": "string", "description": f"不超过 {SUMMARY_MAX_CHARS} 字"}},
}
TITLE_LEN = 40

_active: dict[int, ChatControl] = {}
_active_lock = threading.Lock()


@lru_cache
def framework_text(language: str = "en") -> str:
    instruction = {
        "en": "Answer in English, including all financial terms and statement labels.",
        "zh": "用简体中文回答，财务指标和报表科目用中文名，保留股票代码和原文引用。",
        "mix": "中文回答，财务指标和报表科目用英文名（Revenue、Gross Margin、ROE、Free Cash Flow……）。",
    }[language]
    framework = FRAMEWORK_PATH.read_text(encoding="utf-8").strip().replace("{{response_language}}", instruction)
    lines = [framework, "", "## 本 App 的指标口径（界面上的数字按这些公式计算）", ""]
    for d in load_metric_defs().values():
        note = f"；{d['note']}" if d.get("note") else ""
        lines.append(f"- {d['name_en']}：{d['formula']}{note}")
    return "\n".join(lines)


def system_prompt(company: Company | None) -> str:
    if company is None:
        return "这是一个不绑定公司的通用对话。"
    return f"这个对话属于公司 {company.name}（{company.ticker}，SIC {company.sic or '未知'} {company.sic_description or ''}）。"


def render_user(content: str, quotes: list[dict[str, Any]] | None) -> str:
    parts = []
    for q in quotes or []:
        where = " · ".join(x for x in (q.get("ticker"), q.get("module")) if x)
        body = "\n".join(f"> {line}" for line in str(q.get("text", "")).splitlines())
        parts.append(f"引用{f'（{where}）' if where else ''}：\n{body}")
    if content.strip():
        parts.append(content.strip())
    return "\n\n".join(parts)


def usable(history: list[ChatMessageRow]) -> list[ChatMessageRow]:
    """发给 LLM 的消息：user 全部保留；assistant 去掉空的和出错的。"""
    return [m for m in history if m.role == "user" or (m.content and m.status != "error")]


def _transcript_lines(msgs: list[ChatMessageRow]) -> list[str]:
    lines: list[str] = []
    for m in msgs:
        who = "我" if m.role == "user" else "你"
        text = render_user(m.content, m.quotes) if m.role == "user" else m.content
        if m.role == "assistant" and m.status == "stopped":
            text += "\n（这条回答被我中途停止）"
        lines += [f"【{who}】", text, ""]
    return lines


def build_prompt(history: list[ChatMessageRow], summary: str | None = None) -> str:
    """history 以本轮 user 消息结尾（只含摘要之后的消息）。summary = 更早内容的摘要。"""
    msgs = usable(history)
    last = msgs[-1]
    current = render_user(last.content, last.quotes)
    if len(msgs) == 1 and not summary:
        return current
    lines: list[str] = []
    if summary:
        lines += ["更早对话的摘要（由程序压缩，细节以你当时的回答为准）：", summary.strip(), ""]
    if len(msgs) > 1:
        lines += ["以下是我们最近的对话记录：", "", *_transcript_lines(msgs[:-1])]
    lines += ["现在请回答我的新消息：", "", current]
    return "\n".join(lines)


def history_settings() -> tuple[int, int]:
    cfg = load_yaml_config("llm_routing").get("chat") or {}
    return int(cfg.get("recent_messages", 8)), int(cfg.get("summarize_batch", 8))


def compact_history(session: Session, chat: ChatSession, history: list[ChatMessageRow], company: Company | None,
                    provider_override: Any = None) -> tuple[list[ChatMessageRow], str | None]:
    """返回（原样发送的消息，摘要）。history 以本轮 user 消息结尾。
    摘要之后的消息（不含本轮）达到 recent + batch 条时，把最近 recent 条之外的部分并入摘要。"""
    from app.llm.service import TaskContext, run_json_task

    recent, batch = history_settings()
    upto = chat.history_summary_upto or 0
    pending = [m for m in usable(history) if m.id is None or m.id > upto]
    older, current = pending[:-1], pending[-1:]
    if len(older) < recent + batch:
        return pending, chat.history_summary
    fold, keep = older[:len(older) - recent], older[len(older) - recent:]
    where = f"{company.name}（{company.ticker}）" if company else "通用（不绑定公司）"
    prev = f"已有摘要：\n{chat.history_summary.strip()}\n\n" if chat.history_summary else ""
    prompt = (f"把下面这段对话（{where}）压缩成一段摘要，供后续对话当背景，不超过 {SUMMARY_MAX_CHARS} 字。\n"
              "保留：我问过的问题和关心点、你给出的结论和判断、提到的指标名和数字（原样保留，注明是对话中给出的）、"
              "我表达的偏好和已经说清楚的前提。省略寒暄、重复解释和推导过程。中文；财务指标和科目用英文名。\n"
              + ("把已有摘要和新内容合并成一段新的摘要。\n" if prev else "")
              + f"\n{prev}新内容：\n\n" + "\n".join(_transcript_lines(fold)).strip())
    try:
        result = run_json_task(session, task=SUMMARY_TASK, prompt_version=SUMMARY_PROMPT_VERSION,
                               system=SUMMARY_SYSTEM, prompt=prompt, schema=SUMMARY_SCHEMA,
                               ctx=TaskContext(company.id if company else None, company.ticker if company else None),
                               provider_override=provider_override)
    except LLMError:
        return pending, chat.history_summary          # 摘要失败：这一轮原样发送，下轮再试
    text = str(result.data.get("summary", "")).strip()
    if not text:
        return pending, chat.history_summary
    chat.history_summary, chat.history_summary_upto = text, fold[-1].id
    session.commit()
    return keep + current, text


def session_dict(s: ChatSession, company: Company | None, count: int | None = None,
                 preview: str | None = None) -> dict[str, Any]:
    return {"id": s.id, "title": s.title, "ticker": company.ticker if company else None,
            "company_name": company.name if company else None,
            "created_at": _iso(s.created_at), "updated_at": _iso(s.updated_at),
            "message_count": count, "preview": preview}


def message_dict(m: ChatMessageRow) -> dict[str, Any]:
    return {"id": m.id, "role": m.role, "content": m.content, "quotes": m.quotes or [], "status": m.status,
            "error": m.error, "model": m.model, "created_at": _iso(m.created_at)}


def _iso(dt: datetime) -> str:
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def soft_limit_exceeded(session: Session, now: datetime | None = None) -> dict[str, Any] | None:
    """最近 5 小时本 App 用量超过软上限时返回 {used, limit}（SPEC 6.5：新聊天请求先确认）。未设上限 → None。"""
    limit = (load_yaml_config("llm_routing").get("usage") or {}).get("soft_limit_tokens_5h")
    if not limit:
        return None
    now = now or datetime.now(UTC)
    used = session.execute(select(func.coalesce(func.sum(
        LLMUsageRow.input_tokens + LLMUsageRow.output_tokens + LLMUsageRow.cache_read_tokens
        + LLMUsageRow.cache_creation_tokens), 0)).where(
        LLMUsageRow.created_at >= now - timedelta(hours=5), LLMUsageRow.cache_hit.is_(False))).scalar_one()
    return {"used": int(used), "limit": int(limit)} if used >= limit else None


def stop(session_id: int) -> bool:
    with _active_lock:
        control = _active.get(session_id)
    if control is None:
        return False
    control.cancel()
    return True


def is_streaming(session_id: int) -> bool:
    with _active_lock:
        return session_id in _active


def _event(kind: str, **data: Any) -> dict[str, Any]:
    return {"type": kind, **data}


def stream_reply(session: Session, chat: ChatSession, content: str, quotes: list[dict[str, Any]] | None,
                 provider_override: Any = None, summary_provider: Any = None, *, language: str = "en") -> Iterator[dict[str, Any]]:
    """保存 user 消息 → 流式调用 → 保存 assistant 消息和用量。产出事件：user / delta / done / error。"""
    company = session.get(Company, chat.company_id) if chat.company_id else None
    now = datetime.now(UTC)
    user = ChatMessageRow(session_id=chat.id, role="user", content=content, quotes=quotes or None, created_at=now)
    session.add(user)
    if chat.title == "新对话":
        first = (content.strip() or " ".join(str(q.get("text", "")) for q in quotes or [])).replace("\n", " ")
        chat.title = first[:TITLE_LEN] + ("…" if len(first) > TITLE_LEN else "") or "新对话"
    chat.updated_at = now
    session.commit()
    yield _event("user", message=message_dict(user), session=session_dict(chat, company))

    route = resolve_route(TASK, session=session)
    # 先按“中断”初始化：发生意外异常时 finally 里保存的就是这个状态
    assistant = ChatMessageRow(session_id=chat.id, role="assistant", content="", model=route.model,
                               status="error", error="生成意外中断")
    paused = pause_state(session)
    if paused:
        assistant.status, assistant.error = "error", f"Claude 订阅额度用尽或被限流，预计 {paused['paused_until']} 后恢复"
        session.add(assistant)
        session.commit()
        yield _event("error", message=message_dict(assistant))
        return
    if provider_override is None:
        try:
            route = route_for_call(route)   # 未登录 Claude 且没有 API key → 不调用；只有 API key → 走 claude_api
        except LLMNotReady as e:
            assistant.error = str(e)[:1000]
            session.add(assistant)
            session.commit()
            yield _event("error", message=message_dict(assistant))
            return

    history = list(session.execute(select(ChatMessageRow).where(ChatMessageRow.session_id == chat.id)
                                   .order_by(ChatMessageRow.id)).scalars())
    send, summary = compact_history(session, chat, history, company, provider_override=summary_provider)
    request = LLMRequest(task=TASK, messages=[ChatMessage("user", build_prompt(send, summary))],
                         stable_system=framework_text(language), system=system_prompt(company))
    control = ChatControl()
    marker = inflight_path()
    t0 = time.monotonic()
    chunks: list[str] = []
    done: ChatDone | None = None
    usage_kw: dict[str, Any] = {}
    with _active_lock:
        _active[chat.id] = control
    try:
        try:
            marker.write_text(json.dumps({"task": TASK, "ticker": company.ticker if company else None,
                                          "model": route.model, "pid": os.getpid(), "started_at": now.isoformat()}),
                              encoding="utf-8")
        except OSError:
            pass
        provider = provider_override or get_provider(route.provider)
        for part in provider.stream_chat(request, model=route.model, effort=route.effort,
                                         max_tokens=route.max_tokens, control=control):
            if isinstance(part, ChatDone):
                done = part
                break
            chunks.append(part)
            yield _event("delta", text=part)
        assistant.content, assistant.error = "".join(chunks), None
        assistant.status = "stopped" if (done is None or done.stopped) else "done"
        if done is not None:
            assistant.model = done.model
            usage_kw = {"input_tokens": done.usage.input_tokens, "output_tokens": done.usage.output_tokens,
                        "cache_read_tokens": done.usage.cache_read_input_tokens,
                        "cache_creation_tokens": done.usage.cache_creation_input_tokens,
                        "cost_usd": done.cost_usd, "session_id": done.session_id, "rate_limit_info": done.rate_limit}
    except LLMRateLimited as e:
        assistant.content, assistant.status, assistant.error = "".join(chunks), "error", str(e)[:1000]
        usage_kw = {"rate_limited": True, "resets_at": e.resets_at if isinstance(e.resets_at, datetime) else None,
                    "resets_at_text": e.resets_at_text, "error": str(e)[:1000]}
    except LLMError as e:
        assistant.content, assistant.status, assistant.error = "".join(chunks), "error", str(e)[:1000]
        usage_kw = {"error": str(e)[:1000]}
    except GeneratorExit:
        # 浏览器断开（关闭页面等）：停止子进程，保存已收到的部分
        control.cancel()
        assistant.content, assistant.status = "".join(chunks), "stopped"
        raise
    finally:
        with _active_lock:
            _active.pop(chat.id, None)
        marker.unlink(missing_ok=True)
        if assistant.id is None:
            session.add(assistant)
            session.add(LLMUsageRow(task_type=TASK, company_id=company.id if company else None,
                                    ticker=company.ticker if company else None, provider=route.provider,
                                    model=assistant.model or route.model,
                                    duration_ms=int((time.monotonic() - t0) * 1000), **usage_kw))
            chat.updated_at = datetime.now(UTC)
            session.commit()
    yield _event("error" if assistant.status == "error" else "done", message=message_dict(assistant))
