"""阶段 7：债券与信用 tab 的 API。除 POST …/credit/extract（按需调用 LLM）外全部是确定性计算。"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.llm.access import LLMNotReady
from app.analysis.credit_page import build_page
from app.api.company import _company
from app.db import get_session
from app.extraction import credit_tasks
from app.llm.base import LLMError, LLMRateLimited
from app.models import Bond, BondPrice, Company, ExtractionJob
from app.pipeline.debt import latest_10k

router = APIRouter(tags=["credit"])


@router.get("/company/{ticker}/credit")
def credit(ticker: str, session: Session = Depends(get_session)) -> dict:
    return build_page(session, _company(session, ticker))


def _run(session: Session, company: Company, spec: credit_tasks.TaskSpec | None, task: str, filing_id: int) -> None:
    job = session.scalars(select(ExtractionJob).where(ExtractionJob.company_id == company.id,
                                                      ExtractionJob.filing_id == filing_id,
                                                      ExtractionJob.task == task)).first()
    if job is None:
        job = ExtractionJob(company_id=company.id, filing_id=filing_id, task=task, status="pending", llm_calls=0)
        session.add(job)
        session.commit()
    if spec is None:
        job.status, job.note = "skipped", "没有可用的申报材料"
        session.commit()
        return
    try:
        result, stats = spec.run(session)
    except LLMNotReady:
        session.rollback()
        raise
    except (LLMRateLimited, LLMError) as e:
        session.rollback()
        job.status, job.error = "failed", str(e)[:1000]
        session.commit()
        raise
    job.status, job.error, job.note = "done", None, spec.note
    job.prompt_version = spec.prompt_version
    job.llm_calls += int(result.called)
    session.commit()


@router.post("/company/{ticker}/credit/extract")
def extract(ticker: str, session: Session = Depends(get_session)) -> dict:
    """抽取债务条款（优先级、授信、评级）+ 条款与保护（契约）。调用 LLM，约 1–3 分钟；同样的材料命中缓存。"""
    company = _company(session, ticker)
    filing = latest_10k(session, company)
    if filing is None:
        raise HTTPException(status_code=422, detail="没有 10-K")
    build_page(session, company)          # 确保债券清单已解析
    bonds = list(session.scalars(select(Bond).where(Bond.company_id == company.id, Bond.filing_id == filing.id,
                                                    Bond.source.in_(("xbrl", "table"))).order_by(Bond.seq)).all())
    try:
        _run(session, company, credit_tasks.debt_terms_spec(session, company, filing, bonds), "extract_debt_terms",
             filing.id)
        _run(session, company, credit_tasks.covenants_spec(session, company, filing), "extract_covenants", filing.id)
    except LLMNotReady:
        raise                   # main.py 统一返回 503 + code=ai_not_ready，前端弹登录引导
    except LLMRateLimited as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except LLMError as e:
        raise HTTPException(status_code=503, detail=f"抽取失败：{e}") from e
    return build_page(session, company)


class PriceBody(BaseModel):
    price: float = Field(gt=0, lt=300, description="面值的百分比，如 97.25")
    price_date: date
    note: str = ""


def _bond(session: Session, company: Company, bond_id: int) -> Bond:
    b = session.get(Bond, bond_id)
    if b is None or b.company_id != company.id:
        raise HTTPException(status_code=404, detail="没有这只债券")
    return b


@router.put("/company/{ticker}/credit/bonds/{bond_id}/price")
def set_price(ticker: str, bond_id: int, body: PriceBody, session: Session = Depends(get_session)) -> dict:
    company = _company(session, ticker)
    b = _bond(session, company, bond_id)
    if body.price_date > date.today():
        raise HTTPException(status_code=400, detail="报价日期不能晚于今天")
    session.add(BondPrice(bond_key=f"{company.ticker}|{b.key}", price=body.price, price_date=body.price_date,
                          source="manual", note=body.note[:200]))
    session.commit()
    return build_page(session, company)


@router.delete("/company/{ticker}/credit/bonds/{bond_id}/price")
def clear_price(ticker: str, bond_id: int, session: Session = Depends(get_session)) -> dict:
    company = _company(session, ticker)
    b = _bond(session, company, bond_id)
    session.execute(delete(BondPrice).where(BondPrice.bond_key == f"{company.ticker}|{b.key}"))
    session.commit()
    return build_page(session, company)
