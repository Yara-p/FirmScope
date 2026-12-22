"""Build the offline-capable GitHub Pages edition from SEC fixtures only."""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"
OUT = FRONTEND / "dist-pages"
sys.path.insert(0, str(BACKEND))

from app.analysis.company_info import build_company_info
from app.analysis.metrics import compute_all
from app.data_sources.sec import parse_company_facts
from app.models import Base, Company
from app.pipeline.run import store_metrics
from app.pipeline.standardize import standardize

TICKERS = ("MSFT", "AAPL", "NVDA", "CHTR")


def snapshot(ticker):
    path = BACKEND / "tests" / "fixtures" / f"{ticker.lower()}_companyfacts_subset.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    facts = list(parse_company_facts(raw))
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = Company(ticker=ticker, cik=str(raw["cik"]).zfill(10), name=raw["entityName"])
        session.add(company)
        session.flush()
        store_metrics(session, company, compute_all(standardize(facts)))
        info = build_company_info(session, company, sec_only=True)
    engine.dispose()
    report = {key: info[key] for key in ("company", "latest_fiscal_year", "financials", "cards", "sources", "names")}
    report["red_flags"] = [f for f in info["red_flags"] if f["source"] == "sec_xbrl"]
    report["through"] = max(f.filed for f in facts if f.filed).isoformat()
    if not report["cards"] or not report["sources"] or not report["financials"]:
        raise ValueError(f"Incomplete report for {ticker}")
    return report


def build():
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    subprocess.run([npm, "run", "build", "--", "--mode", "pages"], cwd=FRONTEND, check=True)
    for ticker in TICKERS:
        data = snapshot(ticker)
        (OUT / f"{ticker}.json").write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        print(ticker, data["through"], len(data["cards"]), len(data["red_flags"]))

    manifest = OUT / "manifest.webmanifest"
    config = json.loads(manifest.read_text(encoding="utf-8"))
    config.update(name="FirmScope · SEC", start_url="./", scope="./", description="US company filings and financial metrics")
    for icon in config["icons"]:
        icon["src"] = "./" + icon["src"].lstrip("/")
    manifest.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    (OUT / "offline.html").unlink(missing_ok=True)
    files = sorted(p for p in OUT.rglob("*") if p.is_file() and p.name != "sw.js")
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(OUT).as_posix().encode())
        digest.update(path.read_bytes())
    assets = [p.relative_to(OUT).as_posix() for p in files]
    worker = (FRONTEND / "src" / "pages-worker.js").read_text(encoding="utf-8")
    (OUT / "sw.js").write_text(
        f'const VERSION = "{digest.hexdigest()[:16]}";\nconst FILES = {json.dumps(assets)};\n' + worker,
        encoding="utf-8",
    )
    (OUT / ".nojekyll").touch()


if __name__ == "__main__":
    build()
