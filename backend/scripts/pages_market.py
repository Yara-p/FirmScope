"""Dated public market inputs. Holdings are historical references, never live quotes."""
import math
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from xml.etree import ElementTree

from app.data_sources.rates import DamodaranERPProvider, TreasuryProvider
from app.data_sources.sec import SecEdgarProvider

FUND = "0000036405"
SERIES = "S000002848"  # Vanguard Morningstar Total Stock Market Index Fund


def issuer_key(name):
    # Preserve legal suffixes, distinguishing words and all class designations.
    name = re.sub(r"\s*/[A-Z]{2}/\s*$", "", name.upper())
    name = re.sub(r"\bCORPORATION\b", "CORP", name)
    name = re.sub(r"\bINCORPORATED\b", "INC", name)
    name = re.sub(r"\bCOMPANY\b", "CO", name)
    return re.sub("[^A-Z0-9]", "", name.replace("&", "AND"))


def match_holdings(xml, entries, today, *, historical=False):
    root = ElementTree.fromstring(xml)
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    info = root.find(".//genInfo")
    if info is None:
        return None
    if historical:
        if info.findtext("regCik") != "0000884394" or info.findtext("seriesId"):
            return None
    elif info.findtext("regCik") != FUND or info.findtext("seriesId") != SERIES:
        return None
    period = date.fromisoformat(info.findtext("repPdDate"))
    if not 0 <= (today - period).days <= (1461 if historical else 160):
        return None
    issuers, classes, holdings = defaultdict(list), defaultdict(list), defaultdict(list)
    for ticker, name, cik, mode in entries:
        classes[cik].append(ticker)
        issuers[issuer_key(name)].append((ticker, cik, mode))
    for row in root.findall(".//invstOrSec"):
        if row.findtext("assetCat") == "EC":
            holdings[issuer_key(row.findtext("name", ""))].append(row)
    prices = {}
    for key, rows in holdings.items():
        if not key or len(rows) != 1 or len(issuers[key]) != 1:
            continue
        (ticker, cik, mode), = issuers[key]
        if mode != 2 or len(classes[cik]) != 1:
            continue
        row = rows[0]
        expected = {"curCd": "USD", "units": "NS", "payoffProfile": "Long", "invCountry": "US",
                    "isRestrictedSec": "N", "fairValLevel": "1"}
        if any(row.findtext(k) != v for k, v in expected.items()):
            continue
        shares = Decimal(row.findtext("balance", "0"))
        value = Decimal(row.findtext("valUSD", "0"))
        if not (shares.is_finite() and value.is_finite() and shares > 0 and value > 0):
            continue
        reference = value / shares
        if Decimal("0.01") <= reference < Decimal("1000000"):
            prices[ticker] = [cik, float(round(reference, 4))]
    return dict(asOf=period.isoformat(), prices=prices)


def fund_prices(entries, previous, today):
    provider = SecEdgarProvider()
    recent = provider.submissions(FUND)["filings"]["recent"]
    checked = 0
    for i, form in enumerate(recent["form"]):
        if form not in ("NPORT-P", "NPORT-P/A"):
            continue
        if previous and recent["reportDate"][i] <= previous["asOf"] and form == "NPORT-P":
            continue
        acc = recent["accessionNumber"][i]
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
            continue
        checked += 1
        if checked > 25:
            break
        url = f'https://www.sec.gov/Archives/edgar/data/{int(FUND)}/{acc.replace("-", "")}/primary_doc.xml'
        xml = provider.client.get_bytes(url, cache_key=f"fund/{acc}.xml", max_age_seconds=None)
        result = match_holdings(xml, entries, today)
        if result and len(result["prices"]) >= 500 and (not previous or result["asOf"] >= previous["asOf"]):
            return dict(result, url=url)
    return previous


def history_inputs(entries, history, today):
    """Historical S&P 500 trust disclosures. The browser matches exact FY dates and issuer IDs."""
    provider = SecEdgarProvider()
    recent = provider.submissions("0000884394")["filings"]["recent"]
    for i, form in enumerate(recent["form"]):
        if form != "NPORT-P":
            continue
        period = recent["reportDate"][i]
        if not period or period in history or not 0 <= (today - date.fromisoformat(period)).days <= 1461:
            continue
        acc = recent["accessionNumber"][i]
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
            continue
        url = f'https://www.sec.gov/Archives/edgar/data/884394/{acc.replace("-", "")}/primary_doc.xml'
        xml = provider.client.get_bytes(url, cache_key=f"fund/{acc}.xml", max_age_seconds=None)
        result = match_holdings(xml, entries, today, historical=True)
        if result and result["asOf"] == period and len(result["prices"]) >= 100:
            history[period] = dict(result, url=url)


def market_inputs(entries, previous, sec=False, offline=False):
    today = date.today()
    market = dict(previous)
    for key, load in [("treasury", TreasuryProvider(offline=offline).ten_year),
                      ("erp", DamodaranERPProvider(offline=offline).latest)]:
        try:
            rate = load()
            if (rate.as_of <= today and math.isfinite(rate.value) and -0.1 < rate.value < 0.5
                    and rate.as_of.isoformat() >= market.get(key, {}).get("asOf", "")):
                market[key] = dict(asOf=rate.as_of.isoformat(), value=rate.value, url=rate.url)
        except Exception as exc:
            print(key, "refresh unavailable", type(exc).__name__)
    fund = market.pop("fund", None)
    if sec and not offline:
        try:
            fund = fund_prices(entries, fund, today)
        except Exception as exc:
            print("N-PORT unavailable", type(exc).__name__)
    if fund and 0 <= (today - date.fromisoformat(fund["asOf"])).days <= 160:
        market["fund"] = fund
    history = {day: row for day, row in market.get("history", {}).items()
               if 0 <= (today - date.fromisoformat(day)).days <= 1461}
    if sec and not offline:
        try:
            history_inputs(entries, history, today)
        except Exception as exc:
            print("Fund price history unavailable", type(exc).__name__)
    market["history"] = history
    print(len(history), "historical portfolios")
    print("Rate dates", [market.get(k, {}).get("asOf") for k in ("treasury", "erp")],
          "historical stock references", len(market.get("fund", {}).get("prices", {})))
    return market
