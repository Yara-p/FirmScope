"""The static site must be reproducible without a personal database or providers."""
import json

import pytest

from scripts.build_pages import TICKERS, snapshot


@pytest.mark.parametrize("ticker", TICKERS)
def test_snapshot_uses_public_inputs_only(ticker, monkeypatch):
    from app.analysis import company_info

    def unexpected(*args, **kwargs):
        pytest.fail("A public report tried to use an external provider")

    monkeypatch.setattr(company_info, "_valuation_cards", unexpected)
    monkeypatch.setattr(company_info, "_check_index", unexpected)
    data = snapshot(ticker)
    assert data["company"]["ticker"] == ticker
    assert data["financials"]["years"][-1] == data["latest_fiscal_year"]
    assert all(card["period_type"] == "FY" for card in data["cards"])
    assert data["red_flags"] and all(f["source"] == "sec_xbrl" for f in data["red_flags"])
    assert all(s["url"].startswith("https://www.sec.gov/Archives/") for s in data["sources"].values())
    json.dumps(data, allow_nan=False)
