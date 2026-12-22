"""抽取任务：材料只含需要的 Item、引用核对、结果入库、/research 接口。

LLM 用脚本化的 provider 代替（不调用 Claude）。它返回的文字是占位说明，引用摘录直接取自真实段落；
不含任何财务数字。真实 LLM 输出的回归测试见 test_llm_regression.py（批量抽取跑过之后才有录制文件）。
"""

from typing import Any

import pytest
from sqlalchemy import select

from app.analysis.research import build_research
from app.extraction import common
from app.extraction.common import Bundle, CitationStats, quote_matches, verify_citations
from app.extraction.deterministic import store_comparison, store_risk_items
from app.extraction.tasks import profile_spec, risk_compare_spec, risk_summary_spec
from app.llm import service
from app.llm.base import LLMJsonResult, LLMUsage
from app.models import CompanyProfile, RiskItem
from app.pipeline.filing_text import find_section
from tests.stage3_data import load


@pytest.fixture(autouse=True)
def tmp_inflight(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "inflight_path", lambda: tmp_path / "inflight.json")


class Scripted:
    """按 schema 生成占位输出；引用第一个材料范围内的真实段落。"""

    def __init__(self, bundle: Bundle, bad_ref: bool = False):
        self.bundle = bundle
        self.bad_ref = bad_ref

    def _cite(self) -> list[dict[str, str]]:
        m = self.bundle.materials[0]
        lo = (m.para_range or (1, 0))[0]
        p = next(p for p in m.section.paragraphs if p["n"] >= lo and len(p["text"].split()) > 8)
        good = {"ref": f"{m.code}{p['n']}", "quote": " ".join(p["text"].split()[:10])}
        if self.bad_ref:
            return [good, {"ref": f"{m.code}{p['n']}", "quote": "this sentence does not appear anywhere at all"}]
        return [good]

    def _fill(self, schema: dict[str, Any]) -> Any:
        t = schema.get("type")
        if t == "object":
            return {k: self._fill(v) for k, v in schema["properties"].items()}
        if t == "array":
            if schema["items"].get("properties", {}).keys() >= {"ref", "quote"}:
                return self._cite()
            item = schema["items"]
            if "id" in item.get("properties", {}):
                return [{**self._fill(item), "id": i} for i in item["properties"]["id"]["enum"]]
            return [self._fill(item)]
        if "enum" in schema:
            return schema["enum"][0]
        return "占位说明"

    def complete_json(self, request, schema, *, model, effort, max_tokens):
        return LLMJsonResult(self._fill(schema), model, LLMUsage(1, 1))


def _run(db, spec, provider, monkeypatch):
    monkeypatch.setattr(service, "get_provider", lambda name: provider)
    return spec.run(db)


def test_quote_matching():
    para = "Our competitors range in size from diversified global companies with significant resources."
    assert quote_matches("Our competitors range in size from diversified global companies", para)
    assert quote_matches("our competitors range in size from diversified global companies", para)
    assert not quote_matches("Competitors are small", para)


def test_profile_sends_item1_segment_and_revenue_notes(db_session, monkeypatch):
    c, filings, secs = load(db_session, "MSFT")
    f = filings[0]
    item1, item8 = find_section(secs[f.id], "1"), find_section(secs[f.id], "8")
    spec = profile_spec(c, f, item1, item8, [])
    # Item 1 + Item 8 分部附注 + Item 8 收入确认（用户 2026-12-03：“怎么赚钱”要写清计价和收入确认）
    assert [m.section.item for m in spec.bundle.materials] == ["1", "8", "8"]
    total = 0
    for m, key in zip(spec.bundle.materials[1:], ("segment information", "revenue")):
        lo, hi = m.para_range
        total += hi - lo + 1
        assert key in item8.paragraphs[lo - 1]["text"].lower()
    assert total < len(item8.paragraphs)                             # 只取两段附注，不发整个 Item 8
    assert "ITEM 7" not in spec.prompt.upper().split("材料")[0]

    _run(db_session, spec, Scripted(spec.bundle, bad_ref=True), monkeypatch)
    prof = db_session.execute(select(CompanyProfile)).scalar_one()
    s = prof.data["tagline"]
    assert len(s["citations"]) == 1                                  # 不符的摘录被丢弃
    cit = s["citations"][0]
    assert cit["accession"] == f.accession_number and cit["item_label"] == "Item 1"
    assert cit["url_fragment"].startswith(f.url + "#:~:text=")
    assert prof.data["meta"]["citations_rejected"]                   # 记录了被丢弃的引用


def test_risk_summary_and_compare_store_results(db_session, monkeypatch):
    c, filings, secs = load(db_session, "AAPL")
    new_f, old_f = filings[0], filings[1]
    new_s, old_s = find_section(secs[new_f.id], "1A"), find_section(secs[old_f.id], "1A")
    nb, nrows = store_risk_items(db_session, c, new_f, new_s)
    ob, orows = store_risk_items(db_session, c, old_f, old_s)
    spec = risk_summary_spec(c, new_f, new_s, nb, nrows)
    _run(db_session, spec, Scripted(spec.bundle), monkeypatch)
    assert all(r.summary and r.summary["citations"] for r in
               db_session.execute(select(RiskItem).where(RiskItem.filing_id == new_f.id)).scalars())

    matches, comp = store_comparison(db_session, c, new_f, old_f, nb, ob, nrows, orows)
    spec = risk_compare_spec(c, new_f, new_s, old_f, old_s, matches, comp, nrows, summarize_new=False)
    assert spec is not None
    # 有改动的条目只发送增删的句子，不发送全文
    assert len(spec.prompt) < sum(len(p["text"]) for p in new_s.paragraphs)
    _run(db_session, spec, Scripted(spec.bundle), monkeypatch)
    judged = [x for x in comp.values() if x.method == "llm"]
    assert judged and all(x.status in ("intensified", "softened", "neutral") for x in judged)

    research = build_research(db_session, c)
    annual = research["risks"]["annual"]
    assert annual["prior_filing"]["accession"] == old_f.accession_number
    assert {i["status"] for i in annual["items"]} <= {"new", "intensified", "softened", "neutral", "continued",
                                                     "removed", "modified"}


def test_verify_citations_rejects_unknown_ref(db_session):
    c, filings, secs = load(db_session, "MSFT")
    b = Bundle(c)
    b.add(filings[0], find_section(secs[filings[0].id], "1A"))
    st = CitationStats()
    assert verify_citations([{"ref": "Z1", "quote": "x"}, {"ref": "A99999", "quote": "x"}], b, st) == []
    assert st.total == 2 and st.verified == 0


def test_system_prompt_forbids_numbers_and_requires_english_metric_names():
    assert "不写任何财务数字" in common.SYSTEM_PROMPT
    assert "Operating Margin" in common.SYSTEM_PROMPT
