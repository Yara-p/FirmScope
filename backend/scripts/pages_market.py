"""Dated public discount-rate inputs, independent of SEC filings."""
import math
from datetime import date

from app.data_sources.rates import DamodaranERPProvider, TreasuryProvider


def market_inputs(previous, offline=False):
    today = date.today()
    market = {key: previous[key] for key in ("treasury", "erp") if key in previous}
    for key, load in [("treasury", TreasuryProvider(offline=offline).ten_year),
                      ("erp", DamodaranERPProvider(offline=offline).latest)]:
        try:
            rate = load()
            if (rate.as_of <= today and math.isfinite(rate.value) and -0.1 < rate.value < 0.5
                    and rate.as_of.isoformat() >= market.get(key, {}).get("asOf", "")):
                market[key] = dict(asOf=rate.as_of.isoformat(), value=rate.value, url=rate.url)
        except Exception as exc:
            print(key, "refresh unavailable", type(exc).__name__)
    return market
