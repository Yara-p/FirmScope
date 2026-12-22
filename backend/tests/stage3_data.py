"""阶段 3 测试数据：tests/fixtures/stage3 下的真实申报切分结果（scripts/make_llm_fixtures.py 生成）。"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.models import Company, Filing, FilingSection

DIR = Path(__file__).resolve().parent / "fixtures" / "stage3"


@lru_cache
def raw(ticker: str) -> dict[str, Any]:
    return json.loads((DIR / f"{ticker.lower()}_filings.json").read_text(encoding="utf-8"))


def section_paragraphs(ticker: str, filing_index: int, item: str, part: str | None = None) -> list[dict[str, Any]]:
    f = raw(ticker)["filings"][filing_index]
    return next(s["paragraphs"] for s in f["sections"] if s["item"] == item and (part is None or s["part"] == part))


def load(session: Session, ticker: str) -> tuple[Company, list[Filing], dict[int, dict[str, FilingSection]]]:
    d = raw(ticker)
    c = Company(cik=d["company"]["cik"], ticker=d["company"]["ticker"], name=d["company"]["name"])
    session.add(c)
    session.flush()
    filings, secs = [], {}
    for fd in d["filings"]:
        f = Filing(company_id=c.id, accession_number=fd["accession_number"], form=fd["form"],
                   filing_date=date.fromisoformat(fd["filing_date"]),
                   report_date=date.fromisoformat(fd["report_date"]) if fd["report_date"] else None,
                   fiscal_year=fd["fiscal_year"], fiscal_period=fd["fiscal_period"], url=fd["url"],
                   primary_document=fd["primary_document"])
        session.add(f)
        session.flush()
        filings.append(f)
        secs[f.id] = {}
        for s in fd["sections"]:
            row = FilingSection(filing_id=f.id, item_key=s["item_key"], part=s["part"], item=s["item"],
                                title=s["title"], paragraphs=s["paragraphs"], text_hash="fixture", parser="fixture")
            session.add(row)
            secs[f.id][s["item_key"]] = row
    session.commit()
    return c, filings, secs


def instance_bytes(ticker: str) -> bytes:
    acc = raw(ticker)["filings"][0]["accession_number"]
    return (DIR / f"{ticker.lower()}_{acc}_instance.xml").read_bytes()


def labels(ticker: str) -> dict[str, str]:
    acc = raw(ticker)["filings"][0]["accession_number"]
    return json.loads((DIR / f"{ticker.lower()}_{acc}_labels.json").read_text(encoding="utf-8"))


@lru_cache
def _risk_vectors() -> dict[str, list[float]]:
    p = DIR / "risk_embeddings.json"
    return json.loads(p.read_text(encoding="utf-8"))["vectors"] if p.exists() else {}


def fixture_embedder(texts):
    """真实 nomic-embed-text 向量的重放（scripts/make_embedding_fixture.py 录制）；有任何文本没录到就返回 None，
    match_risks 退回只用文字相似度——和生产环境 Ollama 不可用时的行为一致。"""
    import hashlib
    vecs = _risk_vectors()
    keys = [hashlib.sha256(t.encode("utf-8")).hexdigest() for t in texts]
    return [vecs[k] for k in keys] if all(k in vecs for k in keys) else None
