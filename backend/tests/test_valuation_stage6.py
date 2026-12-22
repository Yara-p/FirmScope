"""阶段 6：DCF、反推增长、历史倍数、策略、投资逻辑、API。

全部用真实数据：SEC companyfacts 子集（tests/fixtures）、录制的 Alpha Vantage 月度股价、
财政部国债收益率 CSV 和 Damodaran ERPbymonth.xlsx / wacc.xls 原文件（tests/fixtures/rates、benchmarks）。
测试只核对公式和规则（用独立的方式重算），不写入任何虚构财务数字。
"""

from __future__ import annotations

import csv
import json
import math
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from app.analysis import dcf, strategies, theses
from app.analysis.benchmarks import company_value, context_for_company
from app.analysis.valuation import compute_valuation
from app.analysis.valuation_history import detect_splits, multiples_history, split_factor_after, week52
from app.analysis.valuation_page import build_page
from app.data_sources.alphavantage import parse_monthly
from app.data_sources.rates import damodaran_wacc_riskfree, parse_erp_xlsx, parse_treasury_csv
from app.models import ThesisCheck
from app.pipeline.benchmarks import import_damodaran
from tests.test_company_info import _add

FIX = Path(__file__).parent / "fixtures"
D_DIR = FIX / "benchmarks" / "damodaran" / "2026"
RATES = FIX / "rates"
PRICES = FIX / "prices" / "alphavantage" / "monthly_adjusted"


def _series(ticker):
    return parse_monthly(json.loads((PRICES / f"{ticker}.json").read_text(encoding="utf-8")), ticker,
                         datetime.now(UTC))


@pytest.fixture
def env(db_session, monkeypatch):
    import_damodaran(db_session, "2026", folder=D_DIR)
    monkeypatch.setattr(dcf, "wacc_file", lambda period: D_DIR / "wacc.xls")
    msft = _add(db_session, "MSFT")
    _add(db_session, "JPM", with_metrics=False)
    return db_session, msft


# ---------------------------------------------------------------- 数据源


def test_treasury_csv_latest_10y_matches_file():
    text = (RATES / "treasury_2026.csv").read_text(encoding="utf-8-sig")
    day, v = parse_treasury_csv(text, "10 Yr")
    rows = list(csv.DictReader(text.splitlines()))
    latest = max(rows, key=lambda r: datetime.strptime(r["Date"], "%m/%d/%Y"))
    assert day == datetime.strptime(latest["Date"], "%m/%d/%Y").date()
    assert math.isclose(v, float(latest["10 Yr"]) / 100)


def test_erp_latest_month_and_column():
    import openpyxl
    content = (RATES / "ERPbymonth.xlsx").read_bytes()
    day, v = parse_erp_xlsx(content, "Historical ERP", "ERP (T12 m with sustainable payout)")
    wb = openpyxl.load_workbook(RATES / "ERPbymonth.xlsx", read_only=True, data_only=True)
    rows = list(wb["Historical ERP"].iter_rows(values_only=True))
    ci = list(rows[0]).index("ERP (T12 m with sustainable payout)")
    last = max((r for r in rows[1:] if isinstance(r[0], datetime) and isinstance(r[ci], (int, float))),
               key=lambda r: r[0])
    assert day == last[0].date() and v == last[ci]


def test_wacc_xls_header_riskfree():
    v = damodaran_wacc_riskfree(D_DIR / "wacc.xls")
    assert v is not None and 0 < v < 0.2


# ---------------------------------------------------------------- 拆股识别 / 历史倍数


def test_detect_splits_aapl_known_splits():
    s = _series("AAPL")
    splits = dict(detect_splits(s.bars))
    # 苹果 2014-06 1 拆 7、2020-08 1 拆 4（公司公告）
    assert splits.get(date(2014, 6, 30)) == 7.0
    assert splits.get(date(2020, 8, 31)) == 4.0
    assert split_factor_after(list(splits.items()), date(2014, 5, 30)) == 28.0


