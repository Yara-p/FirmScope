"""我的笔记 API（用户 2026-12-04）：从 AI 对话整理笔记；按公司列出、改名、删除。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.llm.access import LLMNotReady
from app.db import get_session
from app.llm.base import LLMError, LLMRateLimited
from app.llm.notes import NothingToSummarize, note_dict, summarize_session
from app.models import ChatNote, ChatSession, Company

router = APIRouter(prefix="/notes", tags=["notes"])


class NotePatch(BaseModel):
    title: str = Field(min_length=1, max_length=200)


def _note(session: Session, note_id: int) -> ChatNote:
    n = session.get(ChatNote, note_id)
    if n is None:
        raise HTTPException(status_code=404, detail="笔记不存在")
    return n


def _company_of(session: Session, n: ChatNote) -> Company | None:
    return session.get(Company, n.company_id) if n.company_id else None


@router.get("")
def list_notes(ticker: str | None = None, scope: str = Query("company", pattern="^(company|general|all)$"),
               session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    q = select(ChatNote).order_by(ChatNote.updated_at.desc(), ChatNote.id.desc())
    if scope == "company":
        if not ticker:
            raise HTTPException(status_code=422, detail="scope=company 需要 ticker")
        c = session.scalars(select(Company).where(func.upper(Company.ticker) == ticker.upper())).first()
        if c is None:
            raise HTTPException(status_code=404, detail=f"{ticker.upper()} 尚未入库")
        q = q.where(ChatNote.company_id == c.id)
    elif scope == "general":
        q = q.where(ChatNote.company_id.is_(None))
    return [note_dict(n, _company_of(session, n)) for n in session.execute(q).scalars()]


@router.get("/by-session/{chat_id}")
def note_for_session(chat_id: int, session: Session = Depends(get_session)) -> dict[str, Any] | None:
    n = session.execute(select(ChatNote).where(ChatNote.session_id == chat_id)).scalar_one_or_none()
    return note_dict(n, _company_of(session, n)) if n else None


@router.post("/from-session/{chat_id}")
def summarize(chat_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    """把对话整理成笔记（调用 LLM，约十几秒）；这段对话已有笔记时覆盖。"""
    chat = session.get(ChatSession, chat_id)
    if chat is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    try:
        note = summarize_session(session, chat)
    except NothingToSummarize as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except LLMNotReady:
        raise                   # main.py 统一返回 503 + code=ai_not_ready，前端弹登录引导
    except LLMRateLimited as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except LLMError as e:
        raise HTTPException(status_code=503, detail=f"整理失败：{e}") from e
    return note_dict(note, _company_of(session, note))


@router.patch("/{note_id}")
def rename(note_id: int, body: NotePatch, session: Session = Depends(get_session)) -> dict[str, Any]:
    n = _note(session, note_id)
    n.title = body.title.strip()
    session.commit()
    return note_dict(n, _company_of(session, n))


@router.delete("/{note_id}")
def delete(note_id: int, session: Session = Depends(get_session)) -> dict[str, Any]:
    session.delete(_note(session, note_id))
    session.commit()
    return {"deleted": note_id}
