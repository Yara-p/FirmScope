"""Refresh the published financial data on a clean runner, preserving the existing website."""
from __future__ import annotations

import argparse
import gzip
import json
import re
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_pages, pages_benchmarks, pages_catalog, pages_details, pages_profiles
from scripts.pages_catalog import CATALOG, report_for
from scripts.pages_market import market_inputs
from app.config import get_settings
from app.data_sources.sec import get_sec_client, SecEdgarProvider
from app.pipeline.benchmarks import download


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf8")


def ciks(directory):
    return {cik for _, _, cik, mode in directory["entries"] if mode}


def restore(site, directory):
    # Use previously published public values only. Do not open a desktop SQLite database.
    (CATALOG / "reports").mkdir(parents=True)
    details = {}
    for cik in sorted(ciks(directory)):
        if not re.fullmatch("[0-9]{10}", cik):
            raise ValueError("Invalid issuer identifier")
        filename = f"{cik}.bin"
        source = site / "reports" / filename
        target = CATALOG / "reports" / filename
        payload = gzip.decompress(source.read_bytes())
        if b'"detail":' in payload:
            report = json.loads(payload)
            if "detail" in report:
                details[cik] = report.pop("detail")
                store_report(target, report)
                continue
        shutil.copyfile(source, target)
    write(CATALOG / "details.json", details)
    write(CATALOG / "directory.json", directory)


def store_report(path, report):
    raw = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    path.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))


def check_coverage(old, new):
    if (new["through"] < old["through"] or new["reports"] < old["reports"] * .98
            or len(ciks(new)) < len(ciks(old)) * .98 or len(new["entries"]) < len(old["entries"]) * .98):
        raise ValueError("Incomplete or older SEC snapshot. Retaining the published site.")


def recent_issuers(directory):
    """Prioritize restatements and new statements in the latest daily EDGAR indexes."""
    client = get_sec_client()
    known = ciks(directory)
    found = {}
    for delta in range(1, 5):
        day = date.today() - timedelta(days=delta)
        if day.weekday() >= 5:
            continue
        prefix = f"{day.year}/QTR{(day.month-1)//3+1}"
        name = f"master.{day:%Y%m%d}.idx"
        url = f"https://www.sec.gov/Archives/edgar/daily-index/{prefix}/{name}"
        try:
            data = client.get_bytes(url, cache_key=f"daily/{name}", max_age_seconds=86400)
        except Exception as exc:
            print("Daily index unavailable", day, type(exc).__name__)
            continue
        for line in data.decode("latin1").splitlines():
            parts = line.split("|")
            if len(parts) != 5 or parts[2].removesuffix("/A") not in ("10-K", "10-Q", "20-F", "40-F"):
                continue
            cik = parts[0].zfill(10)
            if cik in known:
                found.setdefault(cik, None)
    return list(found)


def update_issuer(directory, cik):
    provider = SecEdgarProvider()
    info = provider.submissions(cik)
    raw = provider.client.get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                                   cache_key=f"companyfacts/CIK{cik}.json", max_age_seconds=3600)
    if int(raw["cik"]) != int(cik) or int(info["cik"]) != int(cik):
        raise ValueError("Mismatched issuer")
    path = CATALOG / "reports" / (cik + ".bin")
    old = json.loads(gzip.decompress(path.read_bytes()))
    report = report_for(raw, extensions=True)
    profile = pages_profiles.enrich(cik, info, report)
    if (not report.get("filings") or report["through"] < old["through"] or
            report.get("latest_fiscal_year", 0) < old.get("latest_fiscal_year", 0)):
        return False
    profile["coverage"] = 2 if report.get("cards") else 1
    store_report(path, report)
    directory["profiles"][cik] = profile
    directory["through"] = max(directory["through"], report["through"])
    return True


def daily(directory, limit):
    recent = recent_issuers(directory)
    featured = [cik for ticker, _, cik, mode in directory["entries"] if mode and ticker in pages_details.FEATURED]
    changed = 0
    targets = list(dict.fromkeys(recent + featured))[:limit]
    for cik in targets:
        try:
            changed += update_issuer(directory, cik)
        except Exception as exc:
            print("Kept prior report", cik, type(exc).__name__)
    print("SEC issuer updates", changed, "of", len(targets))
    if targets and not changed:
        print("::warning::SEC issuer requests unavailable. Kept prior reports.")
    for entry in directory["entries"]:
        entry[3] = directory["profiles"][entry[2]].get("coverage", 0)
    directory["reports"] = len({e[2] for e in directory["entries"] if e[3] == 2})
    write(CATALOG / "directory.json", directory)


def expand(directory, limit):
    details = json.loads((CATALOG / "details.json").read_bytes())
    # Refresh outdated details first. Rotate the backlog so an unsupported filing cannot block later issuers.
    pending, outdated, seen = [], [], set()
    for ticker, _, cik, mode in directory["entries"]:
        if mode != 2 or cik in seen:
            continue
        seen.add(cik)
        report = json.loads(gzip.decompress((CATALOG / "reports" / f"{cik}.bin").read_bytes()))
        annual = next((row for row in report["filings"] if row["form"] == "10-K"), None)
        if not annual or not annual.get("document"):
            continue
        if cik not in details:
            pending.append(ticker)
        elif annual["accession_number"] != details[cik]["accession"]:
            outdated.append(ticker)
    offset = (date.today().toordinal() * 37) % max(len(pending), 1)
    pages_details.generate((outdated + pending[offset:] + pending[:offset])[:limit])


def refresh(site, mode):
    if CATALOG.exists() or build_pages.OUT.exists():
        raise SystemExit("Run from a clean checkout to protect local reports and builds.")
    directory = json.loads((site / "directory.json").read_bytes())
    old_market = directory.pop("market", {})
    old_benchmarks = directory.pop("benchmarks")
    restore(site, directory)
    write(CATALOG / "benchmarks.json", old_benchmarks)
    sec = bool(get_settings().sec_user_agent.strip())
    if not sec:
        print("::warning::No SEC contact configured. Keeping published filing data.")
    elif mode == "weekly":
        pages_catalog.download()
        pages_catalog.generate()
        pages_profiles.generate()
    else:
        daily(directory, 3 if mode == "quick" else 120)
    updated = json.loads((CATALOG / "directory.json").read_bytes())
    check_coverage(json.loads((site / "directory.json").read_bytes()), updated)
    if mode == "weekly":
        try:
            download("damodaran", "current")
            download("qfr", "current")
            pages_benchmarks.build("current", "current", previous=old_benchmarks)
        except Exception as exc:
            print("::warning::Kept prior benchmarks", type(exc).__name__)
    market = market_inputs(updated["entries"], old_market, sec=sec)
    write(CATALOG / "market.json", market)
    if sec:
        expand(updated, 3 if mode == "quick" else 45)
    output = build_pages.OUT
    shutil.copytree(site, output, ignore=shutil.ignore_patterns(".git", "reports", "directory.json"))
    build_pages.write_worker(build_pages.copy_reports(True))
    if sum(p.stat().st_size for p in output.rglob("*") if p.is_file()) > 950_000_000:
        raise ValueError("Site too large to publish")
    print("Checked", updated["reports"], "reports through", updated["through"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", required=True, type=Path)
    parser.add_argument("--mode", choices=["daily", "weekly", "quick"], required=True)
    args = parser.parse_args()
    refresh(args.site, args.mode)
