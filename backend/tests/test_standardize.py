"""XBRL 标准化单元测试（SPEC 15）。全部使用 SEC 真实数据（tests/fixtures），
断言的是会计恒等式和推算一致性，而不是手写的数字。"""

from datetime import date, timedelta

import pytest

from app.pipeline.standardize import (
    QUARTER_DAYS,
    FactIndex,
    Period,
    calendar_quarter,
    load_concepts,
    standardize,
)
from tests.real_data import facts

ADDITIVE_CHECK = ["revenue", "net_income", "operating_income", "operating_cash_flow", "capex"]
ROUNDING = 1.0e6  # 公司按百万美元申报


@pytest.fixture(scope="module")
def msft():
    return standardize(list(facts("MSFT")))


@pytest.fixture(scope="module")
def aapl():
    return standardize(list(facts("AAPL")))


# ---------------------------------------------------------------- 1. 标签映射

def test_concept_candidates_are_qualified():
    for c in load_concepts().values():
        assert c.candidates, c.id
        assert all(":" in t for cand in c.candidates for t in cand)


def test_tag_switch_is_followed_and_recorded(msft):
    """MSFT 先后用过 Revenues / SalesRevenueNet / RevenueFromContract...，每年都应取到营收并记录标签。"""
    candidates = {t for cand in load_concepts()["revenue"].candidates for t in cand}
    used = set()
    for y in msft.calendar:
        p = msft.fy_period(y.label)
        if p is None or y.label < 2010:
            continue
        v = msft.get("revenue", p)
        assert v is not None, f"FY{y.label} 缺营收"
        assert set(v.tags) <= candidates
        used.update(v.tags)
    assert len(used) >= 2


def test_sum_of_candidate_records_all_tags(msft):
    """D&A 在 MSFT 只能由 Depreciation + AmortizationOfIntangibleAssets 相加得到。"""
    v = msft.get("depreciation_amortization", msft.fy_period(2024))
    assert v is not None and v.method == "sum_of_tags" and len(v.tags) == 2


# ---------------------------------------------------------------- 4. 重述

@pytest.mark.parametrize("ticker", ["MSFT", "AAPL"])
def test_restatement_takes_latest_filed_version(ticker):
    by_period: dict = {}
    for f in facts(ticker):
        by_period.setdefault((f"{f.taxonomy}:{f.tag}", f.unit, f.period_start, f.period_end), []).append(f)
    restated = {k: v for k, v in by_period.items() if len({x.value for x in v}) > 1}
    assert len(restated) >= 10, "夹具中应存在被重述的期间"
    idx = FactIndex(facts(ticker))
    for (tag, unit, start, end), versions in restated.items():
        latest = max(versions, key=lambda f: (f.filed, f.accession_number))
        first = min(versions, key=lambda f: (f.filed, f.accession_number))
        chosen = idx.get(tag, unit, start, end)
        assert chosen.value == latest.value and chosen.accession == latest.accession_number
        assert chosen.restated and chosen.original_value == first.value
        assert set(chosen.prior_values) == {v.value for v in versions if v.value != latest.value}


# ---------------------------------------------------------------- 2/3. 单季与 Q4 推算

@pytest.mark.parametrize("ticker", ["MSFT", "AAPL"])
def test_quarters_sum_to_full_year_or_are_annotated(ticker, msft, aapl):
    std = msft if ticker == "MSFT" else aapl
    checked = 0
    for cid in ADDITIVE_CHECK:
        for y in std.calendar:
            fy_p = std.fy_period(y.label)
            if fy_p is None or std.get(cid, fy_p) is None:
                continue
            qs = [std.get(cid, std.quarter_period(y.label, k)) for k in (1, 2, 3, 4)]
            if any(q is None for q in qs):
                continue
            checked += 1
            diff = abs(sum(q.value for q in qs) - std.get(cid, fy_p).value)
            if all(q.note is None for q in qs):
                assert diff <= max(ROUNDING, 0.001 * abs(std.get(cid, fy_p).value)), (cid, y.label, diff)
            else:
                assert all("不一致" in q.note for q in qs)
    assert checked > 50


def _without_three_month(fs, tags):
    return [f for f in fs if not (f.tag in tags and f.period_start is not None
                                  and QUARTER_DAYS[0] <= (f.period_end - f.period_start).days + 1 <= QUARTER_DAYS[1])]


