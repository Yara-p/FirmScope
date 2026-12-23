"""The static site must be reproducible without a personal database or providers."""
import json

import pytest

from scripts.build_pages import TICKERS, snapshot
from scripts.pages_catalog import report_for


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
    assert data["filings"][0]["filing_date"] == data["through"]
    assert len(data["filings"]) <= 24
    json.dumps(data, allow_nan=False)


def test_directory_only_without_periodic_filings():
    assert report_for({"cik": 1, "facts": {}}) == {}


def test_non_us_gaap_filer_keeps_edgar_links_without_placeholder_metrics():
    rows = [{"form": "20-F", "filed": "2025-03-01", "accn": "0000000001-25-000001"}]
    report = report_for({"cik": 1, "facts": {"ifrs-full": {"Revenue": {"units": {"EUR": rows}}}}})
    assert report["filings"][0]["form"] == "20-F"
    assert "cards" not in report
