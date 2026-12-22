"""阶段 6：策略配置、DCF 情景参数、投资逻辑及其检验历史（SPEC 第 11 节 strategies / dcf_scenarios / theses）。

这里只存用户的设置和规则检验结果；不存任何从文本里读出的数字。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Strategy(Base):
    """用户改过的内置策略（key 与 config/strategies.yaml 相同）或新增的策略。全局生效，不分公司。"""

    __tablename__ = "strategies"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    question: Mapped[str] = mapped_column(Text, default="")
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, comment="[{metric, op, compare, threshold, note}]")
    builtin: Mapped[bool] = mapped_column(default=False, comment="true = 覆盖内置策略")
    position: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DcfScenario(Base):
    """某公司 DCF 情景里用户改过的参数（只存覆盖项）；scenario = bear / base / bull / settings。"""

    __tablename__ = "dcf_scenarios"
    __table_args__ = (UniqueConstraint("company_id", "scenario"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    scenario: Mapped[str] = mapped_column(String(16))
    params: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Thesis(Base):
    """投资逻辑：一条可检验的条件（指标 + 运算符 + 阈值）。"""

    __tablename__ = "theses"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text, comment="用户写的逻辑描述")
    metric_id: Mapped[str] = mapped_column(String(64))
    op: Mapped[str] = mapped_column(String(4), comment=">= / <= / > / <")
    threshold: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ThesisCheck(Base):
    """每个财报期间的检验结果（新 10-Q / 10-K 入库后自动追加）。"""

    __tablename__ = "thesis_checks"
    __table_args__ = (UniqueConstraint("thesis_id", "period_end"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    thesis_id: Mapped[int] = mapped_column(ForeignKey("theses.id", ondelete="CASCADE"), index=True)
    period_end: Mapped[date] = mapped_column(Date)
    period_label: Mapped[str] = mapped_column(String(64))
    value: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), comment="pass / fail / watch / na")
    reason: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
