import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db import get_session, make_engine
from app.main import app
from app.models import Base


@pytest.fixture
def db_session(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as s:
        yield s
    engine.dispose()


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def no_live_embedding(monkeypatch):
    """测试不连接 Ollama：风险条目第二轮语义配对用录制的真实向量。"""
    from app.extraction import deterministic
    from tests.stage3_data import fixture_embedder
    monkeypatch.setattr(deterministic, "risk_embedder", lambda session: fixture_embedder)


@pytest.fixture(autouse=True)
def fixture_prices(monkeypatch):
    """测试不连接 Alpha Vantage：用录制的真实月度股价（tests/fixtures/prices），没有夹具的 ticker 显示暂无数据。"""
    from pathlib import Path

    from app.analysis import valuation
    from app.data_sources.alphavantage import AlphaVantageProvider
    provider = AlphaVantageProvider(cache_dir=Path(__file__).parent / "fixtures" / "prices" / "alphavantage",
                                    offline=True)
    monkeypatch.setattr(valuation, "price_provider", lambda: provider)
    return provider


@pytest.fixture(autouse=True)
def fixture_rates(monkeypatch):
    """测试不连接财政部 / Damodaran：用录制的真实文件（tests/fixtures/rates），离线读取。"""
    from pathlib import Path

    from app.analysis import dcf
    from app.data_sources.rates import DamodaranERPProvider, TreasuryProvider
    d = Path(__file__).parent / "fixtures" / "rates"
    tr, erp = TreasuryProvider(cache_dir=d, offline=True), DamodaranERPProvider(cache_dir=d, offline=True)
    monkeypatch.setattr(dcf, "rate_providers", lambda: (tr, erp))
    return tr, erp


@pytest.fixture(autouse=True)
def fixture_fmp(monkeypatch):
    """测试不连接 FMP：用录制的真实响应（tests/fixtures/fmp，scripts/make_fmp_fixture.py 生成），离线读取。"""
    from pathlib import Path

    from app.analysis import source_checks
    from app.data_sources.fmp import FmpProvider
    provider = FmpProvider(cache_dir=Path(__file__).parent / "fixtures" / "fmp", offline=True)
    monkeypatch.setattr(source_checks, "fmp_provider", lambda: provider)
    return provider


@pytest.fixture(autouse=True)
def no_app_llm_override(monkeypatch):
    """不传 session 的 resolve_route 不读本机真实数据库里用量面板的模型选择。"""
    from app.llm import settings
    monkeypatch.setattr(settings, "load_override_default", lambda: {"model": None, "effort": None})


@pytest.fixture(autouse=True)
def ai_ready(monkeypatch):
    """测试不运行本机 claude auth status：默认当作已用订阅登录；test_ai_access.py 自己覆盖各种状态。"""
    from app.llm import access
    access.clear_cache()
    st = {"ready": True, "mode": "subscription", "reason": None, "reason_text": None, "cli_found": True,
          "cli_path": "claude", "logged_in": True, "auth_method": "claude.ai", "subscription": True,
          "api_key_configured": False, "message": None, "checked_at": 0.0}
    monkeypatch.setattr(access, "ai_status", lambda force=False: dict(st))
    return st
