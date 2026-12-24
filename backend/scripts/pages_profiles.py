"""Join public issuer classifications, annual comparisons and selected recent EDGAR filings."""
import gzip
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.pages_catalog import CATALOG, RAW, filing_url, FORMS

PEERS = ["revenue", "revenue_yoy", "gross_margin", "operating_margin", "net_margin", "fcf_margin",
         "roe", "roic", "net_debt_to_ebitda", "current_ratio", "interest_coverage", "free_cash_flow"]


def enrich(cik, issuer, data):
    address = (issuer.get("addresses") or {}).get("business") or {}
    profile = dict(sic=issuer.get("sic"), industry=issuer.get("sicDescription"),
                   exchange=", ".join(dict.fromkeys(x for x in issuer.get("exchanges", []) if x)),
                   location=", ".join(filter(None, [address.get("city"), address.get("stateOrCountryDescription")
                                                       or address.get("stateOrCountry")])),
                   end=issuer.get("fiscalYearEnd"))
    if data.get("cards"):
        values = {c["metric_id"]: c["current"]["value"] for c in data["cards"]}
        values.update({r["metric_id"]: r["cells"][-1]["value"] for r in data["financials"]["rows"]})
        profile.update(fy=data["latest_fiscal_year"],
                       values=[float(f"{values[m]:.7g}") if values.get(m) is not None else None for m in PEERS])
    recent = issuer.get("filings", {}).get("recent", {})
    files = {f["accession_number"]: f for f in data.get("filings", []) if f["form"] in FORMS}
    counts = {}
    for i, form in enumerate(recent.get("form", [])):
        kind = form
        if kind not in FORMS or counts.get(kind, 0) >= (12 if kind == "10-Q" else 5):
            continue
        acc = recent["accessionNumber"][i]
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
            continue
        counts[kind] = counts.get(kind, 0) + 1
        item = dict(accession_number=acc, form=form, filing_date=recent["filingDate"][i], url=filing_url(cik, acc))
        doc = recent["primaryDocument"][i]
        if doc and re.fullmatch(r"[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*\.(htm|html|txt|pdf)", doc, re.I):
            item["document"] = filing_url(cik, acc, doc)
        files[acc] = item
    if files:
        ordered = sorted(files.values(), key=lambda f: f["filing_date"], reverse=True)
        data.update(filings=ordered, through=ordered[0]["filing_date"])
    else:
        data.clear()
    return profile


def generate():
    path = CATALOG / "directory.json"
    catalog = json.loads(path.read_bytes())
    profiles, dates = {}, []
    with zipfile.ZipFile(RAW / "submissions.zip") as archive:
        for entry in catalog["entries"]:
            cik = entry[2]
            if cik in profiles:
                continue
            member = f"CIK{cik}.json"
            issuer = json.loads(archive.read(member)) if member in archive.NameToInfo else {}
            if issuer and int(issuer["cik"]) != int(cik):
                raise ValueError(f"Wrong issuer in {member}")
            report = CATALOG / "reports" / f"{cik}.bin"
            data = json.loads(gzip.decompress(report.read_bytes())) if entry[3] else {}
            profiles[cik] = enrich(cik, issuer, data)
            if data:
                dates.append(data["through"])
                content = json.dumps(data, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()
                report.write_bytes(gzip.compress(content, compresslevel=6, mtime=0))
                profiles[cik]["coverage"] = 2 if data.get("cards") else 1
    for entry in catalog["entries"]:
        entry[3] = profiles[entry[2]].get("coverage", 0)
    count = sum(bool(p.get("sic")) for p in profiles.values())
    if count < 1000:
        raise ValueError("Missing SEC profiles")
    catalog.update(profiles=profiles, peerKeys=PEERS, through=max(dates))
    path.write_text(json.dumps(catalog, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    print(len(profiles), "issuers,", count, "with SIC,", len(dates), "with filings through", max(dates))


if __name__ == "__main__":
    generate()
