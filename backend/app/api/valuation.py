"""阶段 6：估值&投资 tab 的 API。除 POST …/valuation/ai-summary（按需调用 LLM）外全部是确定性计算。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm.access import LLMNotReady
from app.analysis import strategies, theses, valuation_ai
from app.analysis.valuation_page import build_page, reset_overrides, save_overrides
from app.api.company import _company
from app.db import get_session
from app.llm.base import LLMError, LLMRateLimited
from app.models import Thesis

router = APIRouter(tags=["valuation"])


@router.get("/company/{ticker}/valuation")
def valuation(ticker: str, session: Session = Depends(get_session)) -> dict:
    return build_page(session, _company(session, ticker))


@router.post("/company/{ticker}/valuation/ai-summary")
def ai_summary(ticker: str, session: Session = Depends(get_session)) -> dict:
    """生成估值小结 + 策略小结（调用 LLM，约几十秒；同样的材料命中缓存）。返回整页数据。"""
    company = _company(session, ticker)
    page = build_page(session, company)
    try:
        valuation_ai.generate(session, company, page)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except LLMNotReady:
        raise                   # main.py 统一返回 503 + code=ai_not_ready，前端弹登录引导
    except LLMRateLimited as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except LLMError as e:
        raise HTTPException(status_code=503, detail=f"生成失败：{e}") from e
    return build_page(session, company)


class DcfUpdate(BaseModel):
    # {bear|base|bull: {growth, fcf_margin, wacc, terminal_growth, probability}}；只传要覆盖的参数，null = 用默认
    scenarios: dict[str, dict[str, float | None]] = Field(default_factory=dict)
    deduct_sbc: bool | None = None


@router.put("/company/{ticker}/valuation/dcf")
def update_dcf(ticker: str, body: DcfUpdate, session: Session = Depends(get_session)) -> dict:
    company = _company(session, ticker)
    try:
        save_overrides(session, company, body.scenarios, body.deduct_sbc)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return build_page(session, company)


@router.delete("/company/{ticker}/valuation/dcf")
def reset_dcf(ticker: str, session: Session = Depends(get_session)) -> dict:
    company = _company(session, ticker)
    reset_overrides(session, company)
    return build_page(session, company)


# ---------------------------------------------------------------- 策略


class StrategyBody(BaseModel):
    name: str
    question: str = ""
    criteria: list[dict[str, Any]]


@router.get("/valuation/strategies")
def list_strategies(session: Session = Depends(get_session)) -> dict:
    return {"strategies": strategies.list_strategies(session), "metrics": theses.thesis_metric_options(),
            "ops": list(strategies.OPS), "compares": list(strategies.COMPARES)}


@router.post("/valuation/strategies")
def create_strategy(body: StrategyBody, session: Session = Depends(get_session)) -> dict:
    try:
        key = strategies.save_strategy(session, None, body.name, body.question, body.criteria)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"key": key}


@router.put("/valuation/strategies/{key}")
def update_strategy(key: str, body: StrategyBody, session: Session = Depends(get_session)) -> dict:
    try:
        strategies.save_strategy(session, key, body.name, body.question, body.criteria)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"key": key}


@router.delete("/valuation/strategies/{key}")
def delete_strategy(key: str, session: Session = Depends(get_session)) -> dict:
    """内置策略：恢复默认；自定义策略：删除。"""
    if not strategies.delete_strategy(session, key):
        raise HTTPException(status_code=404, detail="没有改过的版本或策略不存在")
    return {"ok": True}


# ---------------------------------------------------------------- 投资逻辑


class ThesisBody(BaseModel):
    text: str
    metric_id: str
    op: str
    threshold: float


def _thesis(session: Session, ticker: str, thesis_id: int) -> Thesis:
    company = _company(session, ticker)
    t = session.scalars(select(Thesis).where(Thesis.id == thesis_id, Thesis.company_id == company.id)).first()
    if t is None:
        raise HTTPException(status_code=404, detail="投资逻辑不存在")
    return t


@router.post("/company/{ticker}/theses")
def create_thesis(ticker: str, body: ThesisBody, session: Session = Depends(get_session)) -> dict:
    company = _company(session, ticker)
    try:
        t = theses.create(session, company, body.text, body.metric_id, body.op, body.threshold)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"id": t.id}


@router.put("/company/{ticker}/theses/{thesis_id}")
def update_thesis(ticker: str, thesis_id: int, body: ThesisBody, session: Session = Depends(get_session)) -> dict:
    t = _thesis(session, ticker, thesis_id)
    try:
        theses.update(session, t, body.text, body.metric_id, body.op, body.threshold)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"id": t.id}


@router.delete("/company/{ticker}/theses/{thesis_id}")
def delete_thesis(ticker: str, thesis_id: int, session: Session = Depends(get_session)) -> dict:
    theses.delete(session, _thesis(session, ticker, thesis_id))
    return {"ok": True}
