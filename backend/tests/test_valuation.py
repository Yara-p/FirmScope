"""估值 / 风险指标：真实 SEC 夹具 + 录制的 Alpha Vantage 真实月度股价（tests/fixtures/prices）。"""

import json
import math
from pathlib import Path

import httpx
import pytest

from app.analysis.benchmarks import company_value
from app.analysis.valuation import VALUATION_METRICS, compute_valuation, shares_outstanding
from app.data_sources.alphavantage import AlphaVantageProvider, parse_monthly
from app.data_sources.base import DataUnavailable
from tests.test_company_info import _add

PRICES = Path(__file__).parent / "fixtures" / "prices" / "alphavantage" / "monthly_adjusted"


def _series(ticker):
    from datetime import UTC, datetime
    return parse_monthly(json.loads((PRICES / f"{ticker}.json").read_text(encoding="utf-8")), ticker, datetime.now(UTC))


@pytest.fixture
def msft(db_session):
    return _add(db_session, "MSFT")


def test_parse_monthly_sorted_and_latest():
    s = _series("MSFT")
    assert [b.day for b in s.bars] == sorted(b.day for b in s.bars)
    assert s.latest.day == s.last_refreshed
    assert "apikey" not in s.url


def test_market_cap_and_multiples_follow_formula(db_session, msft):
    v = compute_valuation(db_session, msft)
    s = _series("MSFT")
    sh = shares_outstanding(db_session, msft)
    m = v["metrics"]
    assert v["price"]["close"] == s.latest.close and v["price"]["source"] == "Alpha Vantage"
    assert math.isclose(m["market_cap"]["value"], s.latest.close * sh["value"])
    mcap = m["market_cap"]["value"]
    ni, rev, eb = (company_value(db_session, msft, k) for k in ("net_income", "revenue", "ebitda"))
    nd = company_value(db_session, msft, "net_debt")
    assert math.isclose(m["pe"]["value"], mcap / ni["value"])
    assert math.isclose(m["ps"]["value"], mcap / rev["value"])
    assert math.isclose(m["ev_ebitda"]["value"], (mcap + nd["value"]) / eb["value"])
    for mid in VALUATION_METRICS:
        r = m[mid]
        assert (r["value"] is None) != (r["unavailable_reason"] is None), mid
    # 出处：股数来自申报封面，带 SEC 链接
    assert m["market_cap"]["inputs"]["shares_outstanding"]["url"].startswith("https://www.sec.gov/Archives/edgar/data/")


def test_volatility_uses_completed_months(db_session, msft):
    s = _series("MSFT")
    v = compute_valuation(db_session, msft)["metrics"]["volatility"]
    bars = s.bars[:-1][-61:]
    rets = [b.adjusted_close / a.adjusted_close - 1 for a, b in zip(bars, bars[1:])]
    mean = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)) * math.sqrt(12)
    assert math.isclose(v["value"], sd) and v["inputs"]["months"] == 60


def test_no_price_shows_reason(db_session):
    c = _add(db_session, "JPM", with_metrics=False)  # 夹具里没有 JPM 股价
    v = compute_valuation(db_session, c)
    assert v["price"] is None and v["unavailable_reason"]
    assert all(m["value"] is None and m["unavailable_reason"] for m in v["metrics"].values())


def test_rate_limit_not_cached_and_key_hidden(tmp_path):
    def handler(request):
        return httpx.Response(200, json={"Information": "standard API rate limit is 25 requests per day. key SECRETKEY"})
    p = AlphaVantageProvider(cache_dir=tmp_path, api_key="SECRETKEY", transport=httpx.MockTransport(handler))
    with pytest.raises(DataUnavailable) as e:
        p.monthly("MSFT")
    assert "SECRETKEY" not in e.value.reason and "25" in e.value.reason
    assert not list(tmp_path.rglob("*.json"))


def test_stale_cache_used_when_refresh_fails(tmp_path):
    dest = tmp_path / "monthly_adjusted"
    dest.mkdir()
    (dest / "MSFT.json").write_bytes((PRICES / "MSFT.json").read_bytes())
    p = AlphaVantageProvider(cache_dir=tmp_path, api_key="k", ttl_seconds=0,
                             transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    s = p.monthly("MSFT")
    assert s.stale and s.latest.close == _series("MSFT").latest.close


def test_missing_key(tmp_path, monkeypatch):
    p = AlphaVantageProvider(cache_dir=tmp_path, api_key="")
    with pytest.raises(DataUnavailable, match="ALPHAVANTAGE_API_KEY"):
        p.monthly("MSFT")
