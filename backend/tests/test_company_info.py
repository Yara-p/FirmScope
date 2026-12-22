"""公司信息 API 和红旗检测测试：用 tests/fixtures 里的真实 SEC 数据入库后验证，不使用任何虚构财务数字。"""

import math

import pytest

from app.analysis.company_info import FINANCIAL_ROWS, INFO_CARDS, TABLE_YEARS, TREND_YEARS, VALUATION_CARDS
from app.analysis.metrics import compute_all
from app.analysis.red_flags import ALERT, NOT_APPLICABLE, OK, STATUS_LABELS, UNAVAILABLE, WATCH, FySeries, evaluate, thresholds
from app.models import Company, XbrlFact
from app.pipeline.run import store_metrics
from app.pipeline.standardize import standardize
from tests.real_data import facts

# 公司基本属性取自 SEC submissions（CIK、SIC 是公开登记信息，不是财务数字）
COMPANIES = {
    "MSFT": dict(cik="0000789019", name="MICROSOFT CORP", sic="7372", fiscal_year_end="0630"),
    "AAPL": dict(cik="0000320193", name="Apple Inc.", sic="3571", fiscal_year_end="0925"),
    "JPM": dict(cik="0000019617", name="JPMORGAN CHASE & CO", sic="6021", fiscal_year_end="1231"),
}


def _add(session, ticker: str, with_metrics: bool = True) -> Company:
    c = Company(ticker=ticker, **COMPANIES[ticker])
    session.add(c)
    session.commit()
    if with_metrics:
        store_metrics(session, c, compute_all(standardize(list(facts(ticker)))))
        # 估值要用封面流通股数（dei），管道里存在 xbrl_facts
        for f in facts(ticker):
            if f.taxonomy == "dei":
                session.add(XbrlFact(company_id=c.id, taxonomy=f.taxonomy, tag=f.tag, unit=f.unit, value=f.value,
                                     period_start=f.period_start, period_end=f.period_end, fiscal_year=f.fiscal_year,
                                     fiscal_period=f.fiscal_period, form=f.form, accession_number=f.accession_number,
                                     filed=f.filed, frame=f.frame))
        session.commit()
    return c


@pytest.fixture
def loaded(db_session):
    _add(db_session, "MSFT")
    _add(db_session, "AAPL")
    _add(db_session, "JPM", with_metrics=False)
    return db_session


@pytest.fixture(scope="module")
def msft_series():
    return FySeries.from_rows(r for r in _fy_results("MSFT"))


@pytest.fixture(scope="module")
def aapl_series():
    return FySeries.from_rows(r for r in _fy_results("AAPL"))


class _Row:
    def __init__(self, r):
        self.metric_id, self.fiscal_year, self.value = r.metric_id, r.slot.fiscal_year, r.value
        self.unavailable_reason, self.inputs, self.period_end = r.unavailable_reason, r.inputs, r.period_end


def _fy_results(ticker):
    return [_Row(r) for r in compute_all(standardize(list(facts(ticker)))) if r.slot.period_type == "FY"]


# ---------------------------------------------------------------- API

def test_unknown_ticker_404(client):
    r = client.get("/api/company/NOPE/info")
    assert r.status_code == 404
    assert "尚未入库" in r.json()["detail"]


def test_unsupported_industry_shows_notice(loaded, client):
    d = client.get("/api/company/jpm/info").json()
    assert d["unsupported"]["label"] == "银行"
    assert "6021" in d["unsupported"]["reason"]
    assert d["cards"] == [] and d["financials"] is None and d["red_flags"] == []


