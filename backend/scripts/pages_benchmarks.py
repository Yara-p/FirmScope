"""Compute selected industry aggregates from the public NYU and Census workbooks."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.pages_catalog import CATALOG, RAW
from app.data_sources.benchmarks import (benchmarks_config, parse_damodaran_members,
    parse_damodaran_xls, parse_qfr, qfr_industry_for_sic, qfr_stat_rows)


def build(year="2026", quarter="2026Q2", previous=None):
    config = benchmarks_config()
    nyu = config["damodaran"]
    root = RAW.parent / "damodaran" / year
    selected = set(("firms market_cap revenue operating_income net_income revenue_cagr_5y net_income_cagr_5y "
                    "expected_revenue_growth_2y avg_company_age gross_margin operating_margin net_margin roe roic "
                    "pe ps pb ev_ebitda ev_ebit ev_sales wacc beta cost_of_debt effective_tax_rate debt_to_capital").split())
    published = parse_damodaran_xls(root / 'margin.xls', nyu['datasets']['margin.xls'], year).published_on
    if not published:
        raise ValueError('Missing industry benchmark publication date')
    year = str(published.year)
    groups = {}
    for name, spec in nyu["datasets"].items():
        for row in parse_damodaran_xls(root / name, spec, year).rows:
            if row.key in selected and row.value is not None:
                groups.setdefault(row.industry, {})[row.key] = float(f"{row.value:.7g}")
    members = parse_damodaran_members(root / nyu["members_file"])
    tickers = {m.ticker: m.industry for m in members if m.ticker and m.industry in groups}
    qfr = config["qfr"]
    latest, parsed = parse_qfr(RAW.parent / "qfr" / quarter / qfr["file_name"], qfr)
    stats = {}
    for row in qfr_stat_rows(parsed):
        if row.period == latest and row.value is not None and row.key in {
                "net_sales_ttm", "revenue_yoy_q", "operating_margin_ttm", "net_margin_ttm",
                "roe_ttm", "interest_coverage_ttm", "current_ratio"}:
            stats.setdefault(row.industry, {})[row.key] = float(f"{row.value:.7g}")
    directory = json.loads((CATALOG / "directory.json").read_bytes())
    # Industry membership applies to the issuer. Never use this fallback for security prices.
    by_issuer = {}
    for ticker, _, cik, mode in directory["entries"]:
        if mode == 2 and ticker in tickers:
            by_issuer.setdefault(cik, set()).add(tickers[ticker])
    mapping = {}
    for ticker, _, cik, mode in directory["entries"]:
        if mode != 2:
            continue
        sic = directory["profiles"][cik].get("sic")
        industry = tickers.get(ticker)
        if not industry and len(by_issuer.get(cik, ())) == 1:
            industry = next(iter(by_issuer[cik]))
        census = (qfr.get("damodaran_overrides") or {}).get(industry) or qfr_industry_for_sic(sic)
        if industry or census in stats:
            mapping[ticker] = [industry, census if census in stats else None]
    output = dict(year=year, quarter=latest, groups=groups, census=stats, mapping=mapping)
    if len(groups) < 50 or not stats or len(mapping) < 1000:
        raise ValueError("Incomplete industry data")
    if previous and (latest < previous["quarter"] or year < previous["year"]):
        raise ValueError("Refusing an older industry publication")
    (CATALOG / "benchmarks.json").write_text(json.dumps(output, allow_nan=False, separators=(",", ":")), encoding="utf8")
    print(len(mapping), "ticker mappings", mapping.get("MSFT"), len(groups), len(stats))


if __name__ == "__main__":
    build(*sys.argv[1:])
