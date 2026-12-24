"""Build GitHub Pages from public SEC files. Pass --catalog for the complete directory."""
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"
OUT = FRONTEND / "dist-pages"
sys.path.insert(0, str(BACKEND))

from scripts.pages_catalog import CATALOG, FORMS, report_for
from scripts.pages_narratives import current

TICKERS = ("MSFT", "AAPL", "NVDA", "CHTR")


def snapshot(ticker):
    path = BACKEND / "tests" / "fixtures" / f"{ticker.lower()}_companyfacts_subset.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    report = report_for(raw)
    report["company"] = dict(ticker=ticker, name=raw["entityName"], cik=str(raw["cik"]).zfill(10))
    if not report["cards"] or not report["sources"] or not report["financials"]:
        raise ValueError(f"Incomplete report for {ticker}")
    return report


def copy_reports(full):
    target = OUT / "reports"
    target.mkdir()
    if full:
        catalog = json.loads((CATALOG / "directory.json").read_bytes())
        market = CATALOG / "market.json"
        if market.exists():
            catalog["market"] = json.loads(market.read_bytes())
        benchmarks = CATALOG / "benchmarks.json"
        if benchmarks.exists():
            catalog["benchmarks"] = json.loads(benchmarks.read_bytes())
        details_path = CATALOG / "details.json"
        details = json.loads(details_path.read_bytes()) if details_path.exists() else {}
        narrative_path = CATALOG / "narratives.json"
        narratives = json.loads(narrative_path.read_bytes()) if narrative_path.exists() else {}
        for cik in {cik for _, _, cik, mode in catalog["entries"] if mode}:
            if len(cik) != 10 or not cik.isdigit():
                raise ValueError("Invalid CIK")
            src = CATALOG / "reports" / f"{cik}.bin"
            dest = target / src.name
            report = json.loads(gzip.decompress(src.read_bytes()))
            if any(f["form"] not in FORMS for f in [*report["filings"], *report.get("sources", {}).values()]):
                raise ValueError("Rebuild the catalog with only 10-K and 10-Q filings")
            excerpts = current(report, narratives.get(cik, {}))
            profile = catalog.get("profiles", {}).get(cik)
            if profile is not None:
                # Search badges describe the packaged text, not eligibility alone.
                profile.pop("business", None)
                for form in ("10-K", "10-Q"):
                    topics = excerpts.get(form, {}).get("topics", {})
                    if any(topics.get(k) for k in ("intro", "customers", "products", "services", "revenue_model")):
                        profile["business"] = form
                        break
            if not excerpts and cik not in details:
                shutil.copyfile(src, dest)
                continue
            if excerpts:
                report["narratives"] = excerpts
            extra = details.get(cik)
            annual = next((f for f in report["filings"] if f["form"] == "10-K"), None)
            if extra and annual and annual.get("document") == extra["url"] and annual["accession_number"] == extra["accession"]:
                report["detail"] = extra
            payload = json.dumps(report, allow_nan=False, separators=(",", ":"), ensure_ascii=False).encode()
            dest.write_bytes(gzip.compress(payload, compresslevel=6, mtime=0))
    else:
        entries = []
        for ticker in TICKERS:
            data = snapshot(ticker)
            company = data.pop("company")
            cik = company["cik"]
            entries.append([ticker, company["name"], cik, 2])
            (target / f"{cik}.bin").write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))
        catalog = dict(entries=entries, reports=len(entries))
    (OUT / "directory.json").write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    return {f"reports/{cik}.bin" for ticker, _, cik, mode in catalog["entries"] if ticker in TICKERS and mode}


def build(full=False):
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    subprocess.run([npm, "run", "build", "--", "--mode", "pages"], cwd=FRONTEND, check=True)
    starters = copy_reports(full)

    manifest = OUT / "manifest.webmanifest"
    config = json.loads(manifest.read_text(encoding="utf-8"))
    config.update(name="FirmScope · SEC", start_url="./", scope="./", description="US company filings and financial metrics")
    for icon in config["icons"]:
        icon["src"] = "./" + icon["src"].lstrip("/")
    manifest.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    (OUT / "offline.html").unlink(missing_ok=True)
    write_worker(starters)


def write_worker(starters):
    (OUT / ".nojekyll").touch()
    files = sorted(p for p in OUT.rglob("*") if p.is_file() and p.name != "sw.js")
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(OUT).as_posix().encode())
        digest.update(path.read_bytes())
    assets = [p.relative_to(OUT).as_posix() for p in files if p.parent.name != "reports"] + sorted(starters)
    worker = (FRONTEND / "src" / "pages-worker.js").read_text(encoding="utf-8")
    digest.update(worker.encode())
    (OUT / "sw.js").write_text(
        f'const VERSION = "{digest.hexdigest()[:16]}";\nconst FILES = {json.dumps(assets)};\n' + worker,
        encoding="utf-8",
    )


if __name__ == "__main__":
    build("--catalog" in sys.argv)
