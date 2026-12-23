"""Extract additional public 10-K facts in an isolated, temporary database."""
import gzip
import json
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.pages_catalog import CATALOG
from app.models import Company, Filing, Segment
from app.pipeline import debt, xbrl_segments as xs
from app.pipeline.filing_text import fetch_html, parse_sections
from app.extraction.deterministic import store_segments
from app.analysis.research import _segments
from app.analysis.risk_factors import split_risks

FEATURED = """MSFT AAPL NVDA CHTR TSLA GOOGL AMZN META AMD NFLX AVGO COST WMT
ORCL INTC ADBE CRM QCOM TXN MU IBM CSCO PLTR NOW PANW CRWD SNOW UBER ABNB
DIS NKE SBUX MCD KO PEP PG HD TGT LOW LULU CMG BKNG MAR WBD CMCSA T VZ TMUS
XOM CVX COP CAT DE F GM BA LMT GE HON RTX UNP UPS FDX WM LIN NEE
JNJ LLY PFE MRK ABBV AMGN GILD ISRG UNH CVS V MA PYPL AXP JPM BRK-B""".split()


def extract(ticker, cik, name, report):
    latest = next((f for f in report["filings"] if f["form"] == "10-K" and f.get("document")), None)
    if not latest:
        return None
    acc = latest["accession_number"]
    raw, sources = xs.fetch_xbrl_files(cik, acc)
    if not raw:
        return None
    inst = xs.parse_instance(raw)
    if int(inst.dei["EntityCentralIndexKey"]) != int(cik):
        raise ValueError("Issuer mismatch")
    end = date.fromisoformat(inst.dei["DocumentPeriodEndDate"])
    data = {"end": str(end), "url": latest["document"], "accession": acc}
    engine = create_engine("sqlite://")
    Company.metadata.create_all(engine, tables=[Company.__table__, Filing.__table__, Segment.__table__])
    with Session(engine, expire_on_commit=False) as s:
        issuer = Company(cik=cik, ticker=ticker, name=name)
        s.add(issuer)
        s.flush()
        filing = Filing(company_id=issuer.id, accession_number=acc, form="10-K",
                        filing_date=date.fromisoformat(latest["filing_date"]), report_date=end,
                        fiscal_year=report["latest_fiscal_year"], fiscal_period="FY", url=latest["document"])
        s.add(filing)
        s.flush()
        if store_segments(s, issuer, filing):
            data["segments"] = _segments(s, issuer, filing)
        reference = next((r["cells"][-1]["value"] for r in report["financials"]["rows"]
                          if r["metric_id"] == "total_debt" and r["cells"][-1]["period_end"] == str(end)), None)
        dl = debt.build_list(issuer, filing, reference)
        if dl:
            data["debtSource"] = dl.source
            data["instruments"] = [{k: getattr(b, k) for k in (
                "name", "principal", "coupon", "coupon_max", "maturity_year", "maturity_year_max",
                "maturity_date", "currency", "rate_type", "is_loan")} for b in dl.rows if b.principal]
        labels = {}
        for src in sources:
            labels.update(xs.parse_labels(src))
        data["ratings"] = debt.parse_instance_ratings(raw, labels)
        try:
            sections = parse_sections(fetch_html(filing), "10-K")
            risk = next((x for x in sections if x.item == "1A"), None)
            if risk:
                data["risks"] = [r.heading for r in split_risks(risk.paragraphs) if len(r.heading)<300]
        except Exception as exc:
            print(ticker, "risk headings unavailable", type(exc).__name__, flush=True)
    engine.dispose()
    return data


def generate(tickers):
    directory = json.loads((CATALOG / "directory.json").read_bytes())
    dest = CATALOG / "details.json"
    details = json.loads(dest.read_bytes()) if dest.exists() else {}
    by_ticker = {e[0]: e for e in directory["entries"]}
    for ticker in tickers:
        if ticker not in by_ticker or by_ticker[ticker][3] != 2:
            continue
        _, name, cik, _ = by_ticker[ticker]
        report = json.loads(gzip.decompress((CATALOG / "reports" / (cik + ".bin")).read_bytes()))
        current = next((f for f in report["filings"] if f["form"] == "10-K"), None)
        if current and cik in details and current["accession_number"] == details[cik]["accession"]:
            continue
        try:
            item = extract(ticker, cik, name, report)
            if item:
                details[cik] = item
                temp = dest.with_suffix(".tmp")
                temp.write_text(json.dumps(details, default=str, allow_nan=False, separators=(",", ":")), encoding="utf8")
                temp.replace(dest)
                print(ticker, "segments" in item, len(item.get("instruments", [])), len(item.get("risks", [])), flush=True)
        except Exception as exc:
            print(ticker, "unavailable", type(exc).__name__, flush=True)
            if ticker == "MSFT" and not details:
                raise
    print(len(details), "public 10-K reports")


if __name__ == "__main__":
    generate(sys.argv[1:] or FEATURED)
