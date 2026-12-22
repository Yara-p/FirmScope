"""把一段 AI 对话整理成笔记（用户 2026-12-04）。

- 公司、时间、消息条数来自对话记录（确定性）；标题、关键知识点及解释、讨论要点、最终结论由 LLM 整理。
- 走 run_json_task：JSON schema 结构化输出、llm_cache 去重（同一段对话内容不重复调用）、记 llm_usage。
- 一段对话对应一份笔记，再次整理时覆盖原笔记（对话有新内容才会真正调用 LLM）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm.chat import framework_text, render_user
from app.llm.service import TaskContext, run_json_task
from app.models import ChatMessageRow, ChatNote, ChatSession, Company

TASK = "summarize_chat_note"
PROMPT_VERSION = "2"  # 2026-12-06 用户要求笔记内容精简
TITLE_MAX = 30

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "key_points", "discussion", "conclusion"],
    "properties": {
        "title": {"type": "string", "description": f"简略的笔记名，不超过 {TITLE_MAX} 字"},
        "key_points": {
            "type": "array",
            "description": "对话中最重要的知识点（术语、指标、概念），最多 5 条；没有就给空数组",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["term", "explanation"],
                "properties": {
                    "term": {"type": "string", "description": "知识点名称；财务指标和科目用英文名"},
                    "explanation": {"type": "string", "description": "一句话解释，不超过 40 字；对话里没有解释就给空字符串"},
                },
            },
        },
        "discussion": {"type": "array", "items": {"type": "string"}, "description": "讨论要点，最多 5 条，每条一句话、不超过 40 字"},
        "conclusion": {"type": "string", "description": "最终结论，一句话、不超过 60 字；对话没有形成结论就给空字符串"},
    },
}

INSTRUCTIONS = """把下面这段我和你的对话整理成一份学习笔记，用 JSON 返回：
- title：简略的笔记名（不超过 30 字），点出讨论的主题。
- key_points：最重要的知识点（术语、指标、概念），最多 5 条；每条一句话解释，不超过 40 字；对话里没有解释的，explanation 给空字符串。
- discussion：讨论要点，最多 5 条，每条一句话、不超过 40 字，按讨论顺序；合并重复内容，省略寒暄和过程性问答。
- conclusion：最终结论，一句话、不超过 60 字；对话没有形成结论就给空字符串。

要求：
- 只整理对话里实际出现的内容，不补充对话以外的知识，不编造数字；对话里的数字原样保留并说明出处是对话。
- 精简（用户 2026-12-06）：只留以后复习用得上的要点，宁少勿多。
- 中文，财务指标和报表科目用英文名；短句，不写客套话，不写“用户问 / 助手答”这类表述。
- 被中途停止或出错的回答只取已有的部分。"""


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def transcript(messages: list[ChatMessageRow]) -> str:
    lines = []
    for m in messages:
        if m.role == "user":
            lines += ["【我】", render_user(m.content, m.quotes), ""]
        elif m.content:
            note = "（回答被中途停止）" if m.status == "stopped" else ""
            lines += [f"【你】{note}", m.content, ""]
    return "\n".join(lines).strip()


def note_dict(n: ChatNote, company: Company | None) -> dict[str, Any]:
    iso = lambda d: _aware(d).isoformat() if d else None  # noqa: E731
    return {"id": n.id, "session_id": n.session_id, "ticker": company.ticker if company else None,
            "company_name": company.name if company else None, "title": n.title,
            "key_points": n.key_points, "discussion": n.discussion, "conclusion": n.conclusion,
            "conversation_start": iso(n.conversation_start), "conversation_end": iso(n.conversation_end),
            "message_count": n.message_count, "created_at": iso(n.created_at), "updated_at": iso(n.updated_at)}


class NothingToSummarize(ValueError):
    pass


def summarize_session(session: Session, chat: ChatSession, provider_override: Any = None) -> ChatNote:
    company = session.get(Company, chat.company_id) if chat.company_id else None
    messages = list(session.execute(select(ChatMessageRow).where(ChatMessageRow.session_id == chat.id)
                                    .order_by(ChatMessageRow.id)).scalars())
    if not any(m.role == "assistant" and m.content for m in messages):
        raise NothingToSummarize("对话里还没有回答，无法整理")
    where = f"{company.name}（{company.ticker}）" if company else "通用（不绑定公司）"
    prompt = f"{INSTRUCTIONS}\n\n对话归属：{where}\n\n对话记录：\n\n{transcript(messages)}"
    result = run_json_task(session, task=TASK, prompt_version=PROMPT_VERSION, system=framework_text(), prompt=prompt,
                           schema=SCHEMA, ctx=TaskContext(company.id if company else None,
                                                          company.ticker if company else None),
                           provider_override=provider_override)
    d = result.data
    title = (d["title"].strip() or chat.title)[:TITLE_MAX * 2]
    points = [{"term": p["term"].strip(), "explanation": p["explanation"].strip()}
              for p in d["key_points"] if p["term"].strip()]
    discussion = [x.strip() for x in d["discussion"] if x.strip()]
    note = session.execute(select(ChatNote).where(ChatNote.session_id == chat.id)).scalar_one_or_none()
    now = datetime.now(UTC)
    if note is None:
        note = ChatNote(session_id=chat.id, company_id=chat.company_id, created_at=now)
        session.add(note)
    note.title, note.key_points, note.discussion, note.conclusion = title, points, discussion, d["conclusion"].strip()
    note.conversation_start, note.conversation_end = messages[0].created_at, messages[-1].created_at
    note.message_count, note.llm_cache_id, note.updated_at = len(messages), result.cache.id, now
    session.commit()
    return note
