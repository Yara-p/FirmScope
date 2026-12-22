import threading

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.company_info import build_company_info
from app.analysis.research import build_research
from app.db import get_session
from app.models import Company

router = APIRouter(prefix="/company", tags=["company"])


def _company(session: Session, ticker: str) -> Company:
    company = session.scalars(select(Company).where(func.upper(Company.ticker) == ticker.upper())).first()
    if company is None:
        raise HTTPException(
            status_code=404,
            detail=f"{ticker.upper()} 尚未入库：请先在 backend/ 下运行 python -m app.pipeline.run {ticker.upper()}",
        )
    return company


@router.get("/{ticker}/info")
def company_info(ticker: str, session: Session = Depends(get_session)) -> dict:
    """公司信息 tab 的数字部分：基本信息、指标卡片、三年核心财务表、红旗检测。"""
    return build_company_info(session, _company(session, ticker))


@router.get("/{ticker}/research")
def company_research(ticker: str, session: Session = Depends(get_session)) -> dict:
    """公司信息 tab 的文本抽取部分：公司画像、业务板块、风险因素、未来战略（只读已入库结果，不调用 LLM）。"""
    return build_research(session, _company(session, ticker))


# ---------------------------------------------------------------- 阶段 5：从搜索结果入库（只跑数字管道，不调用 LLM）

_INGEST: dict[str, dict] = {}
_INGEST_LOCK = threading.Lock()


def _run_ingest(ticker: str) -> None:
    from app.db import SessionLocal
    from app.pipeline.run import process_company

    try:
        with SessionLocal() as session:
            company, _std, results = process_company(session, ticker)
        ok = sum(r.value is not None for r in results)
        _INGEST[ticker] = {"status": "done", "message": f"{company.name}：指标 {len(results)} 条（有值 {ok}）"}
    except Exception as e:  # noqa: BLE001 — 原因显示给用户
        _INGEST[ticker] = {"status": "failed", "message": getattr(e, "reason", None) or str(e)}


@router.post("/{ticker}/ingest")
def start_ingest(ticker: str) -> dict:
    """下载 SEC 申报列表和 companyfacts → 标准化 → 指标入库。LLM 抽取需另外手动触发。"""
    t = ticker.strip().upper()
    with _INGEST_LOCK:
        if _INGEST.get(t, {}).get("status") == "running":
            return {"ticker": t, **_INGEST[t]}
        _INGEST[t] = {"status": "running", "message": "正在下载 SEC 数据并计算指标"}
    threading.Thread(target=_run_ingest, args=(t,), daemon=True).start()
    return {"ticker": t, **_INGEST[t]}


@router.get("/{ticker}/ingest")
def ingest_status(ticker: str) -> dict:
    t = ticker.strip().upper()
    return {"ticker": t, **_INGEST.get(t, {"status": "idle", "message": None})}


# ---------------------------------------------------------------- 阶段 8：数据复核（规则判断，不调用 LLM）


@router.get("/{ticker}/checks")
def company_checks(ticker: str, session: Session = Depends(get_session)) -> dict:
    """XBRL vs FMP、股价、内部勾稽、新鲜度。最新申报还没复核过时先跑一次。"""
    from app.analysis.source_checks import build_checks_page, ensure_checks

    company = _company(session, ticker)
    ensure_checks(session, company)
    return build_checks_page(session, company)


@router.post("/{ticker}/checks/run")
def rerun_checks(ticker: str, session: Session = Depends(get_session)) -> dict:
    """手动重跑：重新请求 FMP（约 7 次调用，免费档每天 250 次）后重算全部规则。"""
    from app.analysis.source_checks import build_checks_page, run_source_checks

    company = _company(session, ticker)
    run_source_checks(session, company, force_fetch=True)
    return build_checks_page(session, company)
