from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session

router = APIRouter(tags=["system"])


@router.get("/health")
def health(session: Session = Depends(get_session)) -> dict:
    """只返回“是否已配置”，绝不返回密钥本身。"""
    settings = get_settings()
    try:
        session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database": db_ok,
        "configured": {
            "sec_user_agent": bool(settings.sec_user_agent.strip()),
            "anthropic_api_key": settings.anthropic_api_key is not None,
            "fmp_api_key": settings.fmp_api_key is not None,
        },
    }
