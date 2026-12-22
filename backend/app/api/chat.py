"""AI 对话 API（SPEC 6.4 简化版）：对话按公司保存（ticker 为空 = 通用），流式回答用 SSE。"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db import get_session, get_session_factory
from app.llm import chat as chat_service
from app.models import ChatMessageRow, ChatNote, ChatSession, Company

router = APIRouter(prefix="/chat", tags=["chat"])


class Quote(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    module: str | None = Field(default=None, max_length=200)
    ticker: str | None = Field(default=None, max_length=16)
    path: str | None = Field(default=None, max_length=500, description="划词所在页面路径，点击引用跳回")


class NewSession(BaseModel):
    ticker: str | None = None


class SessionPatch(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class NewMessage(BaseModel):
    language: Literal["en", "zh", "mix"] = "en"
    content: str = Field(default="", max_length=50000)
    quotes: list[Quote] = Field(default_factory=list, max_length=20)
    confirm_over_limit: bool = False


def _plain(md: str) -> str:
    """列表预览用：去掉 Markdown 符号、合并空白。"""
    text = re.sub(r"[*_`#>|]+", "", md)
    text = re.sub(r"^\s*[-+]\s+", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text).strip()


def _company(session: Session, ticker: str) -> Company:
    c = session.scalars(select(Company).where(func.upper(Company.ticker) == ticker.upper())).first()
    if c is None:
        raise HTTPException(status_code=404, detail=f"{ticker.upper()} 尚未入库")
    return c


def _chat(session: Session, chat_id: int) -> ChatSession:
    chat = session.get(ChatSession, chat_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    return chat


@router.get("/sessions")
def list_sessions(ticker: str | None = None, scope: str = Query("company", pattern="^(company|general|all)$"),
                  session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    """scope：company = 该公司的对话（需要 ticker）；general = 通用对话；all = 全部。按最近更新排序。"""
    q = select(ChatSession).order_by(ChatSession.updated_at.desc(), ChatSession.id.desc())
    if scope == "company":
        if not ticker:
            raise HTTPException(status_code=422, detail="scope=company 需要 ticker")
        q = q.where(ChatSession.company_id == _company(session, ticker).id)
    elif scope == "general":
        q = q.where(ChatSession.company_id.is_(None))
    chats = list(session.execute(q).scalars())
    companies = {c.id: c for c in session.execute(select(Company)).scalars()}
    counts = dict(session.execute(select(ChatMessageRow.session_id, func.count()).group_by(ChatMessageRow.session_id)).all())
    out = []
    for s in chats:
        last = session.execute(select(ChatMessageRow.content).where(
            ChatMessageRow.session_id == s.id, ChatMessageRow.role == "assistant", ChatMessageRow.content != "")
            .order_by(ChatMessageRow.id.desc()).limit(1)).scalar_one_or_none()
        preview = _plain(last or "")[:120] or None
        out.append(chat_service.session_dict(s, companies.get(s.company_id), counts.get(s.id, 0), preview))
    return out


@router.post("/sessions")
def create_session(body: NewSession, session: Session = Depends(get_session)) -> dict[str, Any]:
    company = _company(session, body.ticker) if body.ticker else None
    chat = ChatSession(company_id=company.id if company else None)
    session.add(chat)
    session.commit()
    return chat_service.session_dict(chat, company, 0)


@router.get("/sessions/{chat_id}")
def get_session_detail(chat_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    chat = _chat(session, chat_id)
    company = session.get(Company, chat.company_id) if chat.company_id else None
    msgs = list(session.execute(select(ChatMessageRow).where(ChatMessageRow.session_id == chat.id)
                                .order_by(ChatMessageRow.id)).scalars())
    return {"session": chat_service.session_dict(chat, company, len(msgs)),
            "messages": [chat_service.message_dict(m) for m in msgs],
            "streaming": chat_service.is_streaming(chat.id)}


@router.patch("/sessions/{chat_id}")
def rename_session(chat_id: int, body: SessionPatch, session: Session = Depends(get_session)) -> dict[str, Any]:
    chat = _chat(session, chat_id)
    chat.title = body.title.strip()
    session.commit()
    company = session.get(Company, chat.company_id) if chat.company_id else None
    return chat_service.session_dict(chat, company)


@router.delete("/sessions/{chat_id}")
def delete_session(chat_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    chat = _chat(session, chat_id)
    chat_service.stop(chat.id)
    for m in session.execute(select(ChatMessageRow).where(ChatMessageRow.session_id == chat.id)).scalars():
        session.delete(m)
    # 由这段对话整理出的笔记保留，只断开关联
    for n in session.execute(select(ChatNote).where(ChatNote.session_id == chat.id)).scalars():
        n.session_id = None
    session.delete(chat)
    session.commit()
    return {"deleted": chat_id}


@router.post("/sessions/{chat_id}/stop")
def stop_generation(chat_id: int) -> dict[str, Any]:
    return {"stopped": chat_service.stop(chat_id)}


@router.post("/sessions/{chat_id}/messages")
def send_message(chat_id: int, body: NewMessage, session: Session = Depends(get_session),
                 factory: sessionmaker[Session] = Depends(get_session_factory)) -> StreamingResponse:
    """发送一条消息，以 SSE 流式返回：user（已保存的消息）→ delta × N → done / error。"""
    _chat(session, chat_id)
    if not body.content.strip() and not body.quotes:
        raise HTTPException(status_code=422, detail="消息为空")
    if chat_service.is_streaming(chat_id):
        raise HTTPException(status_code=409, detail={"code": "busy", "message": "这个对话正在生成回答"})
    if not body.confirm_over_limit:
        over = chat_service.soft_limit_exceeded(session)
        if over:
            raise HTTPException(status_code=409, detail={
                "code": "over_soft_limit", **over,
                "message": "最近 5 小时用量已超过设定上限，继续？"})
    quotes = [q.model_dump(exclude_none=True) for q in body.quotes]

    def events() -> Iterator[str]:
        with factory() as s:
            chat = s.get(ChatSession, chat_id)
            assert chat is not None
            for ev in chat_service.stream_reply(s, chat, body.content, quotes, language=body.language):
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
