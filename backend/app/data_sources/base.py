"""DataProvider 统一接口（SPEC 5.1）。

每个数据源实现自己能提供的那部分能力（Protocol），并声明 name；
字段该用哪个数据源由 config/sources.yaml 决定，见 resolve_providers()。
缺数据时抛 DataUnavailable 并说明原因，绝不返回默认值（SPEC 原则 5）。
"""

from __future__ import annotations

from abc import ABC
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable

from app.config import load_yaml_config


class DataUnavailable(Exception):
    """数据源没有这项数据。reason 会原样显示给用户。"""

    def __init__(self, reason: str, *, provider: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.provider = provider


@dataclass(frozen=True)
class SourceRef:
    """一条数据的出处，前端用它生成“来源”链接。"""

    provider: str
    url: str | None = None
    accession_number: str | None = None
    retrieved_on: date | None = None


@dataclass(frozen=True)
class CompanyInfo:
    cik: str
    name: str
    tickers: tuple[str, ...]
    sic: str | None
    sic_description: str | None
    fiscal_year_end: str | None
    exchanges: tuple[str, ...] = ()
    source: SourceRef | None = None


@dataclass(frozen=True)
class FilingRef:
    accession_number: str
    form: str
    filing_date: date
    report_date: date | None
    primary_document: str | None
    url: str | None
    is_xbrl: bool = False


@dataclass(frozen=True)
class Fact:
    """一条原始财务事实，保留所有出处信息，不做任何口径处理。"""

    taxonomy: str
    tag: str
    unit: str
    value: float
    period_start: date | None
    period_end: date
    fiscal_year: int | None
    fiscal_period: str | None
    form: str | None
    accession_number: str
    filed: date | None
    frame: str | None = None


@dataclass(frozen=True)
class PricePoint:
    day: date
    close: float
    source: SourceRef = field(compare=False)


class DataProvider(ABC):  # noqa: B024 — 只承载公共属性，能力由下面的 Protocol 定义
    name: str


@runtime_checkable
class CompanyDirectory(Protocol):
    name: str

    def lookup_company(self, ticker_or_cik: str) -> CompanyInfo: ...


@runtime_checkable
class FilingsProvider(Protocol):
    name: str

    def list_filings(self, cik: str, forms: tuple[str, ...] = ("10-K", "10-Q")) -> list[FilingRef]: ...


@runtime_checkable
class FinancialFactsProvider(Protocol):
    name: str

    def get_company_facts(self, cik: str) -> list[Fact]: ...


@runtime_checkable
class PriceProvider(Protocol):
    name: str

    def get_daily_prices(self, ticker: str, start: date, end: date) -> list[PricePoint]: ...


_REGISTRY: dict[str, DataProvider] = {}


def register_provider(provider: DataProvider) -> None:
    _REGISTRY[provider.name] = provider


def resolve_providers(field_name: str, *, include_fallback: bool = True) -> list[DataProvider]:
    """按 sources.yaml 的优先级返回已注册的数据源。未注册的名字跳过（还没实现的数据源）。"""
    cfg = load_yaml_config("sources")["fields"].get(field_name)
    if cfg is None:
        raise KeyError(f"config/sources.yaml 未定义字段 {field_name!r}")
    names = list(cfg.get("primary", []))
    if include_fallback:
        names += cfg.get("fallback", [])
    return [_REGISTRY[n] for n in names if n in _REGISTRY]