def test_ytd_diff_and_fy_minus_9m_match_reported_quarters(msft):
    """去掉 MSFT 申报的单季经营现金流，只留 YTD，推算出的单季应与公司申报的单季一致。"""
    tags = {t.split(":")[1] for cand in load_concepts()["operating_cash_flow"].candidates for t in cand}
    derived = standardize(_without_three_month(list(facts("MSFT")), tags))
    compared = 0
    for p, reported in msft.values["operating_cash_flow"].items():
        if p.period_type != "Q" or reported.method != "reported_3m" or p.fiscal_period == "Q1" or reported.restated:
            continue
        d = derived.values["operating_cash_flow"].get(p)
        if d is None:  # 早期申报缺少对应的 YTD 值，无法推算
            continue
        assert d.method == ("fy_minus_9m" if p.fiscal_period == "Q4" else "ytd_diff")
        if not d.restated:
            assert abs(d.value - reported.value) <= ROUNDING, (p, d.value, reported.value)
            compared += 1
    assert compared >= 12


def test_apple_uses_ytd_diff_for_cash_flow_quarters(aapl):
    methods = {v.method for p, v in aapl.values["depreciation_amortization"].items() if p.period_type == "Q"}
    assert "ytd_diff" in methods and "fy_minus_9m" in methods


def test_non_additive_items_are_never_derived(msft):
    for cid in ("eps_diluted", "diluted_shares"):
        for p, v in msft.values[cid].items():
            if p.period_type == "Q":
                assert v.method in ("reported", "reported_3m"), (cid, p, v.method)


# ---------------------------------------------------------------- 5. 财年对齐与 TTM

def test_msft_fiscal_calendar(msft):
    y = msft.fiscal_year(2024)
    assert (y.start, y.end) == (date(2023, 7, 1), date(2024, 6, 30))
    assert y.quarter_ends == (date(2023, 9, 30), date(2023, 12, 31), date(2024, 3, 31))
    assert msft.fy_period(2024).calendar_period == "CY2024Q2"


def test_apple_52_53_week_calendar(aapl):
    labels = [y.label for y in aapl.calendar]
    assert labels == sorted(set(labels))
    for y in aapl.calendar:
        if y.in_progress:
            continue
        assert (y.end - y.start).days + 1 in (364, 371), y
        assert y.end.month in (9, 10)
        assert calendar_quarter(y.end).endswith("Q3")


def test_consecutive_fiscal_years_are_contiguous(msft, aapl):
    for std in (msft, aapl):
        for a, b in zip(std.calendar, std.calendar[1:]):
            assert b.start == a.end + timedelta(days=1)


@pytest.mark.parametrize("d,expected", [
    (date(2024, 6, 30), "CY2024Q2"), (date(2024, 9, 28), "CY2024Q3"),
    (date(2025, 2, 1), "CY2024Q4"), (date(2024, 12, 29), "CY2024Q4"),
])
def test_calendar_quarter(d, expected):
    assert calendar_quarter(d) == expected


def test_ttm_at_q4_equals_full_year(msft):
    for y in msft.calendar:
        fy_p = msft.fy_period(y.label)
        if fy_p is None:
            continue
        ttm = msft.get("revenue", Period("TTM", y.label, "Q4", None, y.end))
        assert ttm is not None and ttm.value == msft.get("revenue", fy_p).value


def test_ttm_mid_year_is_sum_of_last_four_quarters(msft):
    checked = 0
    quarters = msft.quarters()
    for i, q in enumerate(quarters):
        if i < 3 or q.fiscal_period == "Q4":
            continue
        ttm = msft.get("operating_cash_flow", Period("TTM", q.fiscal_year, q.fiscal_period, None, q.end))
        if ttm is None:
            continue
        expected = sum(msft.get("operating_cash_flow", p).value for p in quarters[i - 3:i + 1])
        assert ttm.value == expected and ttm.method == "sum_4q"
        checked += 1
    assert checked > 30


def test_in_progress_year_has_quarters_but_no_full_year(msft):
    last = msft.calendar[-1]
    if not last.in_progress:
        pytest.skip("夹具里没有进行中的财年")
    assert msft.fy_period(last.label) is None
    assert msft.quarter_period(last.label, 1) is not None
    assert msft.quarter_period(last.label, 4) is None


def test_instant_values_at_quarter_and_year_end(msft):
    p = msft.instant_period(2024, "FY")
    v = msft.get("total_assets", p)
    assert v is not None and v.period.end == date(2024, 6, 30) and v.tags == ("us-gaap:Assets",)
    assert msft.get("total_assets", msft.instant_period(2024, "Q2")) is not None


def test_only_periodic_report_facts_are_used(msft):
    """委托书（DEF 14A）、8-K、424B 等里的 XBRL 不参与标准化。"""
    allowed = {f.accession_number for f in facts("MSFT") if f.form in {"10-K", "10-K/A", "10-Q", "10-Q/A"}}
    other = {f.accession_number for f in facts("MSFT")} - allowed
    assert other, "夹具中应包含非定期报告的事实"
    for series in msft.values.values():
        for v in series.values():
            assert set(v.accessions) <= allowed
