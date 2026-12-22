"""阶段 8 数据复核测试。全部用真实数据：SEC companyfacts 子集（tests/fixtures/*_companyfacts_subset.json）、
FMP 录制响应（tests/fixtures/fmp）、Alpha Vantage 录制股价（tests/fixtures/prices）。断言只检查规则判断结果，
不在测试里写任何财务数字。"""

from datetime import date, timedelta

import httpx
import pytest

from app.analysis import source_checks as sc
from app.analysis.metrics import compute_all
from app.data_sources.base import DataUnavailable
from app.data_sources.fmp import FmpNotCovered, FmpProvider
from app.models import Company, SourceCheck
from app.pipeline.run import store_metrics
from app.pipeline.standardize import standardize
from tests.real_data import facts

# 公司基本属性取自 SEC submissions（公开登记信息，不是财务数字）
COMPANIES = {
    "MSFT": dict(cik="0000789019", name="MICROSOFT CORP", sic="7372", fiscal_year_end="0630"),
    "AAPL": dict(cik="0000320193", name="Apple Inc.", sic="3571", fiscal_year_end="0925"),
    "NVDA": dict(cik="0001045810", name="NVIDIA CORP", sic="3674", fiscal_year_end="0131"),
    "CHTR": dict(cik="0001091667", name="CHARTER COMMUNICATIONS, INC. /MO/", sic="4841", fiscal_year_end="1231"),
}


def _load(session, ticker):
    c = Company(ticker=ticker, **COMPANIES[ticker])
    session.add(c)
    session.commit()
    std = standardize(list(facts(ticker)))
    store_metrics(session, c, compute_all(std))
    return c, std


@pytest.fixture
def run(db_session, fixture_fmp):
    def _run(ticker):
        c, std = _load(db_session, ticker)
        rows = sc.run_source_checks(db_session, c, std, today=date(2026, 12, 8))
        return c, std, rows
    return _run


def _by(rows, check_type=None, check_id=None, status=None):
    return [r for r in rows if (check_type is None or r.check_type == check_type)
            and (check_id is None or r.check_id == check_id) and (status is None or r.status == status)]


# ---------------------------------------------------------------- FMP provider

def test_fmp_symbol_not_covered_is_cached_and_raised(tmp_path):
    calls = []

    def handler(request):
        calls.append(request.url)
        # FMP 免费档对不覆盖代码的真实返回文字（2026-12-08 实测）
        return httpx.Response(402, text="Premium Query Parameter: 'Special Endpoint : This value set for 'symbol' "
                                        "is not available under your current subscription please visit our "
                                        "subscription page to upgrade your plan")
    p = FmpProvider(cache_dir=tmp_path, api_key="k", transport=httpx.MockTransport(handler))
    with pytest.raises(FmpNotCovered):
        p.statement("income-statement", "CHTR")
    with pytest.raises(FmpNotCovered):          # 第二次读缓存，不再请求
        p.statement("income-statement", "CHTR")
    assert len(calls) == 1


def test_fmp_errors_never_leak_key(tmp_path):
    def handler(request):
        return httpx.Response(200, json={"Error Message": "Invalid API KEY: secret123"})
    p = FmpProvider(cache_dir=tmp_path, api_key="secret123", transport=httpx.MockTransport(handler))
    with pytest.raises(DataUnavailable) as e:
        p.statement("balance-sheet-statement", "MSFT")
    assert "secret123" not in e.value.reason
    assert not any(tmp_path.rglob("*.json"))     # 错误响应不写缓存