def test_history_pe_matches_month_end_formula(env):
    session, msft = env
    s = _series("MSFT")
    h = multiples_history(session, msft, s, months=60, min_months=24, band=(0.1, 0.9))
    pts = h["metrics"]["pe"]["points"]
    assert len(pts) >= 24
    # 抽查最后一个月：close × 当时最新封面股数 / 当时最新 TTM Net Income
    from app.analysis.valuation_history import _asof, _cover_shares, _metric_points
    last = pts[-1]
    d = date.fromisoformat(last["date"])
    bar = next(b for b in s.bars if b.day == d)
    shares = [v for c, v in _cover_shares(session, msft) if c <= d][-1]
    ni = _asof(_metric_points(session, msft, "net_income"), d)
    assert math.isclose(last["value"], bar.close * shares / ni.value)
    st = h["metrics"]["pe"]["stats"]
    assert st["min"] <= st["low"] <= st["median"] <= st["high"] <= st["max"]


def test_week52_uses_last_12_bars():
    s = _series("MSFT")
    w = week52(s, 12)
    bars = s.bars[-12:]
    assert w["high"] == max(b.high for b in bars) and w["low"] == min(b.low for b in bars)


# ---------------------------------------------------------------- DCF


def _independent_dcf(rev, g, m, w, tg, nd, sh, years=10, hg=5):
    """与 dcf.run_dcf 独立的写法：先列出每年增速，再逐年折现。"""
    gs = [g] * hg + [g + (tg - g) * k / (years - hg) for k in range(1, years - hg + 1)]
    revs, r = [], rev
    for x in gs:
        r *= 1 + x
        revs.append(r)
    pv = sum(rv * m / (1 + w) ** (i + 1) for i, rv in enumerate(revs))
    tv = revs[-1] * m * (1 + tg) / (w - tg) / (1 + w) ** years
    return (pv + tv - nd) / sh


