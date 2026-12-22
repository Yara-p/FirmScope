"""阶段 7：债券与信用（SPEC 第 11 节 bonds / bond_prices / ratings / covenants）。

数字来源写在每行的 source：
- xbrl  = 申报 XBRL 实例的维度事实（DebtInstrumentAxis）
- table = 规则解析债务附注表格（原始 HTML）
- llm   = LLM 从附注文字读出，needs_review = True，界面标“LLM 抽取，待核对”
- manual = 用户手动输入（只用于 bond_prices）
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Bond(Base):
    """一只债券或一组债券（XBRL 按发行批次标注、票息是区间时，coupon/coupon_max 给出区间）。"""

    __tablename__ = "bonds"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"), index=True, comment="来源申报")
    seq: Mapped[int] = mapped_column(Integer, default=0)
    key: Mapped[str] = mapped_column(String(128), comment="同一申报内唯一：XBRL 成员名或表格行标签")
    name: Mapped[str] = mapped_column(Text)
    coupon: Mapped[float | None] = mapped_column(Float, comment="票息（小数）；区间时为最低")
    coupon_max: Mapped[float | None] = mapped_column(Float)
    maturity_year: Mapped[int | None] = mapped_column(Integer, comment="区间时为最早")
    maturity_year_max: Mapped[int | None] = mapped_column(Integer)
    maturity_date: Mapped[date | None] = mapped_column(Date)
    principal: Mapped[float | None] = mapped_column(Float, comment="期末本金（USD）")
    principal_prior: Mapped[float | None] = mapped_column(Float, comment="上期末本金（USD）")
    currency: Mapped[str | None] = mapped_column(String(8))
    seniority: Mapped[str | None] = mapped_column(String(24),
                                                  comment="secured | senior_unsecured | subordinated | unknown")
    rate_type: Mapped[str | None] = mapped_column(String(12), comment="fixed | floating | unknown")
    issuer: Mapped[str | None] = mapped_column(Text, comment="发行主体（结构性次级用）")
    source: Mapped[str] = mapped_column(String(12), comment="xbrl | table | llm")
    needs_review: Mapped[bool] = mapped_column(default=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict,
                                                    comment="{as_of, xbrl_member, row_text, call, citations…}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BondPrice(Base):
    """手动输入的债券价格（用户 2026-12-06：无免费个券价格源）。price 为面值的百分比，如 97.25。"""

    __tablename__ = "bond_prices"

    id: Mapped[int] = mapped_column(primary_key=True)
    bond_key: Mapped[str] = mapped_column(String(160), index=True, comment="ticker|bond.key，申报更新后仍能对上")
    price: Mapped[float] = mapped_column(Float)
    price_date: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(16), default="manual")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Rating(Base):
    """公司自己披露的评级：XBRL DebtInstrumentCreditRating 或申报文字（LLM，带引用）。"""

    __tablename__ = "ratings"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"), index=True)
    agency: Mapped[str] = mapped_column(String(32), comment="S&P | Moody's | Fitch | 未说明")
    rating: Mapped[str] = mapped_column(String(16))
    outlook: Mapped[str | None] = mapped_column(String(24))
    scope: Mapped[str] = mapped_column(Text, default="", comment="适用对象：issuer / senior unsecured …")
    as_of: Mapped[date | None] = mapped_column(Date, comment="申报日或报告期末")
    source: Mapped[str] = mapped_column(String(12), comment="xbrl | llm")
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Covenant(Base):
    """条款与保护（LLM 从 10-K 附注、契约、信贷协议抽取，每条带核对过的原文出处）。

    threshold 是 LLM 从合同文字读出的数字（如最高杠杆 4.75），按原则 1 只作参考：needs_review 恒为 True。
    """

    __tablename__ = "covenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(32),
                                      comment="maintenance | incurrence | change_of_control | call | "
                                              "structural_subordination | security | other")
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text, default="")
    applies_to: Mapped[str] = mapped_column(Text, default="")
    metric: Mapped[str | None] = mapped_column(String(32), comment="leverage | interest_coverage | 其他（余量用）")
    threshold: Mapped[float | None] = mapped_column(Float)
    threshold_op: Mapped[str | None] = mapped_column(String(4), comment="<= | >=")
    needs_review: Mapped[bool] = mapped_column(default=True)
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    llm_cache_id: Mapped[int | None] = mapped_column(ForeignKey("llm_cache.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
