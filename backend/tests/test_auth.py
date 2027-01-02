"""可选口令登录：未设置不影响；设置后 /api 需登录；错误口令限速。"""

import pytest
from pydantic import SecretStr

from app.api import auth
from app.config import get_settings

PW = "test-password-not-real"


@pytest.fixture
def with_password(monkeypatch):
    monkeypatch.setattr(get_settings(), "firmscope_password", SecretStr(PW))
    auth._fails.clear()
    yield
    auth._fails.clear()


def test_disabled_by_default(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/auth/status").json() == {"required": False, "authenticated": True}


def test_private_serve_restricts_pages_and_login_before_password(client, with_password, monkeypatch):
    owner = "owner@invalid.test"
    monkeypatch.setattr(get_settings(), "firmscope_tailscale_login", owner)
    name = "Tailscale-User-Login"
    assert client.get("/").status_code == 403
    assert client.get("/api/auth/status", headers={name: "guest@invalid.test"}).status_code == 403
    assert client.post("/api/auth/login", json={"password": PW}).status_code == 403
    assert client.get("/api/auth/status", headers=[(name, owner), (name, owner)]).status_code == 403
    assert client.get("/api/health", headers={name: owner}).status_code == 401
    assert client.post("/api/auth/login", headers={name: owner}, json={"password": PW}).status_code == 200
    assert client.get("/api/health", headers={name: owner}).status_code == 200
    assert client.get("/api/health").status_code == 403


def test_requires_login_when_enabled(client, with_password):
    assert client.get("/api/health").status_code == 401
    assert client.get("/api/auth/status").json() == {"required": True, "authenticated": False}
    # 未知 /api 路径仍是 404，不被鉴权吞掉信息之外的行为
    assert client.get("/api/nope").status_code == 404


def test_login_sets_httponly_cookie_and_allows_access(client, with_password):
    r = client.post("/api/auth/login", json={"password": PW})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "max-age=2592000" in cookie and "samesite=lax" in cookie
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/auth/status").json()["authenticated"] is True
    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/health").status_code == 401


def test_cookie_secure_behind_https_proxy(client, with_password):
    r = client.post("/api/auth/login", json={"password": PW}, headers={"x-forwarded-proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()


def test_wrong_password_rejected_and_rate_limited(client, with_password):
    for _ in range(auth.MAX_FAILS_PER_SOURCE):
        assert client.post("/api/auth/login", json={"password": "x"}).status_code == 401
    # 达到上限后，连正确口令也暂时被拒
    assert client.post("/api/auth/login", json={"password": PW}).status_code == 429


def test_token_tamper_expiry_and_password_change():
    t = auth.make_token(PW, now=1000.0)
    assert auth.token_valid(PW, t, now=1001.0)
    assert not auth.token_valid(PW, t, now=1000.0 + auth.SESSION_SECONDS + 1)
    assert not auth.token_valid("other", t, now=1001.0)
    exp, sig = t.split(".")
    assert not auth.token_valid(PW, f"{int(exp) + 99999}.{sig}", now=1001.0)
    assert not auth.token_valid(PW, None) and not auth.token_valid(PW, "garbage")