def test_dcf_defaults_and_value_follow_rules(env):
    session, msft = env
    ctx = context_for_company(session, msft)
    val = compute_valuation(session, msft)
    mcap = val["metrics"]["market_cap"]["value"]
    d = dcf.default_assumptions(session, msft, ctx, market_cap=mcap, deduct_sbc=True)
    sc, src = d["scenarios"], d["sources"]
    cands = [c["value"] for c in src["growth"]["candidates"]]
    assert len(cands) == 2
    cap, floor = dcf.dcf_config()["dcf"]["growth_cap"], dcf.dcf_config()["dcf"]["growth_floor"]
    clamp = lambda x: min(max(x, floor), cap)  # noqa: E731
    # 一致预期（录制的 Alpha Vantage EARNINGS_ESTIMATES）：(预期营收 / 最新财年实际营收)^(1/n) − 1
    cons = src["growth"]["consensus"]
    assert cons["growth"] is not None, cons.get("unavailable_reason")
    n = cons["years"]
    assert 1 <= n <= dcf.dcf_config()["dcf"]["consensus_years"]
    est = next(e for e in cons["estimates"] if e["years_ahead"] == n)
    rev_fy = cons["actual"]["revenue"]
    assert math.isclose(cons["growth"]["base"], (est["revenue_avg"] / rev_fy) ** (1 / n) - 1)
    assert math.isclose(cons["growth"]["bear"], (est["revenue_low"] / rev_fy) ** (1 / n) - 1)
    assert math.isclose(cons["growth"]["bull"], (est["revenue_high"] / rev_fy) ** (1 / n) - 1)
    hg = dcf.dcf_config()["dcf"]["high_growth_years"]
    long = {"bear": min(cands), "base": sum(cands) / 2, "bull": max(cands)}
    for k in dcf.SCENARIOS:
        assert math.isclose(sc[k]["growth"], clamp(n / hg * cons["growth"][k] + (hg - n) / hg * long[k]))
    # FCF Margin：Q1 / 中位数 / Q3（线性插值）
    hist = sorted(h["value"] for h in src["fcf_margin"]["history"])
    for h in src["fcf_margin"]["history"]:
        assert math.isclose(h["value"], h["fcf_margin"] - h["sbc_to_revenue"])

    def q(p):
        pos = (len(hist) - 1) * p
        i = int(pos)
        return hist[i] + (hist[min(i + 1, len(hist) - 1)] - hist[i]) * (pos - i)
    assert math.isclose(sc["base"]["fcf_margin"], q(0.5))
    assert math.isclose(sc["bear"]["fcf_margin"], q(0.25)) and math.isclose(sc["bull"]["fcf_margin"], q(0.75))
    # WACC = Ke·E/(D+E) + Kd(1−t)·D/(D+E)
    w = src["wacc"]
    i = w["inputs"]
    ke = i["risk_free"]["value"] + i["beta"]["value"] * i["erp"]["value"]
    kd = i["risk_free"]["value"] + i["industry_cost_of_debt"]["value"] - i["damodaran_riskfree"]
    wd = i["total_debt"]["value"] / (i["total_debt"]["value"] + mcap)
    assert math.isclose(w["value"], ke * (1 - wd) + kd * (1 - i["marginal_tax_rate"]) * wd)
    shift = dcf.dcf_config()["wacc"]["scenario_shift"]
    assert math.isclose(sc["bear"]["wacc"] - sc["base"]["wacc"], shift)
    assert sc["base"]["terminal_growth"] == min(i["risk_free"]["value"], dcf.dcf_config()["dcf"]["terminal_growth_cap"])

    rev, nd = company_value(session, msft, "revenue"), company_value(session, msft, "net_debt")
    sh = val["shares"]["value"]
    b = sc["base"]
    r = dcf.run_dcf(rev["value"], b["growth"], b["fcf_margin"], b["wacc"], b["terminal_growth"], net_debt=nd["value"],
                    shares=sh)
    assert math.isclose(r.per_share, _independent_dcf(rev["value"], b["growth"], b["fcf_margin"], b["wacc"],
                                                      b["terminal_growth"], nd["value"], sh), rel_tol=1e-9)
    # 反推增长：用求出的增速再算一遍应回到目标价
    price = val["price"]["close"]
    g = dcf.solve_growth(price, rev["value"], b["fcf_margin"], b["wacc"], b["terminal_growth"], net_debt=nd["value"],
                         shares=sh, lo=-0.5, hi=1.0)
    assert g is not None
    back = dcf.run_dcf(rev["value"], g, b["fcf_margin"], b["wacc"], b["terminal_growth"], net_debt=nd["value"], shares=sh)
    assert math.isclose(back.per_share, price, rel_tol=1e-5)


def test_dcf_rejects_wacc_below_terminal_growth():
    with pytest.raises(ValueError):
        dcf.run_dcf(1.0, 0.0, 0.1, 0.02, 0.025, net_debt=0.0, shares=1.0)


def test_dcf_weighted_uses_probabilities(env):
    """“买股还是买债”仍用三个情景按概率加权。"""
    session, msft = env
    p = build_page(session, msft)
    d = p["dcf"]
    probs = {s: d["scenarios"][s]["params"]["probability"] for s in dcf.SCENARIOS}
    expect = sum(d["scenarios"][s]["per_share"] * probs[s] for s in dcf.SCENARIOS) / sum(probs.values())
    assert math.isclose(d["weighted"], expect)


