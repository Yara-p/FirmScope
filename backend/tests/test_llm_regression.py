"""真实 LLM 输出的回归测试（tests/fixtures/stage3/llm_outputs，由 scripts/make_llm_fixtures.py 从 llm_cache 导出）。

不调用 Claude：录制的输出先写回测试库的 llm_cache，再用真实申报切分结果重建同样的任务。
命中缓存说明 prompt / schema 没有漂移；随后走完整的引用核对和入库流程，检查字段完整性和引用有效性。
prompt 改动后需要重新跑批量抽取并重新导出录制文件（PROMPT_VERSIONS 同步加一）。
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from app.analysis.research import build_research
from app.extraction import deterministic as det
from app.extraction.tasks import mdna_spec, profile_spec, risk_compare_spec, risk_summary_spec
from app.llm import service
from app.models import CompanyProfile, LLMCache, MdnaItem, RiskItem
from app.pipeline import xbrl_segments as xs
from app.pipeline.filing_text import find_section
from tests.stage3_data import DIR, instance_bytes, labels, load

OUT = DIR / "llm_outputs"
RECORDED = sorted(OUT.glob("*.json"))
NUMBER = re.compile(r"\$\s?\d|\d[\d,.]*\s?(%|亿|万|billion|million|美元)", re.I)

pytestmark = pytest.mark.skipif(not RECORDED, reason="还没有录制的 LLM 输出（先跑批量抽取再导出）")


def _recorded() -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in RECORDED]


def _texts(o: Any) -> list[str]:
    if isinstance(o, dict):
        return [t for k, v in o.items() if k != "citations" for t in _texts(v)]
    if isinstance(o, list):
        return [t for v in o for t in _texts(v)]
    return [o] if isinstance(o, str) else []


def _citations(o: Any) -> list[dict[str, Any]]:
    if isinstance(o, dict):
        return [*(o.get("citations") or []), *(c for k, v in o.items() if k != "citations" for c in _citations(v))]
    if isinstance(o, list):
        return [c for v in o for c in _citations(v)]
    return []


@pytest.fixture(autouse=True)
def tmp_inflight(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "inflight_path", lambda: tmp_path / "inflight.json")


@pytest.fixture
def no_llm(monkeypatch):
    def refuse(name):
        raise AssertionError("回归测试不应调用 LLM：prompt 或 schema 与录制时不一致")
    monkeypatch.setattr(service, "get_provider", refuse)


def _seed_cache(db) -> None:
    for r in _recorded():
        db.add(LLMCache(task_type=r["task_type"], input_hash=r["input_hash"], model=r["model"],
                        prompt_version=r["prompt_version"], output=r["output"], usage=r["usage"]))
    db.commit()


def _specs(db, ticker: str, monkeypatch):
    """与 app.pipeline.extract.iter_specs 相同的组装方式，只用夹具里的申报。"""
    c, filings, secs = load(db, ticker)
    k = [f for f in filings if f.form == "10-K"]
    q = [f for f in filings if f.form == "10-Q"]
    monkeypatch.setattr(xs, "fetch_xbrl_files", lambda cik, acc: (instance_bytes(ticker), [b""]))
    monkeypatch.setattr(xs, "parse_labels", lambda b: labels(ticker))
    latest, prior = k[0], k[1]
    segs = det.store_segments(db, c, latest)
    primary = [(s.member, s.name) for s in sorted(segs, key=lambda s: s.seq) if s.role == "primary"]
    products = [(s.member, s.name) for s in sorted(segs, key=lambda s: s.seq) if s.role == "product"]
    out = [profile_spec(c, latest, find_section(secs[latest.id], "1"), find_section(secs[latest.id], "8"), primary,
                       next((s.axis for s in segs if s.role == "primary"), None), products)]
    r_latest, r_prior = find_section(secs[latest.id], "1A"), find_section(secs[prior.id], "1A")
    blocks, rows = det.store_risk_items(db, c, latest, r_latest)
    out.append(risk_summary_spec(c, latest, r_latest, blocks, rows))
    ob, orows = det.store_risk_items(db, c, prior, r_prior)
    matches, comp = det.store_comparison(db, c, latest, prior, blocks, ob, rows, orows)
    out.append(risk_compare_spec(c, latest, r_latest, prior, r_prior, matches, comp, rows, summarize_new=False))
    for f in q:
        rq = find_section(secs[f.id], "1A", part="II")
        qb, qrows = det.store_risk_items(db, c, f, rq)
        m2, comp2 = det.store_comparison(db, c, f, latest, qb, blocks, qrows, rows)
        out.append(risk_compare_spec(c, f, rq, latest, r_latest, m2, comp2, qrows, summarize_new=True))
    out.append(mdna_spec(c, latest, find_section(secs[latest.id], "7")))   # 言行对照已删除：MD&A 只抽最新 10-K
    return c, [s for s in out if s is not None]


def test_recorded_outputs_cover_all_tasks():
    tasks = {r["task_type"] for r in _recorded()}
    assert {"extract_company_profile", "extract_risk_factors", "compare_risk_factors", "summarize_mdna"} <= tasks


def test_recorded_outputs_have_no_financial_numbers_and_cite_every_claim():
    """原则 1：LLM 不给财务数字；原则 2：每条输出带引用。"""
    for r in _recorded():
        texts = _texts(r["output"])
        assert texts, r["task_type"]
        bad = [t for t in texts if NUMBER.search(t)]
        assert not bad, (r["task_type"], bad[:3])
        cits = _citations(r["output"])
        # 模型偶尔给出不存在的编号（如 A101b），入库前会被核对丢弃；这里只要求绝大多数合格
        ok = [c for c in cits if re.fullmatch(r"[A-Z]\d+", c["ref"]) and c["quote"].strip()]
        assert cits and len(ok) >= 0.9 * len(cits), r["task_type"]


@pytest.mark.parametrize("ticker", ["MSFT", "AAPL"])
def test_replay_through_pipeline(db_session, monkeypatch, no_llm, ticker):
    _seed_cache(db_session)
    c, specs = _specs(db_session, ticker, monkeypatch)
    for spec in specs:
        spec.run(db_session)                       # 命中缓存；不命中时 no_llm 会报错

    prof = db_session.execute(select(CompanyProfile).where(CompanyProfile.company_id == c.id)).scalar_one()
    for key in ("tagline",):
        assert prof.data[key]["text"] and prof.data[key]["citations"]
    meta = prof.data["meta"]
    assert meta["citations_verified"] >= 0.9 * meta["citations_total"]
    for cit in prof.data["tagline"]["citations"]:
        assert cit["url_fragment"].startswith("https://www.sec.gov/") and "#:~:text=" in cit["url_fragment"]
        assert cit["accession"] and cit["item_label"] in ("Item 1", "Item 8") and cit["paragraph"] >= 1

    risks = db_session.execute(select(RiskItem).where(RiskItem.company_id == c.id,
                                                      RiskItem.summary.is_not(None))).scalars().all()
    assert risks and sum(bool(r.summary["citations"]) for r in risks) >= 0.9 * len(risks)
    assert all(r.summary.get("title") and r.summary.get("importance") in ("high", "medium", "low") for r in risks)
    # 只突出重要条目：high 不应占多数
    assert sum(r.summary["importance"] == "high" for r in risks) <= len(risks) / 2

    mdna = db_session.execute(select(MdnaItem).where(MdnaItem.company_id == c.id)).scalars().all()
    assert {m.kind for m in mdna} >= {"priority", "outlook"}
    assert all(m.data.get("citations") or m.data.get("citation_missing") for m in mdna)

    research = build_research(db_session, c)
    assert research["profile"] and research["risks"]["annual"]["items"]
    assert any(i["status"] in ("intensified", "softened", "neutral") for i in research["risks"]["annual"]["items"])
    q = research["risks"].get("quarterly")
    if q:
        # 10-Q 条目：新增的由 LLM 概括，与 10-K 匹配上的沿用 10-K 概要；都不应空着
        qitems = q["items"] if isinstance(q, dict) else [i for x in q for i in x["items"]]
        assert qitems and all(i["summary"] for i in qitems if i["status"] != "removed")
        assert any(i.get("summary_from") for i in qitems)
