"""阶段 5：行业基准（Damodaran、Census QFR）、Damodaran 行业成员名单、收藏。

行业基准是外部机构发布的行业汇总值，不是单个公司的数据；每个数字带数据集（来源、期间、发布日期、链接）。
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class BenchmarkDataset(Base):
    """一份导入的外部数据文件。重新导入同一文件会整体替换其 industry_stats。"""

    __tablename__ = "benchmark_datasets"
    __table_args__ = (UniqueConstraint("source", "file_name", "period"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(16), comment="damodaran / qfr")
    file_name: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255), comment="数据集说明，如 Margins by Industry (US)")
    period: Mapped[str] = mapped_column(String(16), comment="数据期间：damodaran 为发布年份，qfr 为最新季度如 2026Q2")
    published_on: Mapped[date | None] = mapped_column(Date, comment="文件内的更新日期或官网发布日期")
    url: Mapped[str] = mapped_column(Text, comment="原始文件下载地址")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class IndustryStat(Base):
    """行业汇总值（SPEC 第 11 节 industry_stats，含来源和日期）。"""

    __tablename__ = "industry_stats"
    __table_args__ = (
        UniqueConstraint("dataset_id", "industry", "stat_key", "period"),
        Index("ix_industry_stats_lookup", "source", "industry", "stat_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("benchmark_datasets.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(16))
    industry: Mapped[str] = mapped_column(String(128), comment="原数据集里的行业名（英文原文）")
    stat_key: Mapped[str] = mapped_column(String(64), comment="原数据集的列 / 行名（规范化后的键）")
    period: Mapped[str] = mapped_column(String(16), comment="damodaran 为年份；qfr 为季度如 2026Q2")
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(16), comment="ratio / USD_millions / count / years / x")
    label: Mapped[str] = mapped_column(Text, comment="原数据集里的列名或行名，原样保存")


class IndustryMember(Base):
    """Damodaran indname.xlsx 中的美国公司 → 行业归属（只存名单，不含任何财务数字）。"""

    __tablename__ = "industry_members"
    __table_args__ = (UniqueConstraint("dataset_id", "exchange_ticker"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("benchmark_datasets.id", ondelete="CASCADE"))
    company_name: Mapped[str] = mapped_column(String(255))
    exchange_ticker: Mapped[str] = mapped_column(String(64))
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    industry: Mapped[str] = mapped_column(String(128), index=True)
    sector: Mapped[str | None] = mapped_column(String(64), comment="Primary Sector")
    sic: Mapped[str | None] = mapped_column(String(8))


class Favorite(Base):
    __tablename__ = "favorites"
    __table_args__ = (UniqueConstraint("kind", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), comment="company / industry")
    key: Mapped[str] = mapped_column(String(128), comment="公司为大写 ticker，行业为 Damodaran 行业名")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