def test_dcf_vector_matches_scalar_and_simulation_rules(env):
    session, msft = env
    d = build_page(session, msft)["dcf"]
    sc = {s: d["scenarios"][s]["params"] for s in dcf.SCENARIOS}
    rev = d["base_inputs"]["revenue"]["value"]
    nd = d["base_inputs"]["net_debt"]["value"]
    sh = d["base_inputs"]["shares_outstanding"]["value"]
    import numpy as np
    for s in dcf.SCENARIOS:   # 向量版与逐年版公式一致
        p = sc[s]
        v = dcf.dcf_vector(rev, np.array([p["growth"]]), np.array([p["fcf_margin"]]), np.array([p["wacc"]]),
                           np.array([p["terminal_growth"]]), net_debt=nd, shares=sh, years=10, high_growth_years=5)
        assert math.isclose(float(v[0]), d["scenarios"][s]["per_share"], rel_tol=1e-9)
    dist = d["distribution"]
    assert dist["unavailable_reason"] is None
    assert dist["p10"] <= dist["p50"] <= dist["p90"]
    lo = min(d["scenarios"][s]["per_share"] for s in dcf.SCENARIOS)
    hi = max(d["scenarios"][s]["per_share"] for s in dcf.SCENARIOS)
    assert lo <= dist["p10"] and dist["p90"] <= hi   # 分位数在极端组合之内
    assert sum(dist["histogram"]["counts"]) == dist["n_valid"]
    price = d["price"]
    # 固定种子：再算一遍结果相同；现价百分位 = 低于现价的比例
    again = dcf.simulate(sc, revenue0=rev, net_debt=nd, shares=sh, price=price, n=dist["n"], seed=dist["seed"],
                         years=10, high_growth_years=5)
    assert again["p50"] == dist["p50"]
    assert math.isclose(dist["price_percentile"] + dist["price_share_above"], 1.0)
    # 三个情景参数相同 → 分布退化成一个点
    same = {s: dict(sc["base"]) for s in dcf.SCENARIOS}
    one = dcf.simulate(same, revenue0=rev, net_debt=nd, shares=sh, price=price, n=100, seed=1, years=10,
                       high_growth_years=5)
    assert math.isclose(one["p10"], one["p90"]) and math.isclose(one["p50"], d["scenarios"]["base"]["per_share"])
    # 龙卷风：一次只动一个参数，按影响从大到小
    t = d["tornado"]
    assert [r["spread"] for r in t] == sorted((r["spread"] for r in t), reverse=True)
    g = next(r for r in t if r["param"] == "growth")
    assert math.isclose(g["value_at_low"], dcf.run_dcf(rev, g["low_input"], sc["base"]["fcf_margin"], sc["base"]["wacc"],
                                                       sc["base"]["terminal_growth"], net_debt=nd, shares=sh).per_share)


def test_estimates_parse_only_fiscal_years():
    from app.data_sources.alphavantage import parse_estimates
    raw = json.loads((FIX / "prices" / "alphavantage" / "earnings_estimates" / "MSFT.json").read_text(encoding="utf-8"))
    e = parse_estimates(raw, "MSFT", datetime.now(UTC))
    fy = [r for r in raw["estimates"] if r["horizon"] == "fiscal year"]
    assert len(e.annual) == len(fy) and [a.fiscal_year_end for a in e.annual] == sorted(a.fiscal_year_end for a in e.annual)
    a = e.annual[0]
    src = next(r for r in fy if r["date"] == a.fiscal_year_end.isoformat())
    assert a.revenue_avg == float(src["revenue_estimate_average"]) and "apikey" not in e.url


# ---------------------------------------------------------------- 策略


def test_judge_partial_and_verdict():
    assert strategies.judge(0.16, ">=", 0.15, 0.1) == "pass"
    assert strategies.judge(0.14, ">=", 0.15, 0.1) == "partial"
    assert strategies.judge(0.10, ">=", 0.15, 0.1) == "fail"
    mk = lambda *st: [{"status": s, "name_en": s} for s in st]  # noqa: E731
    assert strategies.verdict(mk("pass", "pass", "pass"))[0] == "match"
    assert strategies.verdict(mk("pass", "partial", "fail"))[0] == "partial"
    assert strategies.verdict(mk("fail", "partial", "fail"))[0] == "mismatch"
    assert strategies.verdict(mk("pass", "na", "na"))[0] == "na"


