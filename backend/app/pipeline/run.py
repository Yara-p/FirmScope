"""阶段 1 管道入口：下载 → 标准化 → 指标计算 → 入库。

用法（在 backend/ 下）：
    .venv\\Scripts\\python -m app.pipeline.run MSFT [AAPL ...]
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.analysis.industry import unsupported_reason
from app.analysis.metrics import MetricResult, compute_all
from app.db import SessionLocal
from app.models import Company, MetricValue
from app.pipeline.ingest import ingest_company
from app.pipeline.load import load_facts, load_report_dates
from app.pipeline.standardize import Standardized, standardize


def store_metrics(session: Session, company: Company, results: list[MetricResult]) -> int:
    """指标是确定性计算结果：整体替换该公司的旧结果。"""
    session.execute(delete(MetricValue).where(MetricValue.company_id == company.id))
    now = datetime.now(UTC)
    session.add_all(
        MetricValue(
            company_id=company.id, metric_id=r.metric_id, period_type=r.slot.period_type,
            fiscal_year=r.slot.fiscal_year, fiscal_period=r.slot.fiscal_period,
            period_start=r.period_start, period_end=r.period_end, calendar_period=r.calendar_period,
            value=r.value, unit=r.unit, basis="GAAP", share_basis=r.share_basis,
            unavailable_reason=r.unavailable_reason, source="sec_xbrl", inputs=r.inputs,
            formula_version=r.formula_version, computed_at=now,
        )
        for r in results
    )
    session.commit()
    return len(results)


def is_up_to_date(session: Session, ticker: str) -> bool:
    from sqlalchemy import func, select

    from app.pipeline.refresh import check_updates

    company = session.scalars(select(Company).where(func.upper(Company.ticker) == ticker.upper())).first()
    if company is None or session.scalar(select(MetricValue.id).where(MetricValue.company_id == company.id)
                                         .limit(1)) is None:
        return False
    return not check_updates(session, company).new_filings


def process_company(session: Session, ticker: str) -> tuple[Company, Standardized, list[MetricResult]]:
    ingest = ingest_company(session, ticker)
    company = ingest.company
    std = standardize(load_facts(session, company.id), load_report_dates(session, company.id))
    results = compute_all(std, unsupported_reason=unsupported_reason(company.sic))
    store_metrics(session, company, results)
    # 阶段 6：新期间入库后自动对照投资逻辑（只用规则）
    from app.analysis.theses import record_checks

    record_checks(session, company)
    # 阶段 8：数据复核（规则判断；FMP 不可用时记录原因，不影响入库）
    from app.analysis.source_checks import run_source_checks

    try:
        run_source_checks(session, company, std)
    except Exception as e:  # noqa: BLE001 — 复核失败只提示，不阻断管道
        session.rollback()
        print(f"{company.ticker}：数据复核失败（{type(e).__name__}: {e}），可在页面上手动重跑")
    return company, std, results


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="FirmScope 数据管道")
    parser.add_argument("tickers", nargs="+")
    parser.add_argument("--force", action="store_true", help="没有新的 10-K / 10-Q 也重新下载并计算")
    args = parser.parse_args(argv)
    for t in args.tickers:
        with SessionLocal() as session:
            # 用户 2026-12-04：已入库且 SEC 上没有新的 10-K / 10-Q，就直接用上次的结果
            if not args.force and is_up_to_date(session, t):
                print(f"{t.upper()}：没有新的 10-K / 10-Q，沿用上次入库的数据（--force 强制重算）")
                continue
            company, std, results = process_company(session, t)
            ok = sum(r.value is not None for r in results)
            years = [y.label for y in std.calendar]
            print(f"{company.ticker} {company.name}: 财年 {years[0]}–{years[-1]}，"
                  f"指标 {len(results)} 条（有值 {ok}，暂无数据 {len(results) - ok}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
