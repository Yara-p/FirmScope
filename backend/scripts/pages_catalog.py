"""Build compact, public SEC reports. Never read a user's portfolio or local database."""
from __future__ import annotations

import gzip
import json
import os
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.analysis.company_info import FINANCIAL_ROWS, INFO_CARDS, _flag_dict, assemble_statements, display_names
from app.analysis.metrics import compute_all
from app.analysis.red_flags import FySeries, evaluate
from app.data_sources.sec import filing_url, parse_company_facts
from app.models import MetricValue
from app.pipeline.standardize import STATEMENT_FORMS, standardize

RAW = BACKEND / "data/raw/pages"
CATALOG = BACKEND / "data/pages-catalog"
ARCHIVE = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS = "https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip"
CARDS = INFO_CARDS + ["revenue_cagr_3y", "revenue_cagr_5y", "eps_cagr_3y", "gross_profit_yoy",
                      "operating_income_yoy", "ebitda_to_interest", "fcf_to_debt",
                      "shareholder_return_coverage", "equity_multiplier", "goodwill_to_assets",
                      "accounts_receivable_yoy", "inventory_yoy"]
ROWS = FINANCIAL_ROWS + ["share_repurchases", "equity", "cash_and_short_term_investments",
                         "total_assets", "total_liabilities", "current_assets", "current_liabilities",
                         "retained_earnings", "interest_expense", "long_term_debt_fair_value",
                         "revolver_capacity", "revolver_available"] + [
    "debt_principal_maturing_" + suffix for suffix in ("y1", "y2", "y3", "y4", "y5", "after5")]
FORMS = STATEMENT_FORMS | {"20-F", "20-F/A", "40-F", "40-F/A", "6-K", "6-K/A"}


def download():
    import httpx
    from app.config import get_settings

    identity = get_settings().sec_user_agent.strip()
    if not identity:
        raise SystemExit("Set SEC_USER_AGENT before downloading the SEC files.")
    RAW.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers={"User-Agent": identity}, timeout=180, follow_redirects=True) as client:
        for url in (TICKERS, ARCHIVE, SUBMISSIONS):
            path = RAW / url.split("/")[-1]
            temp = path.with_suffix(".part")
            with client.stream("GET", url) as response, temp.open("wb") as dest:
                response.raise_for_status()
                for chunk in response.iter_bytes(1024 * 1024):
                    dest.write(chunk)
            if path.suffix == ".zip" and not zipfile.is_zipfile(temp):
                raise ValueError("Invalid SEC archive")
            if path.suffix == ".json":
                json.loads(temp.read_bytes())
            temp.replace(path)


def report_for(raw: dict, *, extensions=False) -> dict:
    cik = str(raw["cik"]).zfill(10)
    sources = {}
    for taxonomy in raw["facts"].values():
        for concept in taxonomy.values():
            for rows in concept["units"].values():
                for row in rows:
                    acc = row.get("accn")
                    if acc and acc not in sources and row.get("form") in FORMS and row.get("filed"):
                        sources[acc] = dict(accession_number=acc, form=row["form"], filing_date=row["filed"],
                                            url=filing_url(cik, acc))
    if not sources:
        return {}
    recent = sorted(sources.values(), key=lambda item: item["filing_date"], reverse=True)
    report = dict(through=recent[0]["filing_date"], filings=recent[:24])
    if not any(f["form"] in {"10-K", "10-K/A"} for f in recent):
        return report

    # Keep enough history for five FY points, changes, average balances and trailing quarters.
    cutoff = str(int(report["through"][:4]) - 8)
    for taxonomy in raw["facts"].values():
        for concept in taxonomy.values():
            for unit, rows in concept["units"].items():
                concept["units"][unit] = [r for r in rows if r.get("end", "") >= cutoff
                                           and r.get("form") in STATEMENT_FORMS]
    concepts = None
    if extensions:
        from scripts.pages_extensions import add_extensions
        annual_filing = next((f for f in recent if f["form"] == "10-K"), None)
        try:
            concepts = add_extensions(raw, annual_filing)
        except Exception as exc:
            print("Optional issuer tags unavailable", cik, type(exc).__name__)
    std = standardize(parse_company_facts(raw), concepts=concepts)
    if not std.values.get("revenue"):
        return report
    annual, trailing = [], []
    for result in compute_all(std):
        slot = result.slot
        if slot.period_type == "Q":
            continue
        row = MetricValue(metric_id=result.metric_id, fiscal_year=slot.fiscal_year, fiscal_period=slot.fiscal_period,
                          period_end=result.period_end, value=result.value, inputs=result.inputs,
                          unavailable_reason=result.unavailable_reason)
        (annual if slot.period_type == "FY" else trailing).append(row)
    series = FySeries.from_rows(annual)
    fy = series.latest_year()
    if fy is None:
        return report
    cards, table = assemble_statements(fy, annual, trailing, card_ids=CARDS, row_ids=ROWS)
    flags = [_flag_dict(flag) for flag in evaluate(series, fy, text_results=[])]
    report.update(latest_fiscal_year=fy, cards=cards, financials=table, red_flags=flags,
                  names=display_names(), sources=sources)
    return report


def initialize():
    global archive
    archive = zipfile.ZipFile(RAW / "companyfacts.zip")


def render(cik: str):
    key = f"CIK{cik}.json"
    if key not in archive.NameToInfo:
        return 0, ""
    raw = json.loads(archive.read(key))
    # Some members are empty placeholders without issuer identifiers.
    if not raw.get("cik") or not raw.get("facts"):
        return 0, ""
    if int(raw["cik"]) != int(cik):
        raise ValueError(f"Wrong issuer in {key}")
    data = report_for(raw, extensions=True)
    if not data:
        return 0, ""
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    (CATALOG / "reports" / f"{cik}.bin").write_bytes(gzip.compress(payload, compresslevel=6, mtime=0))
    return (2 if data.get("cards") else 1), data["through"]


def generate():
    (CATALOG / "reports").mkdir(parents=True, exist_ok=True)
    records = json.loads((RAW / "company_tickers.json").read_bytes()).values()
    entries = [(row["ticker"], row["title"], str(row["cik_str"]).zfill(10)) for row in records]
    ciks = list(dict.fromkeys(row[2] for row in entries))
    coverage = {}
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 1), initializer=initialize) as pool:
        for i, (cik, result) in enumerate(zip(ciks, pool.map(render, ciks, chunksize=8)), 1):
            coverage[cik] = result
            if i % 500 == 0:
                print(i, "of", len(ciks), flush=True)
    rows = [[ticker, name, cik, coverage[cik][0]] for ticker, name, cik in entries]
    count = sum(mode == 2 for mode, _ in coverage.values())
    if count < 1000 or len(entries) < 5000:
        raise ValueError("SEC coverage appears incomplete. Keep the previous site.")
    catalog = dict(entries=rows, reports=count, through=max(date for _, date in coverage.values()))
    (CATALOG / "directory.json").write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    print(len(entries), "symbols,", count, "reports through", catalog["through"])


if __name__ == "__main__":
    if "--download" in sys.argv:
        download()
    generate()
