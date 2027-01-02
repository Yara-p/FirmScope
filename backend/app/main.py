import logging
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings

from app.api.auth import require_auth, router as auth_router
from app.api.chat import router as chat_router
from app.api.company import router as company_router
from app.api.credit import router as credit_router
from app.api.health import router as health_router
from app.api.industry import router as industry_router
from app.api.llm import router as llm_router
from app.api.notes import router as notes_router
from app.api.updates import router as updates_router
from app.api.valuation import router as valuation_router

from app.data_sources.base import DataUnavailable  # noqa: E402
from app.llm.access import LLMNotReady  # noqa: E402

app = FastAPI(title="FirmScope", version="0.0.1")
log = logging.getLogger("firmscope")


class PrivateServe:
    """Restrict the whole site to one Tailscale Serve identity, in addition to app login.

    Serve replaces incoming identity headers. Never expose this listener off loopback.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"}:
            owner = get_settings().firmscope_tailscale_login
            if owner:
                logins = Headers(scope=scope).getlist("tailscale-user-login")
                if not owner.strip() or logins != [owner.strip()]:
                    if scope["type"] == "websocket":
                        await send({"type": "websocket.close", "code": 1008})
                    else:
                        response = JSONResponse({"detail": "Private FirmScope instance"}, status_code=403,
                                                headers={"Cache-Control": "no-store"})
                        await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


app.add_middleware(PrivateServe)


# 阶段 8 错误兜底：统一返回 {detail, retryable}，前端显示中文原因 + 重试按钮，不显示堆栈
@app.exception_handler(DataUnavailable)
async def data_unavailable_handler(request: Request, exc: DataUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": exc.reason, "retryable": True,
                                                  "provider": getattr(exc, "provider", None)})


@app.exception_handler(LLMNotReady)
async def ai_not_ready_handler(request: Request, exc: LLMNotReady) -> JSONResponse:
    """AI 功能未开启（未登录 Claude 且没有 API key）：前端据 code 弹出登录引导。"""
    return JSONResponse(status_code=503, content={"detail": str(exc), "retryable": False, "code": exc.code})


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    log.exception("未处理的错误：%s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"后端出错（{type(exc).__name__}）：{str(exc)[:200]}",
                                                  "retryable": True})

# 前端通过 Vite 代理访问 /api，不需要 CORS
app.include_router(auth_router, prefix="/api")  # 登录接口本身不需要鉴权
_AUTH = [Depends(require_auth)]  # 设置 FIRMSCOPE_PASSWORD 后，下面所有 /api 路由都要先登录
app.include_router(health_router, prefix="/api", dependencies=_AUTH)
app.include_router(company_router, prefix="/api", dependencies=_AUTH)
app.include_router(llm_router, prefix="/api", dependencies=_AUTH)
app.include_router(chat_router, prefix="/api", dependencies=_AUTH)
app.include_router(notes_router, prefix="/api", dependencies=_AUTH)
app.include_router(industry_router, prefix="/api", dependencies=_AUTH)
app.include_router(updates_router, prefix="/api", dependencies=_AUTH)
app.include_router(valuation_router, prefix="/api", dependencies=_AUTH)
app.include_router(credit_router, prefix="/api", dependencies=_AUTH)


# 本机自用部署：若已构建前端（frontend/dist），由同一进程托管；未构建则跳过（开发时用 Vite）
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def mount_frontend(application: FastAPI, dist: Path) -> bool:
    """未匹配任何路由的非 /api GET：先找 dist 里的静态文件，否则回退 index.html。
    用 404 处理器实现，与路由注册顺序无关；/api 的 404 仍返回 JSON。"""
    index = dist / "index.html"
    if not index.is_file():
        return False
    root = dist.resolve()

    @application.exception_handler(StarletteHTTPException)
    async def spa_or_http_error(request: Request, exc: StarletteHTTPException):
        path = request.url.path.lstrip("/")
        if exc.status_code == 404 and request.method in ("GET", "HEAD") and not (path == "api" or path.startswith("api/")):
            target = (root / path).resolve()
            if path and target.is_file() and root in target.parents:
                return FileResponse(target)
            return FileResponse(index)
        return await http_exception_handler(request, exc)

    return True


mount_frontend(app, FRONTEND_DIST)
