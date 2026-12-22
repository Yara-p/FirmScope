from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    cik: Mapped[str] = mapped_column(String(10), unique=True, comment="10 位补零 CIK")
    ticker: Mapped[str | None] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(255))
    sic: Mapped[str | None] = mapped_column(String(4), index=True)
    sic_description: Mapped[str | None] = mapped_column(String(255))
    fiscal_year_end: Mapped[str | None] = mapped_column(String(4), comment="MMDD，来自 SEC submissions")
    exchange: Mapped[str | None] = mapped_column(String(32))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    filings: Mapped[list[Filing]] = relationship(back_populates="company")


class Filing(Base):
    __tablename__ = "filings"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    accession_number: Mapped[str] = mapped_column(String(20), unique=True)
    form: Mapped[str] = mapped_column(String(16), index=True)
    filing_date: Mapped[date] = mapped_column(Date)
    report_date: Mapped[date | None] = mapped_column(Date, comment="报告期末")
    fiscal_year: Mapped[int | None]
    fiscal_period: Mapped[str | None] = mapped_column(String(4), comment="FY / Q1 / Q2 / Q3")
    primary_document: Mapped[str | None] = mapped_column(String(255))
    url: Mapped[str | None] = mapped_column(Text, comment="SEC 原始申报链接")
    is_xbrl: Mapped[bool] = mapped_column(default=False, server_default="0")
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="管道处理完成时间；非空表示不再重复处理"
    )

    company: Mapped[Company] = relationship(back_populates="filings")


class XbrlFact(Base):
    """SEC companyfacts 的原始事实，一行一个（标签、单位、期间、申报）。重述时保留所有版本。"""

    __tablename__ = "xbrl_facts"
    __table_args__ = (
        UniqueConstraint("company_id", "taxonomy", "tag", "unit", "period_start", "period_end", "accession_number"),
        Index("ix_xbrl_facts_lookup", "company_id", "tag", "period_end"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    taxonomy: Mapped[str] = mapped_column(String(32), comment="us-gaap / dei / ifrs-full ...")
    tag: Mapped[str] = mapped_column(String(255))
    unit: Mapped[str] = mapped_column(String(32))
    value: Mapped[float] = mapped_column(Float)
    period_start: Mapped[date | None] = mapped_column(Date, comment="时点值（资产负债表）为空")
    period_end: Mapped[date] = mapped_column(Date)
    fiscal_year: Mapped[int | None]
    fiscal_period: Mapped[str | None] = mapped_column(String(4))
    form: Mapped[str | None] = mapped_column(String(16))
    accession_number: Mapped[str] = mapped_column(String(20))
    filed: Mapped[date | None] = mapped_column(Date)
    frame: Mapped[str | None] = mapped_column(String(16), comment="SEC frame，如 CY2023Q4I")


class MetricValue(Base):
    """计算后的指标值，口径和来源显式保存（SPEC 原则 6）。"""

    __tablename__ = "metric_values"
    __table_args__ = (
        UniqueConstraint("company_id", "metric_id", "period_type", "period_end", "basis"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    metric_id: Mapped[str] = mapped_column(String(64), index=True)
    period_type: Mapped[str] = mapped_column(String(8), comment="FY / Q / TTM")
    fiscal_year: Mapped[int | None]
    fiscal_period: Mapped[str | None] = mapped_column(String(4))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    calendar_period: Mapped[str | None] = mapped_column(String(8), comment="日历季度，如 CY2024Q2，用于同行对齐")
    value: Mapped[float | None] = mapped_column(Float, comment="为空时 unavailable_reason 必填")
    unit: Mapped[str | None] = mapped_column(String(32))
    basis: Mapped[str] = mapped_column(String(16), default="GAAP", comment="GAAP / adjusted")
    share_basis: Mapped[str | None] = mapped_column(String(16), comment="diluted / basic")
    unavailable_reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(32), comment="sec_xbrl / fmp / ...")
    inputs: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, comment="使用的 XBRL 标签、accession number、中间值，便于追溯"
    )
    formula_version: Mapped[str] = mapped_column(String(16))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LLMCache(Base):
    """LLM 结果缓存，按（任务、输入哈希、模型、prompt 版本）去重（SPEC 6.2）。"""

    __tablename__ = "llm_cache"
    __table_args__ = (UniqueConstraint("task_type", "input_hash", "model", "prompt_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    task_type: Mapped[str] = mapped_column(String(64))
    input_hash: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(32))
    output: Mapped[dict[str, Any]] = mapped_column(JSON)
    citations: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON, comment="accession number、Item、段落位置、原文片段"
    )
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
