"""从数据库读取一家公司的原始事实，供标准化使用。"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_sources.base import Fact
from app.models import Filing, XbrlFact


def load_facts(session: Session, company_id: int) -> list[Fact]:
    rows = session.scalars(select(XbrlFact).where(XbrlFact.company_id == company_id))
    return [
        Fact(taxonomy=r.taxonomy, tag=r.tag, unit=r.unit, value=r.value, period_start=r.period_start,
             period_end=r.period_end, fiscal_year=r.fiscal_year, fiscal_period=r.fiscal_period, form=r.form,
             accession_number=r.accession_number, filed=r.filed, frame=r.frame)
        for r in rows
    ]


def load_report_dates(session: Session, company_id: int) -> dict[str, date]:
    rows = session.execute(select(Filing.accession_number, Filing.report_date)
                           .where(Filing.company_id == company_id, Filing.report_date.is_not(None)))
    return {a: d for a, d in rows}
