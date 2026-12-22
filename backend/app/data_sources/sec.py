"""SEC EDGAR 数据源：公司目录、申报列表、XBRL companyfacts。

访问要求（https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data）：
- 请求头声明 User-Agent；
- 不超过每秒 10 次请求。
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Any

from app.config import get_settings
from app.data_sources.base import (
    CompanyInfo,
    DataProvider,
    DataUnavailable,
    Fact,
    FilingRef,
    SourceRef,
    register_provider,
)
from app.data_sources.http import CachedHttpClient, HttpFetchError, RateLimiter

DATA_BASE = "https://data.sec.gov"
WWW_BASE = "https://www.sec.gov"

TTL_TICKERS = 24 * 3600
TTL_SUBMISSIONS = 6 * 3600
PERIODIC_FORMS = ("10-K", "10-Q", "10-K/A", "10-Q/A")


def normalize_cik(cik: str | int) -> str:
    digits = str(cik).strip().lstrip("CIK").strip()
    if not digits.isdigit():
        raise ValueError(f"无效的 CIK：{cik!r}")
    return digits.zfill(10)


def filing_url(cik: str, accession: str, primary_document: str | None = None) -> str:
    base = f"{WWW_BASE}/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
    return f"{base}/{primary_document}" if primary_document else f"{base}/{accession}-index.htm"


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


@lru_cache
def get_sec_client() -> CachedHttpClient:
    s = get_settings()
    if not s.sec_user_agent.strip():
        raise DataUnavailable("backend/.env 未设置 SEC_USER_AGENT，无法访问 SEC", provider="sec")
    return CachedHttpClient(
        headers={"User-Agent": s.sec_user_agent.strip(), "Accept-Encoding": "gzip, deflate"},
        limiter=RateLimiter(min(s.sec_max_requests_per_second, 10.0)),
        cache_dir=s.data_dir / "raw" / "sec",
    )


class SecEdgarProvider(DataProvider):
    """公司目录 + 申报列表。"""

    name = "sec_edgar"

    def __init__(self, client: CachedHttpClient | None = None):
        self._client = client

    @property
    def client(self) -> CachedHttpClient:
        return self._client or get_sec_client()

    def _ticker_map(self) -> dict[str, str]:
        data = self.client.get_json(f"{WWW_BASE}/files/company_tickers.json",
                                    cache_key="company_tickers.json", max_age_seconds=TTL_TICKERS)
        return {row["ticker"].upper(): normalize_cik(row["cik_str"]) for row in data.values()}

    def resolve_cik(self, ticker_or_cik: str) -> str:
        key = ticker_or_cik.strip().upper()
        if key.lstrip("CIK").isdigit():
            return normalize_cik(key)
        cik = self._ticker_map().get(key)
        if cik is None:
            raise DataUnavailable(f"SEC 代码表中没有 {key}", provider=self.name)
        return cik

    def submissions(self, cik: str, *, max_age_seconds: float | None = TTL_SUBMISSIONS) -> dict[str, Any]:
        cik = normalize_cik(cik)
        try:
            return self.client.get_json(f"{DATA_BASE}/submissions/CIK{cik}.json",
                                        cache_key=f"submissions/CIK{cik}.json", max_age_seconds=max_age_seconds)
        except HttpFetchError as e:
            raise DataUnavailable(f"无法获取 SEC 申报列表：{e}", provider=self.name) from e

    def lookup_company(self, ticker_or_cik: str) -> CompanyInfo:
        cik = self.resolve_cik(ticker_or_cik)
        sub = self.submissions(cik)
        return CompanyInfo(
            cik=cik,
            name=sub["name"],
            tickers=tuple(sub.get("tickers") or ()),
            sic=sub.get("sic") or None,
            sic_description=sub.get("sicDescription") or None,
            fiscal_year_end=sub.get("fiscalYearEnd") or None,
            exchanges=tuple(e for e in (sub.get("exchanges") or ()) if e),
            source=SourceRef(provider=self.name, url=f"{DATA_BASE}/submissions/CIK{cik}.json"),
        )

    def list_filings(self, cik: str, forms: tuple[str, ...] = PERIODIC_FORMS, *,
                     max_age_seconds: float | None = TTL_SUBMISSIONS) -> list[FilingRef]:
        cik = normalize_cik(cik)
        sub = self.submissions(cik, max_age_seconds=max_age_seconds)
        blocks = [sub["filings"]["recent"]]
        for f in sub["filings"].get("files", []):
            # 历史分页文件不会再变，永久缓存
            older = self.client.get_json(f"{DATA_BASE}/submissions/{f['name']}",
                                         cache_key=f"submissions/{f['name']}", max_age_seconds=None)
            blocks.append(older)

        out: dict[str, FilingRef] = {}
        for b in blocks:
            for i, form in enumerate(b["form"]):
                if form not in forms:
                    continue
                accn = b["accessionNumber"][i]
                primary = b["primaryDocument"][i] or None
                out[accn] = FilingRef(
                    accession_number=accn,
                    form=form,
                    filing_date=date.fromisoformat(b["filingDate"][i]),
                    report_date=_d(b["reportDate"][i]),
                    primary_document=primary,
                    url=filing_url(cik, accn, primary),
                    is_xbrl=bool(b.get("isXBRL", [0] * len(b["form"]))[i]),
                )
        return sorted(out.values(), key=lambda f: f.filing_date)


class SecXbrlProvider(DataProvider):
    """XBRL companyfacts（全部已申报的事实，含每个版本）。"""

    name = "sec_xbrl"

    def __init__(self, client: CachedHttpClient | None = None):
        self._client = client

    @property
    def client(self) -> CachedHttpClient:
        return self._client or get_sec_client()

    def get_company_facts(self, cik: str, *, max_age_seconds: float | None = TTL_SUBMISSIONS) -> list[Fact]:
        cik = normalize_cik(cik)
        try:
            data = self.client.get_json(f"{DATA_BASE}/api/xbrl/companyfacts/CIK{cik}.json",
                                        cache_key=f"companyfacts/CIK{cik}.json", max_age_seconds=max_age_seconds)
        except HttpFetchError as e:
            if e.status == 404:
                raise DataUnavailable("SEC 没有该公司的 XBRL 财务数据", provider=self.name) from e
            raise DataUnavailable(f"无法获取 SEC XBRL 数据：{e}", provider=self.name) from e
        return parse_company_facts(data)


def parse_company_facts(data: dict[str, Any]) -> list[Fact]:
    facts: list[Fact] = []
    for taxonomy, tags in data.get("facts", {}).items():
        for tag, body in tags.items():
            for unit, rows in body.get("units", {}).items():
                for r in rows:
                    if "end" not in r or "val" not in r or "accn" not in r:
                        continue
                    facts.append(Fact(
                        taxonomy=taxonomy,
                        tag=tag,
                        unit=unit,
                        value=float(r["val"]),
                        period_start=_d(r.get("start")),
                        period_end=date.fromisoformat(r["end"]),
                        fiscal_year=r.get("fy"),
                        fiscal_period=r.get("fp"),
                        form=r.get("form"),
                        accession_number=r["accn"],
                        filed=_d(r.get("filed")),
                        frame=r.get("frame"),
                    ))
    return facts


sec_edgar = SecEdgarProvider()
sec_xbrl = SecXbrlProvider()
register_provider(sec_edgar)
register_provider(sec_xbrl)
