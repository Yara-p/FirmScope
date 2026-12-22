"""可选单用户口令登录（SPEC §13）。

设置 FIRMSCOPE_PASSWORD（backend/.env）后启用：登录成功下发签名的 HttpOnly Cookie（30 天），
所有 /api 路由（除 /api/auth/*）校验该 Cookie；未设置则不启用，行为与之前一致。
失败登录按来源限速。令牌用口令派生的密钥做 HMAC 签名，改口令即让所有已登录会话失效。"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from app.config import get_settings

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "firmscope_session"
SESSION_SECONDS = 30 * 24 * 3600
MAX_FAILS_PER_SOURCE = 5
MAX_FAILS_GLOBAL = 50
LOCK_SECONDS = 15 * 60

_fails: dict[str, list[float]] = {}  # 来源 → 最近失败时间戳


def _password() -> str | None:
    pw = get_settings().firmscope_password
    value = pw.get_secret_value() if pw else ""
    return value or None


def _key(password: str) -> bytes:
    return hashlib.sha256(b"firmscope-session-v1|" + password.encode("utf-8")).digest()


def make_token(password: str, now: float | None = None) -> str:
    exp = str(int((now if now is not None else time.time()) + SESSION_SECONDS))
    sig = hmac.new(_key(password), exp.encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def token_valid(password: str, token: str | None, now: float | None = None) -> bool:
    if not token or "." not in token:
        return False
    exp, sig = token.split(".", 1)
    good = hmac.new(_key(password), exp.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, good):
        return False
    try:
        return float(exp) > (now if now is not None else time.time())
    except ValueError:
        return False


def require_auth(request: Request) -> None:
    """FastAPI 依赖：未启用口令则放行；启用后要求有效 Cookie，否则 401。"""
    pw = _password()
    if pw is None:
        return
    if not token_valid(pw, request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401, detail="请先登录")


def _source(request: Request) -> str:
    # 经 Tailscale Funnel 转发时真实来源在 X-Forwarded-For
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _recent(src: str, now: float) -> int:
    lst = [t for t in _fails.get(src, []) if now - t < LOCK_SECONDS]
    _fails[src] = lst
    return len(lst)


def _locked(src: str, now: float) -> bool:
    if _recent(src, now) >= MAX_FAILS_PER_SOURCE:
        return True
    return sum(_recent(k, now) for k in list(_fails)) >= MAX_FAILS_GLOBAL


class LoginBody(BaseModel):
    password: str


@router.get("/status")
def status(request: Request) -> dict:
    pw = _password()
    return {"required": pw is not None,
            "authenticated": pw is None or token_valid(pw, request.cookies.get(COOKIE))}


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response) -> dict:
    pw = _password()
    if pw is None:
        return {"required": False, "authenticated": True}
    now = time.time()
    src = _source(request)
    if _locked(src, now):
        raise HTTPException(status_code=429, detail="尝试次数过多，请 15 分钟后再试")
    if not secrets.compare_digest(body.password.encode("utf-8"), pw.encode("utf-8")):
        _fails.setdefault(src, []).append(now)
        raise HTTPException(status_code=401, detail="口令不正确")
    _fails.pop(src, None)
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, make_token(pw, now), max_age=SESSION_SECONDS, httponly=True,
                        samesite="lax", secure=https, path="/")
    return {"required": True, "authenticated": True}


@router.post("/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}
