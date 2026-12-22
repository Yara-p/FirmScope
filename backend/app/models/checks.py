"""阶段 8：数据复核结果（SPEC 5.4、第 11 节 source_checks）。

全部由规则得出（原则 1：LLM 不判断数字对错）。每次复核整体替换该公司的旧结果。
check_type：
- cross_source = XBRL 与 FMP 同一科目同一期间比较
- price        = Alpha Vantage 与 FMP 同一交易日收盘价比较
- internal     = 内部勾稽（资产负债表恒等式、季度合计、毛利、EPS、分部、债务）
status：ok 一致 / basis 口径不同（换一种口径能对上）/ mismatch 需要核对 / not_covered 来源不覆盖 / unavailable 暂无
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class SourceCheck(Base):
    __tablename__ = "source_checks"
    __table_args__ = (Index("ix_source_checks_lookup", "company_id", "check_type", "check_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    check_type: Mapped[str] = mapped_column(String(16), comment="cross_source / price / internal")
    check_id: Mapped[str] = mapped_column(String(64), comment="metric_id 或勾稽规则 id")
    period_type: Mapped[str | None] = mapped_column(String(8), comment="FY / Q / D（交易日）")
    fiscal_year: Mapped[int | None]
    fiscal_period: Mapped[str | None] = mapped_column(String(4))
    period_end: Mapped[date | None] = mapped_column(Date)
    unit: Mapped[str | None] = mapped_column(String(16))
    primary_source: Mapped[str] = mapped_column(String(32))
    primary_value: Mapped[float | None] = mapped_column(Float)
    compare_source: Mapped[str | None] = mapped_column(String(32))
    compare_value: Mapped[float | None] = mapped_column(Float)
    diff: Mapped[float | None] = mapped_column(Float, comment="相对差（比较值 / 主值 − 1）或绝对差（EPS）")
    diff_kind: Mapped[str | None] = mapped_column(String(8), comment="pct / abs")
    tolerance: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text, comment="口径不同的原因 / 需要核对的可能原因 / 暂无的原因")
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, comment="中间值、出处链接、用到的标签")
    run_key: Mapped[str | None] = mapped_column(String(32), comment="复核时最新申报的 accession number")
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
