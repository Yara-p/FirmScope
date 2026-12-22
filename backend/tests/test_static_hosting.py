"""本机部署：同一进程托管前端 dist；/api 不被回退吞掉。"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.health import router as health_router
from app.main import app, mount_frontend


def _app_with_dist(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html><body>FirmScope-index</body></html>", encoding="utf-8")
    (tmp_path / "assets" / "a.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "manifest.webmanifest").write_text("{}", encoding="utf-8")
    a = FastAPI()
    a.include_router(health_router, prefix="/api")
    assert mount_frontend(a, tmp_path)
    return TestClient(a)


def test_health_and_index_served(tmp_path):
    c = _app_with_dist(tmp_path)
    assert c.get("/api/health").status_code == 200
    r = c.get("/")
    assert r.status_code == 200 and "FirmScope-index" in r.text
    assert c.get("/assets/a.js").text == "console.log(1)"


def test_spa_fallback_for_client_routes(tmp_path):
    c = _app_with_dist(tmp_path)
    r = c.get("/company/MSFT/overview")
    assert r.status_code == 200 and "FirmScope-index" in r.text


def test_unknown_api_is_404_json_not_index(tmp_path):
    c = _app_with_dist(tmp_path)
    for path in ("/api/nope", "/api/company/x/nope", "/api"):
        r = c.get(path)
        assert r.status_code == 404
        assert r.json()["detail"] == "Not Found"


def test_path_traversal_does_not_leak(tmp_path):
    c = _app_with_dist(tmp_path)
    r = c.get("/..%2f..%2fetc%2fpasswd")
    assert "FirmScope-index" in r.text or r.status_code == 404


def test_missing_dist_skips_mount(tmp_path):
    assert mount_frontend(FastAPI(), tmp_path / "nope") is False


def test_real_app_unknown_api_404():
    r = TestClient(app).get("/api/definitely-not-a-route")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")
