"""AI 对话（SPEC 6.4，阶段 4 按用户 2026-12-04 简化）：对话按公司保存，company_id 为空 = 通用对话。

本地库是对话历史的唯一来源：每轮把历史拼进 prompt 发给 Claude，不依赖 Claude Code 自己的会话文件。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"), index=True, comment="空 = 通用对话")
    title: Mapped[str] = mapped_column(String(200), default="新对话")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    history_summary: Mapped[str | None] = mapped_column(
        Text, comment="较早轮次的滚动摘要（发给 LLM 的上下文，不显示；用户 2026-12-08）")
    history_summary_upto: Mapped[int | None] = mapped_column(
        Integer, comment="摘要覆盖到的最后一条 chat_messages.id（含）")


class ChatMessageRow(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), comment="user / assistant")
    content: Mapped[str] = mapped_column(Text)
    quotes: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, comment="引用块 [{text, module, ticker, path}]（划词带入，只在 user 消息上）")
    status: Mapped[str] = mapped_column(String(16), default="done", comment="done / stopped / error")
    error: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChatNote(Base):
    """我的笔记：从一段 AI 对话整理出来（用户 2026-12-04）。一段对话对应一份笔记，再次整理时覆盖。

    公司、时间来自对话记录本身；标题、知识点、讨论要点、结论由 LLM 整理（task = summarize_chat_note）。
    """

    __tablename__ = "chat_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="SET NULL"), unique=True, comment="来源对话；对话删除后笔记保留")
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"), index=True, comment="空 = 通用")
    title: Mapped[str] = mapped_column(String(200))
    key_points: Mapped[list[dict[str, Any]]] = mapped_column(JSON, comment="[{term, explanation}]")
    discussion: Mapped[list[str]] = mapped_column(JSON, comment="讨论要点 bullets")
    conclusion: Mapped[str] = mapped_column(Text)
    conversation_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    conversation_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message_count: Mapped[int] = mapped_column(default=0)
    llm_cache_id: Mapped[int | None] = mapped_column(ForeignKey("llm_cache.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
