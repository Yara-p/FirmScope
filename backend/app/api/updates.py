"""已入库公司的增量更新（用户 2026-12-04）：没有新的 10-K / 10-Q 时直接用上次的内容；有就后台自动更新。"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.company import _company
from app.db import get_session
from app.pipeline.refresh import ensure_fresh, start_extract, update_status

router = APIRouter(prefix="/company", tags=["company"])


@router.post("/{ticker}/updates")
def check_and_update(ticker: str, session: Session = Depends(get_session)) -> dict:
    """打开公司页时调用：检查 SEC 有没有新申报（每家每天最多请求一次），有就在后台更新。"""
    return ensure_fresh(session, _company(session, ticker))


@router.get("/{ticker}/updates")
def get_update_status(ticker: str) -> dict:
    """后台更新的进度（不访问 SEC）。"""
    return update_status(ticker)


@router.post("/{ticker}/extract")
def run_extract(ticker: str, session: Session = Depends(get_session)) -> dict:
    """「AI 抽取」：后台用 LLM 整理最新申报（公司画像、风险、小结等），已做过的任务命中缓存跳过。
    AI 未开启时返回 503 + code=ai_not_ready。进度用 GET /{ticker}/updates 查询。"""
    return start_extract(_company(session, ticker))