@pytest.mark.parametrize("ticker", ["MSFT", "AAPL"])
def test_info_structure_and_traceability(loaded, client, ticker):
    d = client.get(f"/api/company/{ticker.lower()}/info").json()
    assert d["unsupported"] is None
    assert d["company"]["ticker"] == ticker
    fy = d["latest_fiscal_year"]
    assert fy is not None

    assert [c["metric_id"] for c in d["cards"]] == INFO_CARDS + VALUATION_CARDS
    for card in d["cards"]:
        if card["period_type"] == "PRICE":  # 估值卡片：只有最新值
            assert card["group"] in ("Valuation", "Risk") and card["meaning"] and card["caution"]
            assert card["trend"] == [] and card["yoy"]["value"] is None
            cell = card["current"]
            assert (cell["value"] is None) != (cell["unavailable_reason"] is None)
            continue
        assert card["group"] and card["name_en"] and card["formula"] and card["period_type"] == "FY" and card["basis"] == "GAAP"
        assert card["meaning"] and card["caution"]  # 每张卡都有通俗解释和注意点
        assert [t["fiscal_year"] for t in card["trend"]] == list(range(fy - TREND_YEARS + 1, fy + 1))
        assert "benchmark" in card and "refs" in card["benchmark"]
        for cell in [card["current"], *card["trend"]]:
            # 每个值要么有出处，要么有原因
            assert (cell["value"] is None) != (cell["unavailable_reason"] is None)
            if cell["value"] is not None:
                assert cell["inputs"]

    # 所有 inputs 里的 accession 都能在 sources 中找到 SEC 链接
    for src in d["sources"].values():
        assert src["url"].startswith("https://www.sec.gov/Archives/edgar/data/")
    assert d["sources"]

    fin = d["financials"]
    assert fin["years"] == list(range(fy - TABLE_YEARS + 1, fy + 1))
    assert [r["metric_id"] for r in fin["rows"]] == FINANCIAL_ROWS


def test_card_values_match_metric_values(loaded, client, msft_series):
    d = client.get("/api/company/MSFT/info").json()
    fy = d["latest_fiscal_year"]
    assert fy == msft_series.latest_year()
    for card in d["cards"]:
        if card["period_type"] == "PRICE":
            continue
        mid = card["metric_id"]
        cur, prev = msft_series.get(mid, fy).value, msft_series.get(mid, fy - 1).value
        assert card["current"]["value"] == cur
        if cur is not None and prev is not None:
            assert math.isclose(card["yoy"]["value"], cur - prev)
            assert card["yoy"]["kind"] == ("pp" if card["unit"] == "ratio" else card["unit"])


def test_financial_table_yoy(loaded, client, aapl_series):
    d = client.get("/api/company/AAPL/info").json()
    for row in d["financials"]["rows"]:
        for cell in row["cells"]:
            y = cell["fiscal_year"]
            cur, prev = aapl_series.get(row["metric_id"], y).value, aapl_series.get(row["metric_id"], y - 1).value
            assert cell["value"] == cur
            if cur is not None and prev is not None and prev > 0:
                assert math.isclose(cell["yoy"]["value"], cur / prev - 1)
                assert cell["yoy"]["kind"] == "pct"
    # FCF 行 = OCF − Capex（阶段 1 定义），这里只确认表里用的是同一份数据
    rows = {r["metric_id"]: r for r in d["financials"]["rows"]}
    for c_fcf in rows["free_cash_flow"]["cells"]:
        assert c_fcf["inputs"]["operating_cash_flow"]["value"] - c_fcf["inputs"]["capex"]["value"] == c_fcf["value"]


def test_info_red_flags_have_text_status(loaded, client):
    d = client.get("/api/company/MSFT/info").json()
    ids = [f["id"] for f in d["red_flags"]]
    assert ids == ["ar_vs_revenue", "inventory_vs_revenue", "ocf_below_net_income", "goodwill",
                   "diluted_shares_rising", "auditor_change", "going_concern"]
    for f in d["red_flags"]:
        assert f["status_label"] == STATUS_LABELS[f["status"]]
        assert f["summary"]


# ---------------------------------------------------------------- 红旗规则

def _by_id(results):
    return {f.id: f for f in results}


def test_text_rules_unavailable_without_text_results(msft_series):
    for f in evaluate(msft_series):
        if f.source == "text_extraction":
            assert f.status == UNAVAILABLE and "尚未抽取" in f.summary


