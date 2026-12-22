"""阶段 7（债券与信用）测试。

数据全部是真实文件：CHTR 10-K 债务附注表格、MSFT 10-K XBRL 债务维度事实、SEC companyfacts 子集、
FRED ICE BofA OAS CSV、Damodaran ratings.xls（tests/fixtures/credit，scripts/make_credit_fixture.py 生成）。
债券数学只断言恒等式（平价债 YTM = 票息、价格 / 收益率互逆等），不手写财务数字。
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from app.analysis import credit as cr
from app.analysis import credit_page
from app.data_sources.credit_market import (
    DamodaranRatingsProvider,
    FredSpreadProvider,
    RatingTable,
    credit_config,
    parse_fred_csv,
    parse_ratings_xls,
)
from app.models import MetricValue
from app.pipeline.debt import apply_scale, parse_debt_instance, parse_debt_tables, parse_instance_ratings
from app.pipeline.standardize import load_concepts, standardize
from tests.real_data import facts
from tests.test_company_info import _add

FIX = Path(__file__).parent / "fixtures" / "credit"
MSFT_ACC = "0001193125-26-323660"


# ---------------------------------------------------------------- 债券数学


@pytest.mark.parametrize("coupon,years", [(0.05, 10), (0.02, 3.5), (0.07, 30)])
def test_par_bond_yields_its_coupon(coupon, years):
    assert cr.bond_price(coupon, coupon, years) == pytest.approx(100)
    assert cr.ytm(100, coupon, years) == pytest.approx(coupon, abs=1e-9)


@pytest.mark.parametrize("price", [80, 95, 105, 120])
def test_ytm_inverts_price(price):
    y = cr.ytm(price, 0.045, 12)
    assert y is not None
    assert cr.bond_price(y, 0.045, 12) == pytest.approx(price, abs=1e-6)
    # 折价债收益率高于票息，溢价债低于票息
    assert (y > 0.045) == (price < 100)


def test_ytm_rejects_impossible_price():
    assert cr.ytm(0, 0.05, 5) is None
    assert cr.ytm(100, 0.05, 0) is None


def test_modified_duration_matches_numeric_derivative():
    y, c, n = 0.06, 0.05, 15
    d = cr.modified_duration(y, c, n)
    h = 1e-5
    numeric = -(cr.bond_price(y + h, c, n) - cr.bond_price(y - h, c, n)) / (2 * h) / cr.bond_price(y, c, n)
    assert d == pytest.approx(numeric, rel=1e-4)
    assert 0 < d < n
    # 零息（票息 0）的修正久期 = 期限 / (1 + y/2)
    assert cr.modified_duration(y, 0.0, 10) == pytest.approx(10 / (1 + y / 2), rel=1e-9)
    assert cr.shock_change(d, 0.01) == pytest.approx(-d * 0.01)


# ---------------------------------------------------------------- 评级刻度


def test_rating_scale_conversion():
    assert cr.to_sp("Baa2/BBB") == "BBB"
    assert cr.to_sp("Baa2") == "BBB"
    assert cr.to_sp("aa-") == "AA-"
    assert cr.to_sp("not rated") is None
    assert cr.bucket("BBB+") == "BBB"
    assert cr.bucket("CC") == "CCC"
    assert cr.notch_diff("A-", "BBB") == 2
    assert cr.notch_diff("BBB", "A-") == -2


# ---------------------------------------------------------------- 回收率瀑布 / 余量 / 红旗


def test_waterfall_pays_in_priority_order_and_conserves_value():
    claims = {"secured": 3.0, "senior_unsecured": 5.0, "subordinated": 2.0}
    for ev in (0.0, 2.0, 6.0, 12.0):
        w = cr.waterfall(ev, claims, admin_share=0.05)
        assert w.distributable == pytest.approx(ev * 0.95)
        assert sum(w.recovered.values()) + w.equity_residual == pytest.approx(w.distributable)
        rec = [w.recovery(k) for k in cr.CLASS_ORDER]
        assert rec == sorted(rec, reverse=True)  # 排序越靠前回收越高
        # 前一级没拿满，后一级拿到 0
        for hi, lo in zip(cr.CLASS_ORDER, cr.CLASS_ORDER[1:]):
            if w.recovered[hi] < claims[hi]:
                assert w.recovered[lo] == 0


def test_headroom_direction():
    assert cr.headroom(3.0, 4.0, "<=") == pytest.approx(0.25)
    assert cr.headroom(5.0, 4.0, "<=") == pytest.approx(-0.25)
    assert cr.headroom(3.0, 2.0, ">=") == pytest.approx(0.5)
    assert cr.headroom(1.0, 0.0, "<=") is None


def test_rising_streak_and_outlook():
    assert cr.rising_streak([1, 2, 3, 4]) == 3
    assert cr.rising_streak([4, 3, 3.5]) == 1
    assert cr.rising_streak([3, 2]) == 0
    assert cr.negative_outlook("Negative") and cr.negative_outlook("展望负面")
    assert not cr.negative_outlook("Stable") and not cr.negative_outlook(None)


def test_altman_zones():
    assert cr.altman_zone(3.5) == "安全区"
    assert cr.altman_zone(2.5) == "灰色区"
    assert cr.altman_zone(1.0) == "困境区"


def test_weighted_maturity_uses_midyear_for_year_only():
    as_of = date(2025, 12, 31)
    bonds = [{"principal": 1.0, "coupon": None, "coupon_max": None, "maturity_date": None,
              "maturity_year": 2030, "maturity_year_max": None}]
    wam, share = cr.weighted_maturity(bonds, as_of)
    assert wam == pytest.approx(cr.years_between(as_of, date(2030, 7, 1)))
    assert share == 1.0


# ---------------------------------------------------------------- 债券清单：CHTR 附注表格（第 2 层）


@pytest.fixture(scope="module")
def chtr_table():
    dl = parse_debt_tables((FIX / "chtr_10k_debt_tables.html").read_text(encoding="utf-8"))
    assert dl is not None
    return dl


def test_chtr_table_rows_reconcile_with_total_row(chtr_table):
    dl = chtr_table
    assert dl.source == "table"
    assert len(dl.rows) >= 40
    assert dl.table_total is not None
    assert dl.total == pytest.approx(dl.table_total, rel=1e-6)


def test_chtr_table_rows_are_well_formed(chtr_table):
    for r in chtr_table.rows:
        assert r.principal is not None and r.principal >= 0
        if r.coupon is not None:
            assert 0 < r.coupon < 0.2
        if r.maturity_year is not None:
            assert 2000 < r.maturity_year < 2100
    # 发行人分组标题（“CCO Holdings, LLC:” 等）带到每一行
    issuers = {r.issuer for r in chtr_table.rows}
    assert any(i and "CCO Holdings" in i for i in issuers)
    assert any(i and "Charter Communications Operating" in i for i in issuers)
    # 名称里写的票息 / 年份与解析值一致
    for r in chtr_table.rows:
        if r.coupon is not None and "%" in r.name and r.coupon_max is None:
            assert f"{r.coupon * 100:.3f}" in r.name or f"{r.coupon * 100:g}" in r.name


def test_table_scale_inferred_from_reference(chtr_table):
    import copy

    dl = copy.deepcopy(chtr_table)
    raw_total = dl.total
    apply_scale(dl, raw_total * 1e6)  # 参考值按百万美元 → 推断出 1e6
    assert dl.total == pytest.approx(raw_total * 1e6)
    assert dl.table_total == pytest.approx(raw_total * 1e6)


# ---------------------------------------------------------------- 债券清单：MSFT XBRL 维度事实（第 1 层）


@pytest.fixture(scope="module")
def msft_inst():
    data = (FIX / f"msft_{MSFT_ACC}_debt_instance.xml").read_bytes()
    labels = json.loads((FIX / f"msft_{MSFT_ACC}_debt_labels.json").read_text(encoding="utf-8"))
    return data, labels


def test_msft_xbrl_debt_list_matches_maturity_schedule(msft_inst):
    data, labels = msft_inst
    dl = parse_debt_instance(data, labels, date(2026, 6, 30))
    assert dl is not None and dl.source == "xbrl"
    assert len(dl.rows) >= 5
    for r in dl.rows:
        assert r.principal and r.principal > 0
        assert r.coupon is not None
    # 清单本金合计 = 同一份 10-K 的到期表合计（companyfacts 里的 LongTermDebtMaturities 系列）
    s = standardize(list(facts("MSFT")))
    keys = ["debt_principal_maturing_y1", "debt_principal_maturing_y2", "debt_principal_maturing_y3",
            "debt_principal_maturing_y4", "debt_principal_maturing_y5", "debt_principal_maturing_after5"]
    total = 0.0
    for k in keys:
        v = next((x for p, x in s.values.get(k, {}).items() if p.end == date(2026, 6, 30)), None)
        assert v is not None, k
        total += v.value
    assert dl.total == pytest.approx(total, rel=0.01)


def test_msft_xbrl_rating(msft_inst):
    data, labels = msft_inst
    rs = parse_instance_ratings(data, labels)
    assert rs and all(cr.to_sp(r["rating"]) for r in rs)


# ---------------------------------------------------------------- 标准化：回退标签


def test_interest_expense_fallback_negates_net_tag():
    """CHTR 只申报 InterestIncomeExpenseNonoperatingNet（负数 = 净利息支出）→ 取相反数作为 Interest Expense。"""
    concepts = load_concepts()
    c = concepts["interest_expense"]
    assert c.fallback_from
    s = standardize(list(facts("CHTR")))
    vals = [v for p, v in s.values.get("interest_expense", {}).items() if p.period_type == "FY"]
    assert vals
    raw = {(f.period_end, f.accession_number): f.value for f in facts("CHTR")
           if f.tag == "InterestIncomeExpenseNonoperatingNet" and f.period_start is not None}
    for v in vals:
        assert v.value > 0
        if any(t.endswith("InterestIncomeExpenseNonoperatingNet") for t in v.tags):
            assert -v.value in raw.values()


def test_cash_fallback_not_used_when_short_term_investments_exist():
    """MSFT 有短期投资标签：现金 + 短投不能退化成只有现金。"""
    s = standardize(list(facts("MSFT")))
    assert s.values.get("cash_and_short_term_investments")
    for v in s.values["cash_and_short_term_investments"].values():
        assert not (len(v.tags) == 1 and v.tags[0].endswith("CashAndCashEquivalentsAtCarryingValue"))


# ---------------------------------------------------------------- 市场数据：FRED / Damodaran


def test_fred_csv_parse_in_decimal():
    pts = parse_fred_csv((FIX / "fred_BAMLC0A4CBBB.csv").read_text(encoding="utf-8"))
    assert len(pts) > 500
    assert pts == sorted(pts)
    assert all(0 < v < 0.2 for _, v in pts)  # 小数，不是百分点


def test_spread_ordering_by_rating():
    """同一天的 OAS：AAA < BBB < CCC。"""
    ser = {k: dict(parse_fred_csv((FIX / f"fred_{k}.csv").read_text(encoding="utf-8")))
           for k in ("BAMLC0A1CAAA", "BAMLC0A4CBBB", "BAMLH0A3HYC")}
    common = set.intersection(*(set(v) for v in ser.values()))
    assert common
    for d in sorted(common)[-20:]:
        assert ser["BAMLC0A1CAAA"][d] < ser["BAMLC0A4CBBB"][d] < ser["BAMLH0A3HYC"][d]


@pytest.fixture(scope="module")
def rating_table():
    large, small = parse_ratings_xls((FIX / "ratings.xls").read_bytes())
    return RatingTable(large, small, "", "", datetime.now(UTC), False)


def test_ratings_xls_tables_are_monotonic(rating_table):
    for rows in (rating_table.large, rating_table.small):
        assert len(rows) >= 14
        assert all(cr.to_sp(r.rating) for r in rows)
        ordered = sorted(rows, key=lambda r: r.low)
        for a, b in zip(ordered, ordered[1:]):
            assert b.low == pytest.approx(a.high, abs=1e-4)          # 区间首尾相接
            assert cr.SP_SCALE.index(cr.to_sp(b.rating)) <= cr.SP_SCALE.index(cr.to_sp(a.rating))
            assert b.spread <= a.spread                               # 覆盖倍数越高，利差越低


def test_ratings_lookup_hits_every_band(rating_table):
    for r in rating_table.large:
        mid = (max(r.low, -10) + min(r.high, 100)) / 2
        assert rating_table.lookup(mid, small=False) == r


def test_providers_read_fixture_offline(tmp_path):
    for name in ("fred_BAMLC0A4CBBB.csv", "ratings.xls"):
        (tmp_path / name).write_bytes((FIX / name).read_bytes())
    s = FredSpreadProvider(cache_dir=tmp_path, offline=True).series("BBB")
    assert s.latest is not None and s.rating == "BBB"
    t = DamodaranRatingsProvider(cache_dir=tmp_path, offline=True).table()
    assert t.large and t.small


def test_credit_config_is_complete():
    cfg = credit_config()
    for k in ("oas_series", "shocks", "recovery", "default_triggers", "red_flags", "retail"):
        assert k in cfg, k
    assert set(cfg["oas_series"]) >= {"AAA", "AA", "A", "BBB", "BB", "B", "CCC"}


# ---------------------------------------------------------------- 页面与接口


def test_page_unsupported_for_bank(db_session):
    jpm = _add(db_session, "JPM", with_metrics=False)
    p = credit_page.build_page(db_session, jpm)
    assert p["status"] == "unsupported"
    assert p["reason"] and "disclaimer" not in p


def test_section_info_has_all_modules():
    info = credit_page.section_info()
    for k in ("overview", "bonds", "wall", "ratings", "covenants", "recovery", "stock_vs_bond", "summary", "invest_summary"):
        assert info[k]["data"] and info[k]["read"], k


def test_credit_api_unknown_ticker(client):
    assert client.get("/api/company/ZZZZ/credit").status_code == 404


def test_bond_price_validation(client, db_session):
    _add(db_session, "MSFT")
    r = client.put("/api/company/MSFT/credit/bonds/999999/price", json={"price": 500, "price_date": "2026-01-02"})
    assert r.status_code == 422
    r = client.put("/api/company/MSFT/credit/bonds/999999/price", json={"price": 99, "price_date": "2026-01-02"})
    assert r.status_code == 404


# ---------------------------------------------------------------- 规则文字（用户 2026-12-06 第二轮）：抽象输入，只检验规则


def test_debt_split_from_total_debt_inputs():
    r = MetricValue(metric_id="total_debt", value=10.0, period_type="FY", period_end=date(2025, 12, 31),
                    inputs={"long_term_debt_noncurrent": {"value": 7.0}, "long_term_debt_current": {"value": 2.0},
                            "short_term_borrowings": {"value": 1.0}})
    assert credit_page._debt_split(r) == (3.0, 7.0)
    r.inputs = {"long_term_debt_noncurrent": {"value": 10.0}, "not_reported_treated_as_zero": ["long_term_debt_current"]}
    assert credit_page._debt_split(r) == (0.0, 10.0)


def test_wall_points_peak_and_cover():
    bars = [{"key": k, "label": k, "principal": v} for k, v in
            (("y1", 1.0), ("y2", 4.0), ("y3", 1.0), ("y4", 0.0), ("y5", 2.0), ("after5", 2.0))]
    pts = credit_page.wall_points(bars, 3.0, "FY", {"cash": 2.0})
    assert "y2" in pts[0]["text"]
    assert "y2" in pts[1]["text"] and "y1" not in pts[1]["text"]       # 只有 y2 超过一年 FCF
    assert "2.1 倍" in pts[2]["text"]                                   # (2 + 5×3) / 8


def test_recovery_points_follow_waterfall():
    claims = {"secured": 3.0, "senior_unsecured": 5.0}
    rec = {"ebitda": 1.0, "ebitda_period": "FY", "multiple": {"value": 6.0, "industry": "X"},
           "assumptions": {"admin_claims": 0.0}}
    for s, ev in (("base", 6.0), ("bear", 4.0)):
        w = cr.waterfall(ev, claims, 0.0)
        d = w.as_dict()
        d |= {"by_class": {k: w.recovery(k) for k in claims}, "ebitda_haircut": 0.3, "multiple_haircut": 0.25}
        rec[s] = d
    pts = credit_page.recovery_points(rec)
    assert len(pts) == 4                       # 企业价值 + 两层 + 股东
    assert "悲观情景 $100" in pts[1]["text"]    # Secured 3 全额
    assert "悲观情景 $20" in pts[2]["text"]     # 无担保 (4−3)/5
    assert "什么都剩不下" in pts[3]["text"]


def test_invest_summary_prefers_dominant_bond():
    page = {"stock_vs_bond": {"rows": [
        {"key": "equity", "label": "Stock", "returns": {"bear": -0.5, "base": 0.0, "bull": 0.2}, "expected": -0.08, "max_loss": -0.5},
        {"key": "senior_unsecured", "label": "Senior Unsecured", "returns": {"bear": 0.05, "base": 0.05, "bull": 0.05},
         "expected": 0.05, "max_loss": 0.05}],
        "scenarios": [{"key": k, "label": k, "probability": p, "default": False} for k, p in (("bear", .25), ("base", .5), ("bull", .25))],
        "default_trigger": {"bear_default": False, "reasons": []}, "unavailable_reason": None},
        "overview": {"portfolio": {}, "groups": []}}
    out = credit_page.build_invest_summary(page, {"sp": "AA"}, credit_config())
    assert out["stance"] == "bond" and out["headline"].startswith("Senior Unsecured")
    assert out["points"][0]["text"].startswith("期望 1 年回报")
    page["stock_vs_bond"]["rows"][1] |= {"expected": -0.01, "max_loss": -0.3}
    page["stock_vs_bond"]["rows"][0] |= {"expected": -0.02}
    assert credit_page.build_invest_summary(page, {"sp": "AA"}, credit_config())["stance"] == "neither"
    assert "retail_notes" not in out                                    # 个人投资者门槛并进要点
    out = credit_page.build_invest_summary(page | {"stock_vs_bond": page["stock_vs_bond"]}, {"sp": "AA"}, credit_config())
    assert any(p["text"].startswith("个人投资者") for p in out["points"])


def test_invest_summary_flags_single_winning_scenario():
    page = {"stock_vs_bond": {"rows": [
        {"key": "equity", "label": "Stock", "returns": {"bear": -1.0, "base": -0.5, "bull": 4.0}, "expected": 0.5, "max_loss": -1.0},
        {"key": "secured", "label": "Secured", "returns": {"bear": -0.2, "base": 0.06, "bull": 0.06},
         "expected": -0.005, "max_loss": -0.2}],
        "scenarios": [{"key": k, "label": k.title(), "probability": p, "default": k == "bear"}
                      for k, p in (("bear", .25), ("base", .5), ("bull", .25))],
        "default_trigger": {"bear_default": True, "reasons": ["r"]}, "unavailable_reason": None},
        "overview": {"portfolio": {}, "groups": []}}
    out = credit_page.build_invest_summary(page, {"sp": "B"}, credit_config())
    assert out["stance"] == "mixed"
    p = next(p for p in out["points"] if "全靠" in p["text"])
    assert "+100.0%" in p["why"]                                        # Bull 贡献 0.25 × 4.0


def test_portfolio_reading_refinancing_cost():
    pf = {"price": 90.0, "fair_value": 90e9, "principal": 100e9, "wac": 0.05, "yield": 0.06, "spread": 0.02,
          "treasury": {"column": "10 Yr", "value": 0.04}, "as_of": "2025-12-31"}
    pts = credit_page.portfolio_reading(pf, {})
    assert pts[-1]["text"].startswith("再融资成本高于")
    assert "$100M" in pts[-1]["why"]                                    # (6% − 5%) × $10B
    assert "$2.00B" in pts[1]["why"]                                    # 2% × $100B