def test_strategy_override_custom_and_reset(env):
    session, _ = env
    builtin = strategies.list_strategies(session)
    keys = [s["key"] for s in builtin]
    assert keys[:10] == ["value", "quality", "garp", "growth", "magic_formula", "shareholder", "dividend",
                         "low_volatility", "momentum", "contrarian"]
    assert all(s["theory"] and s["description"] and s["name_zh"] for s in builtin[:10])
    q = next(s for s in builtin if s["key"] == "quality")
    crit = [dict(c) for c in q["criteria"]]
    crit[0]["threshold"] = 0.2
    strategies.save_strategy(session, "quality", q["name"], q["question"], crit)
    q2 = next(s for s in strategies.list_strategies(session) if s["key"] == "quality")
    assert q2["customized"] and q2["criteria"][0]["threshold"] == 0.2
    key = strategies.save_strategy(session, None, "My test", "?", [{"metric": "roic", "op": ">=", "threshold": 0.1}])
    assert key.startswith("custom-") and any(s["key"] == key for s in strategies.list_strategies(session))
    with pytest.raises(ValueError):
        strategies.save_strategy(session, None, "bad", "", [{"metric": "nope", "op": ">=", "threshold": 1}])
    assert strategies.delete_strategy(session, "quality")
    q3 = next(s for s in strategies.list_strategies(session) if s["key"] == "quality")
    assert not q3["customized"] and q3["criteria"] == q["criteria"]


def test_strategies_on_page_have_reasons(env):
    session, msft = env
    p = build_page(session, msft)
    for s in p["strategies"]:
        for r in s["results"]:
            assert (r["status"] == "na") == (r["unavailable_reason"] is not None), (s["key"], r["metric"])


# ---------------------------------------------------------------- 投资逻辑


def test_thesis_status_rules():
    cfg = {"watch_band": 0.1, "adverse_periods": 2}
    assert theses.status_for(0.30, ">=", 0.20, [], cfg)[0] == "pass"
    assert theses.status_for(0.21, ">=", 0.20, [], cfg)[0] == "watch"
    assert theses.status_for(0.19, ">=", 0.20, [], cfg)[0] == "fail"
    assert theses.status_for(0.30, ">=", 0.20, [0.40, 0.35], cfg)[0] == "watch"   # 连续两期下降
    assert theses.status_for(0.30, "<=", 0.50, [0.20, 0.25], cfg)[0] == "watch"   # 连续两期上升
    assert theses.status_for(0.30, ">=", 0.20, [0.40, 0.28], cfg)[0] == "pass"


def test_thesis_backfill_and_record(env):
    session, msft = env
    t = theses.create(session, msft, "毛利率保持高位", "gross_margin", ">=", 0.6)
    checks = session.query(ThesisCheck).filter_by(thesis_id=t.id).all()
    assert 1 <= len(checks) <= theses.BACKFILL_PERIODS
    cv = company_value(session, msft, "gross_margin")
    items = theses.evaluate(session, msft, {})
    it = items[0]
    assert it["value"] == cv["value"] and it["status"] in ("pass", "watch", "fail")
    # 价格类指标：实时判断，不存历史
    t2 = theses.create(session, msft, "P/E 不贵", "pe", "<=", 1000.0)
    it2 = next(i for i in theses.evaluate(session, msft, {"pe": {"value": 30.0, "label": "x"}}) if i["id"] == t2.id)
    assert it2["status"] == "pass" and it2["history"] == []
    with pytest.raises(ValueError):
        theses.create(session, msft, "x", "nope", ">=", 1)


# ---------------------------------------------------------------- 指标 / 页面 / API


def test_shareholder_return_coverage_formula(env):
    session, msft = env
    cov = company_value(session, msft, "shareholder_return_coverage")
    if cov is None:
        pytest.skip("夹具缺回购或股息数据")
    fcf, div, rep = (company_value(session, msft, m) for m in ("free_cash_flow", "dividends_paid", "share_repurchases"))
    assert math.isclose(cov["value"], fcf["value"] / (div["value"] + rep["value"]))


def test_page_unsupported_bank(env):
    session, _ = env
    from sqlalchemy import select

    from app.models import Company
    jpm = session.scalars(select(Company).where(Company.ticker == "JPM")).one()
    p = build_page(session, jpm)
    assert p["unsupported_reason"] and p["dcf"] is None and p["strategies"] == []


