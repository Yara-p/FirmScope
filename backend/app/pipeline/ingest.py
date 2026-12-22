"""下载并入库：公司 → 申报列表 → XBRL 事实。

“每份申报只处理一次”（SPEC 原则 4）：
- 申报列表每次都会刷新（缓存 6 小时）；
- 只有出现尚未处理的 XBRL 申报时，才重新下载 companyfacts；
- 事实按唯一键插入，已存在的跳过，所以重述前后的版本都会保留。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.data_sources.base import Fact
from app.data_sources.sec import SecEdgarProvider, SecXbrlProvider, sec_edgar, sec_xbrl
from app.models import Company, Filing, XbrlFact


@dataclass
class IngestResult:
    company: Company
    new_filings: int
    facts_downloaded: bool
    facts_inserted: int


def upsert_company(session: Session, edgar: SecEdgarProvider, ticker_or_cik: str) -> Company:
    info = edgar.lookup_company(ticker_or_cik)
    company = session.scalar(select(Company).where(Company.cik == info.cik))
    if company is None:
        company = Company(cik=info.cik, name=info.name)
        session.add(company)
    requested = ticker_or_cik.strip().upper()
    company.name = info.name
    company.ticker = requested if requested in info.tickers else (info.tickers[0] if info.tickers else None)
    company.sic = info.sic
    company.sic_description = info.sic_description
    company.fiscal_year_end = info.fiscal_year_end
    company.exchange = info.exchanges[0] if info.exchanges else None
    session.flush()
    return company


def sync_filings(session: Session, edgar: SecEdgarProvider, company: Company) -> int:
    existing = set(session.scalars(select(Filing.accession_number).where(Filing.company_id == company.id)))
    new = 0
    for f in edgar.list_filings(company.cik):
        if f.accession_number in existing:
            continue
        session.add(Filing(
            company_id=company.id,
            accession_number=f.accession_number,
            form=f.form,
            filing_date=f.filing_date,
            report_date=f.report_date,
            primary_document=f.primary_document,
            url=f.url,
            is_xbrl=f.is_xbrl,
        ))
        new += 1
    session.flush()
    return new


def insert_facts(session: Session, company_id: int, facts: list[Fact], batch: int = 2000) -> int:
    rows = [
        dict(company_id=company_id, taxonomy=f.taxonomy, tag=f.tag, unit=f.unit, value=f.value,
             period_start=f.period_start, period_end=f.period_end, fiscal_year=f.fiscal_year,
             fiscal_period=f.fiscal_period, form=f.form, accession_number=f.accession_number,
             filed=f.filed, frame=f.frame)
        for f in facts
    ]
    inserted = 0
    for i in range(0, len(rows), batch):
        stmt = sqlite_insert(XbrlFact).values(rows[i:i + batch]).on_conflict_do_nothing()
        inserted += session.execute(stmt).rowcount or 0
    return inserted


def ingest_company(session: Session, ticker_or_cik: str, *, edgar: SecEdgarProvider = sec_edgar,
                   xbrl: SecXbrlProvider = sec_xbrl) -> IngestResult:
    company = upsert_company(session, edgar, ticker_or_cik)
    new_filings = sync_filings(session, edgar, company)

    pending = list(session.scalars(
        select(Filing).where(Filing.company_id == company.id, Filing.is_xbrl.is_(True),
                             Filing.processed_at.is_(None))
    ))
    has_facts = session.scalar(select(XbrlFact.id).where(XbrlFact.company_id == company.id).limit(1)) is not None
    if not pending and has_facts:
        session.commit()
        return IngestResult(company, new_filings, facts_downloaded=False, facts_inserted=0)

    # 有新的 XBRL 申报：强制重新下载 companyfacts（max_age=0）
    facts = xbrl.get_company_facts(company.cik, max_age_seconds=0 if pending else None)
    inserted = insert_facts(session, company.id, facts)

    # companyfacts 里已出现的申报标记为已处理；刚提交、SEC 还没收录的下次再处理。
    # 提交超过 30 天仍未出现的（例如只含封面信息的修正申报）也标记，避免每次都重新下载。
    seen = {f.accession_number for f in facts}
    now = datetime.now(UTC)
    for filing in pending:
        if filing.accession_number in seen or (now.date() - filing.filing_date).days > 30:
            filing.processed_at = now
    session.commit()
    return IngestResult(company, new_filings, facts_downloaded=True, facts_inserted=inserted)