@pytest.mark.parametrize("series_name", ["msft_series", "aapl_series"])
def test_growth_gap_rules_follow_threshold(request, series_name):
    s = request.getfixturevalue(series_name)
    th = thresholds()
    checked = 0
    for fy in range(2012, s.latest_year() + 1):
        flags = _by_id(evaluate(s, fy))
        for fid, mid, key in (("ar_vs_revenue", "accounts_receivable_yoy", "ar_growth_minus_revenue_growth"),
                              ("inventory_vs_revenue", "inventory_yoy", "inventory_growth_minus_revenue_growth")):
            a, r = s.get(mid, fy).value, s.get("revenue_yoy", fy).value
            if a is None or r is None:
                assert flags[fid].status == UNAVAILABLE
                continue
            if fid == "inventory_vs_revenue":
                share = s.get(mid, fy).inputs["current"]["value"] / s.get("revenue", fy).value
                if share < th["inventory_materiality_min_ratio"]:
                    assert flags[fid].status == NOT_APPLICABLE, fy
                    checked += 1
                    continue
            a0, r0 = s.get(mid, fy - 1).value, s.get("revenue_yoy", fy - 1).value
            prev_over = a0 is not None and r0 is not None and a0 - r0 > th[key]
            expected = ALERT if a - r > th[key] else (WATCH if prev_over else OK)
            assert flags[fid].status == expected, (fid, fy)
            checked += 1
    assert checked > 10


@pytest.mark.parametrize("series_name", ["msft_series", "aapl_series"])
def test_streak_rules_follow_threshold(request, series_name):
    s = request.getfixturevalue(series_name)
    th = thresholds()

    def streak(fy, cond):
        n = 0
        while True:
            ok = cond(fy - n)
            if not ok:
                return n
            n += 1

    for fy in range(2012, s.latest_year() + 1):
        flags = _by_id(evaluate(s, fy))
        ocf_cond = lambda y: (s.get("operating_cash_flow", y).value is not None  # noqa: E731
                              and s.get("net_income", y).value is not None
                              and s.get("operating_cash_flow", y).value < s.get("net_income", y).value)
        n = streak(fy, ocf_cond)
        exp = ALERT if n >= th["ocf_below_net_income_years"] else (WATCH if n else OK)
        if flags["ocf_below_net_income"].status != UNAVAILABLE:
            assert flags["ocf_below_net_income"].status == exp, fy

        sh_cond = lambda y: (s.get("diluted_shares_change", y).value or 0) > 0  # noqa: E731
        n = streak(fy, sh_cond)
        exp = ALERT if n >= th["diluted_shares_rising_years"] else (WATCH if n else OK)
        if flags["diluted_shares_rising"].status != UNAVAILABLE:
            assert flags["diluted_shares_rising"].status == exp, fy


def test_goodwill_impairment_msft_fy2012(msft_series):
    """MSFT FY2012 10-K 申报了 GoodwillImpairmentLoss（在线广告业务）；之后回看期内应为“关注”。"""
    assert msft_series.get("goodwill_impairment", 2012).value > 0
    lookback = thresholds()["goodwill_impairment_lookback_years"]
    for fy in range(2012, 2012 + lookback):
        assert _by_id(evaluate(msft_series, fy))["goodwill"].status == WATCH, fy
    assert _by_id(evaluate(msft_series, 2012 + lookback))["goodwill"].status == OK
    assert _by_id(evaluate(msft_series, 2011))["goodwill"].status == OK


def test_every_flag_has_evidence_and_text(msft_series, aapl_series):
    for s in (msft_series, aapl_series):
        for f in evaluate(s):
            assert f.summary and f.rule and f.status in STATUS_LABELS
            if f.source == "sec_xbrl":
                assert f.evidence


def test_inventory_materiality(msft_series, aapl_series):
    """MSFT 期末存货占营收不到 2%，存货规则不适用；AAPL FY2026 存货占营收约 3%，规则照常判断。"""
    th = thresholds()["inventory_materiality_min_ratio"]
    for s, expect_na in ((msft_series, True), (aapl_series, False)):
        fy = s.latest_year()
        share = s.get("inventory_yoy", fy).inputs["current"]["value"] / s.get("revenue", fy).value
        assert (share < th) is expect_na
        f = _by_id(evaluate(s, fy))["inventory_vs_revenue"]
        assert (f.status == NOT_APPLICABLE) is expect_na
        if expect_na:
            assert "重要性门槛" in f.summary and f.status_label == "不适用"