def test_api_valuation_dcf_override_and_theses(env, client):
    session, msft = env
    r = client.get("/api/company/MSFT/valuation")
    assert r.status_code == 200
    page = r.json()
    from app.analysis.valuation_page import METRIC_GROUPS
    assert page["disclaimer"] and len(page["metrics"]) == sum(len(g["metrics"]) for g in METRIC_GROUPS)
    assert set(page["sections"]) >= {"metrics", "strategies", "dcf", "range", "implied", "theses", "summary"}
    assert all(page["sections"]["metrics"][k] for k in ("data", "method", "result", "read"))
    summ = page["summary"]
    assert summ["conclusion"]["headline"] and all("why" in i for k in ("pros", "cons", "divergences", "conditions") for i in summ[k])
    assert all(r.get("explain") for s in page["strategies"] for r in s["results"] if r["status"] != "na")
    assert any(m["reading"]["5y"] for m in page["metrics"])
    assert page["dcf"]["scenarios"]["bear"]["label"] == "Bear" and page["dcf"]["scenarios"]["bear"]["explain"]["premise"]
    base = page["dcf"]["scenarios"]["base"]
    g0 = base["params"]["growth"]
    r = client.put("/api/company/MSFT/valuation/dcf", json={"scenarios": {"base": {"growth": g0 + 0.02}}})
    assert r.status_code == 200
    d = r.json()["dcf"]
    assert math.isclose(d["scenarios"]["base"]["params"]["growth"], g0 + 0.02)
    assert d["overridden"]["base"] == ["growth"] and d["scenarios"]["base"]["per_share"] > base["per_share"]
    assert client.put("/api/company/MSFT/valuation/dcf", json={"scenarios": {"base": {"x": 1}}}).status_code == 400
    d = client.delete("/api/company/MSFT/valuation/dcf").json()["dcf"]
    assert math.isclose(d["scenarios"]["base"]["params"]["growth"], g0)

    r = client.post("/api/company/MSFT/theses", json={"text": "ROIC 高", "metric_id": "roic", "op": ">=", "threshold": 0.15})
    tid = r.json()["id"]
    items = client.get("/api/company/MSFT/valuation").json()["theses"]
    assert items[0]["id"] == tid and items[0]["history"]
    assert client.put(f"/api/company/MSFT/theses/{tid}",
                      json={"text": "ROIC 很高", "metric_id": "roic", "op": ">=", "threshold": 0.3}).status_code == 200
    assert client.delete(f"/api/company/MSFT/theses/{tid}").status_code == 200
    assert client.get("/api/company/MSFT/valuation").json()["theses"] == []
    s = client.get("/api/valuation/strategies").json()
    assert s["strategies"] and s["metrics"]


# ---------------------------------------------------------------- 新增估值指标 / 价格趋势 / 区间判断 / AI 小结


def test_new_valuation_metrics_formulas(env):
    session, msft = env
    from app.analysis.valuation_page import extra_metrics
    val = compute_valuation(session, msft)
    mcap = val["metrics"]["market_cap"]["value"]
    ex = extra_metrics(session, msft, val)
    eq, fcf, oi, nd = (company_value(session, msft, m) for m in ("equity", "free_cash_flow", "operating_income", "net_debt"))
    if eq:
        assert math.isclose(ex["pb"]["value"], mcap / eq["value"])
    if fcf and fcf["value"] > 0:
        assert math.isclose(ex["p_fcf"]["value"], mcap / fcf["value"])
    if oi and nd:
        ev = mcap + nd["value"]
        assert math.isclose(ex["ev_ebit"]["value"], ev / oi["value"])
        assert math.isclose(ex["earnings_yield"]["value"], oi["value"] / ev)


def test_trend_metrics_from_monthly_series():
    from app.analysis.valuation_page import trend_metrics
    series = _series("MSFT")
    bars = series.bars
    w = week52(series, 12)
    t = trend_metrics(series, w, bars[-1].close, None, {"momentum_months": 12, "momentum_skip": 1, "sma_months": 10})
    assert math.isclose(t["momentum_12_1"]["value"], bars[-2].adjusted_close / bars[-13].adjusted_close - 1)
    avg = sum(b.adjusted_close for b in bars[-10:]) / 10
    assert math.isclose(t["price_vs_sma10"]["value"], bars[-1].adjusted_close / avg - 1)
    assert math.isclose(t["drawdown_52w"]["value"], 1 - bars[-1].close / w["high"])
    none = trend_metrics(None, None, None, "无股价", {"momentum_months": 12, "momentum_skip": 1, "sma_months": 10})
    assert all(v["value"] is None and v["unavailable_reason"] == "无股价" for v in none.values())


