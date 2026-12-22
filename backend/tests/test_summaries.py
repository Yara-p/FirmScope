"""财务小结 / 综合总结：数字只能以占位符出现，显示时从 metric_values 填入；带其他数字的条目被丢弃。

指标用 tests/fixtures 里的真实 SEC XBRL 数据计算；LLM 用固定输出代替（文字是占位说明，不含财务数字）。
"""

from datetime import date
from typing import Any

import pytest
from sqlalchemy import select

from app.analysis.metrics import compute_all
from app.analysis.research import build_research
from app.extraction.summaries import (
    SUMMARY_SYSTEM,
    check_text,
    company_summary_spec,
    financial_summary_spec,
    placeholders,
)
from app.llm import service
from app.llm.base import LLMJsonResult, LLMUsage
from app.models import Company, CompanySummary, Filing, MetricValue
from app.pipeline.run import store_metrics
from app.pipeline.standardize import standardize
from tests.real_data import facts
from tests.stage3_data import raw


@pytest.fixture(autouse=True)
def tmp_inflight(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "inflight_path", lambda: tmp_path / "inflight.json")


class Fixed:
    def __init__(self, data: dict[str, Any]):
        self.data = data
        self.prompts: list[str] = []

    def complete_json(self, request, schema, *, model, effort, max_tokens):
        self.prompts.append(request.messages[0].content)
        return LLMJsonResult(self.data, model, LLMUsage(1, 1))


def test_check_text_allows_only_placeholders():
    ids, years = {"operating_margin", "revenue"}, {2025, 2026}
    assert check_text("Operating Margin 升至 {operating_margin}，较上年 {operating_margin:yoy}", ids, years) is None
    assert check_text("{revenue:FY2025} → {revenue}；见 10-K Item 7", ids, years) is None
    assert check_text("Revenue 3Y CAGR 稳定", ids, years) is None
    assert check_text("连续 3 年改善", ids, years) == "正文含有占位符以外的数字"
    assert check_text("{gross_margin}", ids, years).startswith("未知指标")
    assert check_text("{revenue:FY2019}", ids, years).startswith("财年超出")
    assert check_text("{pe}", {"pe"}, years, frozenset({"pe"})) is None
    assert check_text("{pe:yoy}", {"pe"}, years, frozenset({"pe"})).startswith("股价口径")
    assert placeholders(["{a} {b:yoy} {a:FY2024}"]) == {("a", None), ("b", "yoy"), ("a", "FY2024")}
    assert "占位符" in SUMMARY_SYSTEM and "不能直接写任何数字" in SUMMARY_SYSTEM


@pytest.fixture
def msft(db_session):
    c = Company(ticker="MSFT", cik="0000789019", name="MICROSOFT CORP", sic="7372", fiscal_year_end="0630")
    db_session.add(c)
    db_session.commit()
    store_metrics(db_session, c, compute_all(standardize(list(facts("MSFT")))))
    fy = max(r.fiscal_year for r in db_session.execute(select(MetricValue).where(
        MetricValue.company_id == c.id, MetricValue.period_type == "FY", MetricValue.metric_id == "revenue",
        MetricValue.value.is_not(None))).scalars())
    fd = next(f for f in raw("MSFT")["filings"] if f["form"] == "10-K")
    f = Filing(company_id=c.id, accession_number=fd["accession_number"], form="10-K",
               filing_date=date.fromisoformat(fd["filing_date"]), report_date=date.fromisoformat(fd["report_date"]),
               fiscal_year=fy, fiscal_period="FY", url=fd["url"], primary_document=fd["primary_document"])
    db_session.add(f)
    db_session.commit()
    return c, f


def test_financial_summary_rejects_numbers_and_fills_values(db_session, monkeypatch, msft):
    c, f = msft
    spec = financial_summary_spec(db_session, c, f)
    assert spec.system == SUMMARY_SYSTEM
    assert "[operating_margin]" in spec.prompt and "红旗检测" in spec.prompt

    good = {"title": "利润率扩张", "tone": "positive", "refs": ["operating_margin", "gross_margin"],
            "text": "Operating Margin 达到 {operating_margin}，较上年 {operating_margin:yoy}，费用增长慢于收入"}
    bad = {"title": "增长放缓", "tone": "negative", "refs": ["revenue_yoy"], "text": "连续 3 年放缓"}
    groups = spec.schema["properties"]["groups"]["items"]["properties"]["group"]["enum"]
    flag_ids = spec.schema["properties"]["red_flags"]["items"]["properties"]["id"]["enum"]
    assert "Profitability" in groups and flag_ids        # 分组与页面一致；红旗推理覆盖触发 / 未触发的规则
    out_groups = [{"group": "Profitability", "tone": "positive", "conclusion": "盈利能力强",
                   "reasons": ["Operating Margin {operating_margin}，高于行业", "连续 3 年提升"], "refs": ["operating_margin"]}]
    out_flags = [{"id": flag_ids[0], "reasoning": "应收与收入同步", "impact": ""},
                 {"id": flag_ids[-1], "reasoning": "Revenue {revenue:FY1990}", "impact": ""}]
    provider = Fixed({"headline": "盈利能力增强", "points": [good, bad], "groups": out_groups, "red_flags": out_flags})
    monkeypatch.setattr(service, "get_provider", lambda name: provider)
    spec.run(db_session)

    row = db_session.execute(select(CompanySummary).where(CompanySummary.kind == "financial")).scalar_one()
    assert [p["title"] for p in row.data["points"]] == ["利润率扩张"]
    assert row.data["rejected"][0]["reason"] == "正文含有占位符以外的数字"
    assert row.data["points"][0]["refs"][0] == {"type": "metric", "id": "operating_margin", "fiscal_year": f.fiscal_year}
    # 分组小结：带数字的理由单独丢弃，结论保留；红旗推理：越界财年的整条丢弃
    assert row.data["groups"]["Profitability"]["reasons"] == ["Operating Margin {operating_margin}，高于行业"]
    if len(flag_ids) > 1:
        assert set(row.data["red_flags"]) == {flag_ids[0]}

    fin = build_research(db_session, c)["summaries"]["financial"]
    assert "rejected" not in fin
    om = db_session.execute(select(MetricValue).where(
        MetricValue.company_id == c.id, MetricValue.period_type == "FY", MetricValue.metric_id == "operating_margin",
        MetricValue.fiscal_year == f.fiscal_year)).scalar_one()
    v = fin["values"]["operating_margin"]
    assert v["value"] == om.value and v["unit"] == "ratio" and v["fiscal_year"] == f.fiscal_year
    assert fin["values"]["operating_margin:yoy"]["change"]["kind"] == "pp"

    # 综合总结的材料里带上财务小结（占位符原样）和指标表
    spec2 = company_summary_spec(db_session, c, f)
    assert "{operating_margin}" in spec2.prompt and "[F1]" in spec2.prompt
    out = {"verdict": "strong", "verdict_reason": "盈利和现金流都强", "headline": "高利润率平台公司",
           "strengths": [{"title": "利润率高", "text": "Operating Margin {operating_margin}", "refs": ["F1"]}],
           "concerns": [], "watch": []}
    monkeypatch.setattr(service, "get_provider", lambda name: Fixed(out))
    spec2.run(db_session)
    overall = build_research(db_session, c)["summaries"]["overall"]
    assert overall["verdict_label"] == "基本面偏强"
    assert overall["strengths"][0]["refs"][0]["type"] == "financial_point"
    assert overall["values"]["operating_margin"]["value"] == om.value