def test_fmp_daily_limit_message(tmp_path):
    p = FmpProvider(cache_dir=tmp_path, api_key="k", transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    with pytest.raises(DataUnavailable, match="250"):
        p.statement("income-statement", "MSFT")


def test_fmp_missing_key(tmp_path, monkeypatch):
    p = FmpProvider(cache_dir=tmp_path, api_key="")
    with pytest.raises(DataUnavailable, match="FMP_API_KEY"):
        p.statement("income-statement", "MSFT")


# ---------------------------------------------------------------- 交叉核对

def test_msft_cross_source_only_da_differs(run):
    """MSFT 报表里的 D&A 行（含 other）用公司自定义标签；SEC 值退回附注 Depreciation + Amortization 之和，
    所以 D&A 和 EBITDA 会与 FMP 不一致（真实差异，标“需要核对”并写明原因），其余科目都应对上。"""
    _, _, rows = run("MSFT")
    xs = _by(rows, "cross_source")
    assert xs
    assert {r.check_id for r in _by(xs, status="mismatch")} <= {"depreciation_amortization", "ebitda"}
    da = [r for r in _by(xs, "cross_source", "depreciation_amortization", "mismatch") if r.period_type == "FY"]
    assert da and all("附注标签相加" in r.reason for r in da)
    # 免费档 5 个财年 + 5 个季度都要对上期间
    assert {r.fiscal_year for r in _by(xs, check_id="revenue") if r.period_type == "FY"}.__len__() == 5
    assert len([r for r in _by(xs, check_id="revenue") if r.period_type == "Q"]) == 5
    assert all(r.status == "ok" for r in _by(xs, check_id="revenue"))


def test_total_debt_difference_explained_by_leases(run):
    _, _, rows = run("MSFT")
    debt = _by(rows, "cross_source", "total_debt")
    assert debt and all(r.status == "basis" for r in debt)
    assert all("租赁" in r.reason for r in debt)


def test_eps_uses_absolute_tolerance(run):
    _, _, rows = run("AAPL")
    eps = _by(rows, "cross_source", "eps_diluted")
    assert eps and all(r.diff_kind == "abs" and r.tolerance == 0.01 for r in eps)
    assert all(abs(r.diff) <= 0.01 + 1e-9 for r in eps if r.status == "ok")


def test_stock_split_is_a_basis_difference(run):
    """NVDA 2024 年拆股：较早财年 SEC 申报为拆股前数值，FMP 追溯调整 → 口径不同，不是需要核对。"""
    _, _, rows = run("NVDA")
    split = [r for r in _by(rows, "cross_source") if r.check_id in ("eps_diluted", "diluted_shares")
             and r.status == "basis"]
    assert split and all("拆股" in r.reason for r in split)
    assert not _by(rows, "cross_source", status="mismatch")


def test_not_covered_symbol(run):
    _, _, rows = run("CHTR")
    cov = _by(rows, "cross_source", "_coverage")
    assert len(cov) == 1 and cov[0].status == "not_covered" and "CHTR" in cov[0].reason
    assert all(r.status in ("not_covered", "unavailable") for r in _by(rows, "price"))   # 夹具里没有 CHTR 的 AV 股价
    assert _by(rows, "internal")          # 内部勾稽照做


def test_quarter_checks_skip_values_sec_does_not_have(run):
    """EPS / 股数不可加，Q4 不能由全年减出：不记一条“暂无”。"""
    _, _, rows = run("MSFT")
    assert not [r for r in rows if r.period_type == "Q" and r.primary_value is None]


# ---------------------------------------------------------------- 股价

def test_price_close_matches_on_same_day(run):
    _, _, rows = run("MSFT")
    px = _by(rows, "price")
    assert len(px) == 2 and all(r.status == "ok" for r in px)
    assert all(r.primary_source == "alphavantage" and r.compare_source == "fmp" for r in px)


# ---------------------------------------------------------------- 内部勾稽

@pytest.mark.parametrize("ticker", ["MSFT", "AAPL"])
def test_internal_reconciliations_hold(run, ticker):
    _, _, rows = run(ticker)
    ids = {r.check_id.split(":")[0] for r in _by(rows, "internal")}
    assert {"balance_sheet", "quarter_sum", "gross_profit_calc", "eps_calc"} <= ids
    assert not _by(rows, "internal", status="mismatch")


def test_quarter_sum_skips_trivial_q4(run):
    """Q4 = 全年 − 前三季时合计必然相等，不能算作一次核对。"""
    _, std, rows = run("MSFT")
    for r in _by(rows, "internal"):
        if r.check_id.startswith("quarter_sum:"):
            assert r.details["methods"][3] != "fy_minus_q123"


# ---------------------------------------------------------------- 卡片摘要

def test_ratio_card_inherits_input_checks(run, db_session):
    c, _, rows = run("MSFT")
    index = sc.card_check_index(rows, {})
    from app.models import MetricValue
    gm = db_session.query(MetricValue).filter_by(company_id=c.id, metric_id="gross_margin", period_type="FY") \
        .order_by(MetricValue.fiscal_year.desc()).first()
    out = sc.card_check(index, "gross_margin", gm.fiscal_year, gm.inputs, None)
    assert out["status"] == "ok" and {i["check_id"] for i in out["items"]} == {"gross_profit", "revenue"}
    # Goodwill / Assets：Goodwill 没有和 FMP 比较 → 不显示图标，原因写在 note
    gw = db_session.query(MetricValue).filter_by(company_id=c.id, metric_id="goodwill_to_assets", period_type="FY") \
        .order_by(MetricValue.fiscal_year.desc()).first()
    out = sc.card_check(index, "goodwill_to_assets", gw.fiscal_year, gw.inputs, None, {"goodwill": "Goodwill"})
    assert out["status"] is None and "Goodwill" in out["note"]
    # 增速：current / base → 本年和上年的 Revenue 都要核对过
    yoy = db_session.query(MetricValue).filter_by(company_id=c.id, metric_id="revenue_yoy", period_type="FY") \
        .order_by(MetricValue.fiscal_year.desc()).first()
    out = sc.card_check(index, "revenue_yoy", yoy.fiscal_year, yoy.inputs, None)
    assert out["status"] == "ok" and {i["fiscal_year"] for i in out["items"]} == {yoy.fiscal_year, yoy.fiscal_year - 1}


def test_line_item_without_fmp_period_has_note(run):
    _, _, rows = run("MSFT")
    out = sc.card_check(sc.card_check_index(rows, {}), "revenue", 2015, None, None)
    assert out["status"] is None and "5 个财年" in out["note"]


# ---------------------------------------------------------------- 新鲜度

def test_trading_days_between():
    assert sc.trading_days_between(date(2026, 12, 4), date(2026, 12, 7)) == 1    # 周五 → 周一
    assert sc.trading_days_between(date(2026, 12, 7), date(2026, 12, 7)) == 0
    assert sc.trading_days_between(date(2026, 12, 1), date(2026, 12, 8)) == 5


def test_price_freshness(run, db_session, fixture_prices):
    c, _, _ = run("MSFT")
    last = fixture_prices.monthly("MSFT").last_refreshed
    fresh = {f["key"]: f for f in sc.freshness(db_session, c, today=last + timedelta(days=1))}
    assert fresh["price"]["status"] == "ok"
    stale = {f["key"]: f for f in sc.freshness(db_session, c, today=last + timedelta(days=14))}
    assert stale["price"]["status"] == "stale"


def test_quarter_index():
    assert sc._quarter_index("2026Q2") == 2026 * 4 + 1
    assert sc._quarter_index("bad") is None


# ---------------------------------------------------------------- 存储与 API

def test_rerun_replaces_rows(run, db_session):
    c, std, rows = run("MSFT")
    n = db_session.query(SourceCheck).filter_by(company_id=c.id).count()
    sc.run_source_checks(db_session, c, std, today=date(2026, 12, 8))
    assert db_session.query(SourceCheck).filter_by(company_id=c.id).count() == n


def test_checks_api(client, db_session):
    c, std = _load(db_session, "MSFT")
    sc.run_source_checks(db_session, c, std, today=date(2026, 12, 8))
    r = client.get("/api/company/MSFT/checks")
    assert r.status_code == 200
    body = r.json()
    assert body["cross_source"] and body["price"] and body["internal"] and body["freshness"]
    assert set(body["counts"]) <= {"ok", "basis", "mismatch", "unavailable", "not_covered"}
    row = next(x for x in body["cross_source"] if x["check_id"] == "total_debt")
    assert row["status_label"] == "口径不同" and row["compare_source"] == "FMP"


def test_company_info_cards_carry_check(client, db_session):
    c, std = _load(db_session, "MSFT")
    sc.run_source_checks(db_session, c, std, today=date(2026, 12, 8))
    body = client.get("/api/company/MSFT/info").json()
    gm = next(x for x in body["cards"] if x["metric_id"] == "gross_margin")
    assert gm["check"]["status"] == "ok"
    rev = next(x for x in body["financials"]["rows"] if x["metric_id"] == "revenue")
    assert all(cell["check"]["status"] == "ok" for cell in rev["cells"])