def test_range_verdict_rules():
    from app.analysis.valuation_page import _range_verdict
    assert _range_verdict(80, 100, 120, False, 0.1)["signal"] == "cheap"
    assert _range_verdict(130, 100, 120, False, 0.1)["signal"] == "expensive"
    assert _range_verdict(110, 100, 120, False, 0.1)["signal"] == "fair"
    assert _range_verdict(95, 100, 100, True, 0.1)["signal"] == "fair"
    assert _range_verdict(50, 100, 100, True, 0.1)["signal"] == "cheap"
    assert _range_verdict(None, 100, 120, False, 0.1) is None


def test_ai_summary_digits_rejected_and_snapshot_rendered(env, monkeypatch):
    from types import SimpleNamespace

    from app.analysis import valuation_ai
    from app.models import Filing
    session, msft = env
    session.add(Filing(company_id=msft.id, accession_number="test-accession-1", form="10-Q",
                       filing_date=date(2026, 1, 1)))
    session.commit()
    page = build_page(session, msft)
    material, values, refs = valuation_ai.build_material(page)
    assert "pe" in values and "[pe]" in material and "strategy:value" in refs

    data = {"valuation": {"headline": "估值低于自身常态",
                          "points": [{"title": "P/E 低位", "tone": "positive", "text": "P/E 为 {pe}，处于 5 年 {pe_pct5y} 分位",
                                      "refs": ["pe", "bogus"]},
                                     {"title": "写了数字", "tone": "negative", "text": "P/E 只有 12 倍", "refs": ["pe"]}]},
            "strategies": {"headline": "{unknown_key}", "points": []}}
    fake = SimpleNamespace(data=data, cache=SimpleNamespace(id=None, model="test-model", prompt_version="v1"),
                           called=True)
    monkeypatch.setattr(valuation_ai, "run_json_task", lambda *a, **k: fake)
    out = valuation_ai.generate(session, msft, page)
    pts = out["valuation"]["points"]
    assert len(pts) == 1 and out["rejected"] == 2 and out["strategies"]["headline"] == ""
    pe_txt = valuation_ai._fmt(values["pe"]["value"], "x")
    assert pe_txt in pts[0]["text"] and "{" not in pts[0]["text"] and pts[0]["refs"] == ["pe"]
    assert build_page(session, msft)["ai_summary"]["valuation"]["headline"] == "估值低于自身常态"


def test_price_signal_rules():
    from app.analysis.valuation_page import _price_signal
    d = {"distribution": {"p50": 100.0, "p90": 150.0}}
    assert _price_signal(d, 79.0, 0.2, None)["label"] == "买入"
    assert _price_signal(d, 120.0, 0.2, None)["label"] == "观望"
    s = _price_signal(d, 151.0, 0.2, None)
    assert s["label"] == "卖出" and s["buy_below"] == 80.0 and s["sell_above"] == 150.0
    assert _price_signal(None, 100.0, 0.2, None)["label"] is None


def test_api_dcf_guide_and_summary_signal(env, client):
    page = client.get("/api/company/MSFT/valuation").json()
    g = page["dcf"]["guide"]
    assert g["what"] and g["sources"] and [s["key"] for s in g["scenarios"]] == ["bear", "base", "bull"]
    assert all(s["meaning"] for s in g["scenarios"])
    if page["dcf"]["distribution"].get("p50") is not None:
        assert g["distribution"]["how"] and g["distribution"]["read"] and g["distribution"]["caveat"]
    sig = page["summary"]["conclusion"]["signal"]
    if page["dcf"]["distribution"].get("p50") is not None and page["price"]:
        assert sig["label"] in ("买入", "观望", "卖出") and sig["buy_below"] < sig["sell_above"]
