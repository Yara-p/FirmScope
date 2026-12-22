"""指标计算测试：用真实数据验证公式恒等式、口径元数据完整、缺数据时给原因。"""

import math

import pytest

from app.analysis.industry import unsupported_industry, unsupported_reason
from app.analysis.metrics import RATIOS, compute_all, load_metric_defs
from app.analysis.valuation import VALUATION_METRICS
from app.pipeline.standardize import standardize
from tests.real_data import facts


@pytest.fixture(scope="module")
def msft_results():
    return {(r.metric_id, r.slot.period_type, r.slot.fiscal_year, r.slot.fiscal_period): r
            for r in compute_all(standardize(list(facts("MSFT"))))}


@pytest.fixture(scope="module")
def aapl_results():
    return {(r.metric_id, r.slot.period_type, r.slot.fiscal_year, r.slot.fiscal_period): r
            for r in compute_all(standardize(list(facts("AAPL"))))}


def _v(results, mid, ptype, fy, fp="FY"):
    r = results.get((mid, ptype, fy, fp))
    return None if r is None else r.value


def test_every_metric_has_metadata_and_implementation():
    defs = load_metric_defs()
    required = {"name", "name_en", "category", "unit", "direction", "periods", "formula", "formula_version"}
    for mid, d in defs.items():
        assert required <= set(d), mid
        assert d["direction"] in {"higher_better", "lower_better", "neutral"}
        assert set(d["periods"]) <= {"FY", "Q", "TTM"}
        if d["category"] in ("valuation", "valuation_derived"):
            # 需要股价，由 analysis/valuation.py（公司信息 tab）或 analysis/valuation_page.py（估值 tab）实时计算
            from app.analysis.valuation_page import TAB_METRICS
            derived = {"dcf_upside", "drawdown_52w", "pe_percentile_5y", "momentum_12_1", "price_vs_sma10"}
            assert mid in set(VALUATION_METRICS) | set(TAB_METRICS) | derived and d["periods"] == [], mid
        elif d["category"] != "line_item":
            assert mid in RATIOS, mid
    assert set(RATIOS) <= set(defs)


def test_every_result_has_value_xor_reason(msft_results):
    for r in msft_results.values():
        assert (r.value is None) != (r.unavailable_reason is None), r
        if r.value is not None:
            assert math.isfinite(r.value) and r.inputs
        assert r.formula_version


def test_dupont_identity(msft_results, aapl_results):
    """ROE = 净利率 × 资产周转率 × 权益乘数（三个因子都用期初期末平均余额）。"""
    checked = 0
    for res in (msft_results, aapl_results):
        for (mid, ptype, fy, fp), r in res.items():
            if mid != "roe" or r.value is None:
                continue
            parts = [_v(res, m, ptype, fy, fp) for m in ("net_margin", "asset_turnover", "equity_multiplier")]
            if None in parts:
                continue
            assert math.isclose(parts[0] * parts[1] * parts[2], r.value, rel_tol=1e-9)
            checked += 1
    assert checked > 50


def test_fcf_and_margins_follow_definitions(msft_results):
    for fy in range(2015, 2026):
        ocf, capex, fcf = (_v(msft_results, m, "FY", fy) for m in ("operating_cash_flow", "capex", "free_cash_flow"))
        assert fcf == ocf - capex
        rev = _v(msft_results, "revenue", "FY", fy)
        assert math.isclose(_v(msft_results, "fcf_margin", "FY", fy), fcf / rev)
        assert math.isclose(_v(msft_results, "gross_margin", "FY", fy), _v(msft_results, "gross_profit", "FY", fy) / rev)


def test_yoy_uses_same_period_last_year(msft_results):
    for fy in range(2015, 2026):
        cur, prev = _v(msft_results, "revenue", "FY", fy), _v(msft_results, "revenue", "FY", fy - 1)
        assert math.isclose(_v(msft_results, "revenue_yoy", "FY", fy), cur / prev - 1)
    # TTM 同比：同一季度、上一财年
    r = msft_results[("revenue_yoy", "TTM", 2025, "Q2")]
    base = r.inputs["base"]
    assert base["value"] == _v(msft_results, "revenue", "TTM", 2024, "Q2")


def test_tag_switch_growth_is_flagged(msft_results):
    """MSFT FY2017 营收（新收入准则标签）对比 FY2016：两期标签相同（都已重述）则不标注；
    FY2016 对比 FY2015（旧标签）应标注跨口径。"""
    r = msft_results[("revenue_yoy", "FY", 2016, "FY")]
    assert "note" in r.inputs and "口径" in r.inputs["note"]


def test_missing_input_gives_reason_not_default(aapl_results):
    """Apple 2023 年后不再单独披露利息费用：利息覆盖倍数应为“暂无数据”并说明原因。"""
    r = aapl_results[("interest_coverage", "FY", 2025, "FY")]
    assert r.value is None and "Interest Expense" in r.unavailable_reason


def test_inputs_trace_back_to_accessions(msft_results):
    r = msft_results[("roe", "FY", 2024, "FY")]
    ni = r.inputs["net_income"]
    assert ni["accessions"] and ni["tags"] == ["us-gaap:NetIncomeLoss"]
    assert set(r.inputs["avg_equity"]) >= {"value", "end", "begin"}


@pytest.mark.parametrize("sic,label", [("6021", "银行"), ("6311", "保险"), ("6798", "REITs"), ("4911", "公用事业"),
                                       ("7372", None), ("3571", None), (None, None)])
def test_unsupported_industry(sic, label):
    assert unsupported_industry(sic) == label


def test_unsupported_industry_skips_ratios_but_keeps_line_items():
    reason = unsupported_reason("6021")
    results = compute_all(standardize(list(facts("MSFT"))), unsupported_reason=reason)
    defs = load_metric_defs()
    for r in results:
        if defs[r.metric_id]["category"] == "line_item":
            continue
        assert r.value is None and r.unavailable_reason == reason
    assert any(r.value is not None for r in results if r.metric_id == "revenue")
