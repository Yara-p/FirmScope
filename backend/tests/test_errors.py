"""阶段 8 错误兜底：后端统一返回 {detail, retryable}，不把堆栈给前端。"""

from fastapi.testclient import TestClient

from app.data_sources.base import DataUnavailable
from app.main import app


def _boom_unavailable():
    raise DataUnavailable("FMP 今日免费额度（250 次）已用完，明天再试", provider="fmp")


def _boom():
    raise ValueError("bad input")


app.add_api_route("/api/__test__/unavailable", _boom_unavailable)
app.add_api_route("/api/__test__/boom", _boom)


def test_data_unavailable_is_503_with_reason():
    r = TestClient(app).get("/api/__test__/unavailable")
    assert r.status_code == 503
    assert r.json() == {"detail": "FMP 今日免费额度（250 次）已用完，明天再试", "retryable": True, "provider": "fmp"}


def test_unhandled_error_is_500_with_short_message():
    r = TestClient(app, raise_server_exceptions=False).get("/api/__test__/boom")
    assert r.status_code == 500
    body = r.json()
    assert body["retryable"] is True and "ValueError" in body["detail"] and "Traceback" not in body["detail"]


def test_http_exception_keeps_detail(client):
    r = client.get("/api/company/ZZZZ/checks")
    assert r.status_code == 404 and "尚未入库" in r.json()["detail"]
