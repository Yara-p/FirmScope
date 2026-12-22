"""阶段 5：行业基准导入、公司 vs 行业比较、行业页、搜索、收藏。

夹具是真实 Damodaran / Census QFR 文件的子集（scripts/make_benchmark_fixtures.py 生成，未改数值），
公司数据是 tests/fixtures 里的真实 SEC companyfacts 子集。不使用任何虚构财务数字。
"""

from pathlib import Path

import pytest
import xlrd

from app.analysis.benchmarks import (
    BAD,
    GOOD,
    NEUTRAL,
    benchmark_refs,
    compare_to_benchmark,
    context_for_company,
    load_stats,
    slugify,
    threshold_fallback,
    thresholds_for,
)
from app.data_sources.benchmarks import (
    benchmarks_config,
    parse_damodaran_members,
    parse_damodaran_xls,
    parse_qfr,
    qfr_industry_for_sic,
    qfr_stat_rows,
)
from app.models import Company, IndustryMember, IndustryStat
from app.pipeline.benchmarks import import_damodaran, import_qfr
from tests.test_company_info import _add

FIX = Path(__file__).resolve().parent / "fixtures" / "benchmarks"
D_DIR, Q_DIR = FIX / "damodaran" / "2026", FIX / "qfr" / "2026Q2"
SOFTWARE = "Software (System & Application)"


def _cell(file: str, industry: str, column: str) -> float:
    """直接从原文件读一个单元格，作为解析结果的对照。"""
    sh = [s for s in xlrd.open_workbook(str(D_DIR / file)).sheets() if s.name != "Variables & FAQ"][0]
    header_row = next(r for r in range(sh.nrows) if str(sh.cell_value(r, 0)).strip() == "Industry Name")
    col = [str(v).strip() for v in sh.row_values(header_row)].index(column)
    row = next(r for r in range(header_row + 1, sh.nrows) if sh.cell_value(r, 0) == industry)
    return float(sh.cell_value(row, col))


@pytest.fixture
def imported(db_session, monkeypatch):
    import_damodaran(db_session, "2026", folder=D_DIR)
    import_qfr(db_session, "2026Q2", folder=Q_DIR)
    for t in ("MSFT", "AAPL"):
        _add(db_session, t)
    _add(db_session, "JPM", with_metrics=False)
    from app.api import industry as api

    monkeypatch.setattr(api, "_ticker_table", lambda: ([], "测试不访问 SEC"))
    return db_session


# ---------------------------------------------------------------- 解析


def test_damodaran_parse_matches_source_cells():
    spec = benchmarks_config()["damodaran"]["datasets"]["margin.xls"]
    parsed = parse_damodaran_xls(D_DIR / "margin.xls", spec, "2026")
    assert parsed.published_on is not None and parsed.published_on.year == 2026
    got = {(r.industry, r.key): r.value for r in parsed.rows}
    assert got[(SOFTWARE, "gross_margin")] == _cell("margin.xls", SOFTWARE, "Gross Margin")
    assert got[(SOFTWARE, "operating_margin")] == _cell("margin.xls", SOFTWARE, "Pre-tax Unadjusted Operating Margin")


def test_damodaran_derived_dso():
    spec = benchmarks_config()["damodaran"]["datasets"]["wcdata.xls"]
    rows = {(r.industry, r.key): r for r in parse_damodaran_xls(D_DIR / "wcdata.xls", spec, "2026").rows}
    ar = _cell("wcdata.xls", "Semiconductor", "Acc Rec/ Sales")
    assert rows[("Semiconductor", "dso")].value == pytest.approx(ar * 365)
    assert rows[("Semiconductor", "dso")].unit == "days" and "365" in rows[("Semiconductor", "dso")].label


def _cell_n(file: str, industry: str, column: str, occurrence: int) -> float:
    """同名列中的第 occurrence 个。"""
    sh = [s for s in xlrd.open_workbook(str(D_DIR / file)).sheets() if s.name != "Variables & FAQ"][0]
    header_row = next(r for r in range(sh.nrows) if " ".join(str(sh.cell_value(r, 0)).split()).lower() == "industry name")
    cols = [i for i, v in enumerate(sh.row_values(header_row)) if str(v).strip() == column]
    row = next(r for r in range(header_row + 1, sh.nrows) if sh.cell_value(r, 0) == industry)
    return float(sh.cell_value(row, cols[occurrence - 1]))


def test_damodaran_duplicate_columns_use_occurrence():
    cfg = benchmarks_config()["damodaran"]["datasets"]
    ev = {(r.industry, r.key): r.value for r in parse_damodaran_xls(D_DIR / "vebitda.xls", cfg["vebitda.xls"], "2026").rows}
    assert ev[(SOFTWARE, "ev_ebitda")] == _cell_n("vebitda.xls", SOFTWARE, "EV/EBITDA", 1)  # Only positive EBITDA firms
    assert ev[(SOFTWARE, "ev_ebitda")] != _cell_n("vebitda.xls", SOFTWARE, "EV/EBITDA", 2)
    tax = {(r.industry, r.key): r.value for r in parse_damodaran_xls(D_DIR / "taxrate.xls", cfg["taxrate.xls"], "2026").rows}
    assert tax[(SOFTWARE, "effective_tax_rate")] == _cell_n("taxrate.xls", SOFTWARE, "Aggregate tax rate", 1)


def test_damodaran_cross_derive(imported):
    stats = load_stats(imported, "damodaran", SOFTWARE)
    inv, ap = _cell("wcdata.xls", SOFTWARE, "Inventory/Sales"), _cell("wcdata.xls", SOFTWARE, "Acc Pay/ Sales")
    gm = _cell("margin.xls", SOFTWARE, "Gross Margin")
    assert stats["dio"].value == pytest.approx(inv / (1 - gm) * 365)
    assert stats["dpo"].value == pytest.approx(ap / (1 - gm) * 365)
    capex = _cell_n("capex.xls", SOFTWARE, "Capital Expenditures (US $ millions)", 1)
    rev = _cell_n("DollarUS.xls", SOFTWARE, "Revenues ($ millions)", 1)
    assert stats["capex_to_sales"].value == pytest.approx(capex / rev)
    mcap = _cell_n("DollarUS.xls", SOFTWARE, "Market Cap ($ millions)", 1)
    assert stats["avg_market_cap"].value == pytest.approx(mcap / _cell("margin.xls", SOFTWARE, "Number of firms"))


def test_market_cap_benchmark_scaled_to_usd(imported):
    msft = imported.query(Company).filter_by(ticker="MSFT").one()
    ref = next(r for r in benchmark_refs(context_for_company(imported, msft), "market_cap") if r["source"] == "damodaran")
    assert ref["value"] == pytest.approx(load_stats(imported, "damodaran", SOFTWARE)["avg_market_cap"].value * 1e6)


def test_damodaran_members_us_only():
    members = parse_damodaran_members(D_DIR / "indname.xlsx")
    by_ticker = {m.ticker: m for m in members}
    assert by_ticker["MSFT"].industry == SOFTWARE and by_ticker["MSFT"].exchange_ticker == "NasdaqGS:MSFT"
    assert by_ticker["AAPL"].industry == "Computers/Peripherals"
    assert by_ticker["JPM"].industry == "Bank (Money Center)"
    assert all(":" not in m.ticker for m in members)
    # 夹具里有非美国公司行，必须被过滤掉
    import openpyxl
    ws = openpyxl.load_workbook(D_DIR / "indname.xlsx", read_only=True)["By industry"]
    total = sum(1 for _ in ws.iter_rows(min_row=2))
    assert len(members) < total


def test_qfr_parse_only_large_size_class_and_ttm_formulas():
    cfg = benchmarks_config()["qfr"]
    latest, groups = parse_qfr(Q_DIR / cfg["file_name"], cfg)
    assert latest == "2026Q2"
    by = {g.industry: g for g in groups}
    assert {"Publishing Industries", "Computer and Peripheral Equipment", "All Mining", "All Wholesale Trade"} <= set(by)
    assert all(g.size_class == cfg["size_class"] for g in groups)
    pub = by["Publishing Industries"]
    assert len(pub.quarters) == 5 and pub.quarters[-1] == "2026Q2"
    assert set(cfg["income_items"].values()) <= set(pub.items)
    stats = {(r.industry, r.key): r.value for r in qfr_stat_rows(groups) if r.period == "2026Q2"}
    s = pub.items
    assert stats[("Publishing Industries", "operating_margin_ttm")] == pytest.approx(
        sum(s["income_from_operations"][-4:]) / sum(s["net_sales"][-4:]))
    assert stats[("Publishing Industries", "current_ratio")] == pytest.approx(
        s["total_current_assets"][-1] / s["total_current_liabilities"][-1])
    assert stats[("Publishing Industries", "roe_ttm")] == pytest.approx(
        sum(s["income_after_tax"][-4:]) / ((s["stockholders_equity"][-1] + s["stockholders_equity"][0]) / 2))
    # 制造业明细表用 Total receivables
    assert "trade_receivables" in by["Computer and Peripheral Equipment"].items


def test_qfr_sic_crosswalk():
    assert qfr_industry_for_sic("3571") == "Computer and Peripheral Equipment"   # AAPL
    assert qfr_industry_for_sic("3674") == "All Other Electronic Products"       # NVDA
    assert qfr_industry_for_sic("7372") == "Publishing Industries"               # MSFT
    assert qfr_industry_for_sic("6021") is None                                  # 银行：QFR 不覆盖
    assert qfr_industry_for_sic("5812") is None                                  # 餐饮
    assert qfr_industry_for_sic(None) is None


def test_import_replaces_and_checks_period(db_session):
    import_damodaran(db_session, "2026", folder=D_DIR)
    n = db_session.query(IndustryStat).count()
    import_damodaran(db_session, "2026", folder=D_DIR)  # 重导不重复
    assert db_session.query(IndustryStat).count() == n
    assert db_session.query(IndustryMember).filter_by(ticker="MSFT").count() == 1
    with pytest.raises(ValueError, match="最新季度"):
        import_qfr(db_session, "2026Q1", folder=Q_DIR)


# ---------------------------------------------------------------- 比较规则


def test_compare_bands_and_direction():
    band = thresholds_for(None)["industry_compare"]
    bench = _cell("margin.xls", SOFTWARE, "Gross Margin")
    assert compare_to_benchmark(bench + band["ratio_band"] - 0.001, bench, "ratio", "higher_better", band)["status"] == NEUTRAL
    assert compare_to_benchmark(bench + band["ratio_band"] + 0.01, bench, "ratio", "higher_better", band)["status"] == GOOD
    assert compare_to_benchmark(bench + band["ratio_band"] + 0.01, bench, "ratio", "lower_better", band)["status"] == BAD
    dso = _cell("wcdata.xls", SOFTWARE, "Acc Rec/ Sales") * 365
    r = compare_to_benchmark(dso * (1 + band["relative_band"] + 0.05), dso, "days", "lower_better", band)
    assert r["status"] == BAD and r["diff"]["kind"] == "pct" and "高" in r["explain"]
    # 行业值 ≤ 0 时相对差无意义
    assert compare_to_benchmark(1.0, -0.5, "x", "higher_better", band)["status"] is None


def test_threshold_fallback_uses_notes_thresholds():
    th = thresholds_for(None)
    roe_good = th["roe_good_min"]
    assert threshold_fallback("roe", roe_good + 0.01, th)["status"] == GOOD
    assert threshold_fallback("roe", th["roe_weak_max"] - 0.01, th)["status"] == BAD
    assert threshold_fallback("current_ratio", th["current_ratio_warn_below"] - 0.1, th)["status"] == BAD
    assert threshold_fallback("gross_margin", 0.5, th) is None


def test_industry_override(monkeypatch):
    from app.analysis import benchmarks as b

    real = b.load_yaml_config

    def fake(name):
        cfg = real(name)
        if name == "thresholds":
            cfg = {**cfg, "industry_overrides": {SOFTWARE: {"industry_compare": {"ratio_band": 0.08}, "roe_good_min": 0.2}}}
        return cfg

    monkeypatch.setattr(b, "load_yaml_config", fake)
    th = b.thresholds_for(SOFTWARE)
    assert th["industry_compare"]["ratio_band"] == 0.08 and th["roe_good_min"] == 0.2
    assert b.thresholds_for("Semiconductor")["industry_compare"]["ratio_band"] != 0.08


# ---------------------------------------------------------------- API


def test_company_cards_have_benchmarks(imported, client):
    d = client.get("/api/company/MSFT/info").json()
    assert d["industry"]["damodaran"] == SOFTWARE and d["industry"]["qfr"] == "Publishing Industries"
    cards = {c["metric_id"]: c for c in d["cards"]}
    om = cards["operating_margin"]["benchmark"]
    assert {r["source"] for r in om["refs"]} == {"damodaran", "qfr"}
    d_ref = next(r for r in om["refs"] if r["source"] == "damodaran")
    assert d_ref["value"] == _cell("margin.xls", SOFTWARE, "Pre-tax Unadjusted Operating Margin")
    assert d_ref["dataset"]["url"].endswith("margin.xls") and d_ref["dataset"]["published_on"]
    assert om["basis"] == "damodaran" and om["status"] in (GOOD, NEUTRAL, BAD) and om["explain"]
    # 只有 QFR 有的指标用 QFR 判断
    assert cards["current_ratio"]["benchmark"]["basis"] == "qfr"
    # 没有可比基准的指标说明原因，不给判断
    rev = cards["revenue_yoy"]["benchmark"]
    assert rev["status"] is None and rev["unavailable_reason"]
    for c in d["cards"]:
        b = c["benchmark"]
        assert (b["status"] is None) == (b["unavailable_reason"] is not None) or b["status_label"] == "无法比较"


def test_company_value_prefers_newer_ttm(imported):
    from app.analysis.benchmarks import company_value
    from app.models import Company

    msft = imported.query(Company).filter_by(ticker="MSFT").one()
    cv = company_value(imported, msft, "gross_margin")
    assert cv["period_type"] in ("FY", "TTM") and cv["value"] is not None
    ctx = context_for_company(imported, msft)
    assert ctx.damodaran == SOFTWARE


def test_industry_page_highlight(imported, client):
    d = client.get(f"/api/industry/{slugify(SOFTWARE)}", params={"highlight": "MSFT"}).json()
    assert d["industry"]["name"] == SOFTWARE and d["highlight"] == "MSFT"
    assert d["comparison"]["companies"][0]["ticker"] == "MSFT"
    assert any(m["ticker"] == "MSFT" and m["in_library"] for m in d["members"])
    rows = {r["metric_id"]: r for r in d["comparison"]["rows"]}
    assert rows["gross_margin"]["direction"] == "higher_better"
    assert "summary" not in d  # 用户 2026-12-04：去掉总结
    for mid, r in rows.items():
        assert r["group"] and r["meaning"] and r["caution"]  # 分类 + ⓘ 解释
        cell = r["cells"][0]
        assert (cell["status"] is None) or cell["diff"] is not None or cell["basis"] == "threshold"
    assert set(d["not_available"]) == {"competition", "value_chain", "risks", "policy"}
    assert {x["source"] for x in d["overview"]} == {"damodaran", "qfr"}
    # 独立行业页不高亮
    plain = client.get(f"/api/industry/{slugify(SOFTWARE)}").json()
    assert plain["highlight"] is None


def test_company_industry_tab_and_unsupported(imported, client):
    assert client.get("/api/company/AAPL/industry").json()["industry"]["name"] == "Computers/Peripherals"
    jpm = client.get("/api/company/JPM/industry").json()
    assert jpm["unsupported"]["label"] == "银行" and jpm["comparison"]["rows"] == []
    assert client.get("/api/industry/not-a-real-industry").status_code == 404


def test_search_and_industries(imported, client):
    d = client.get("/api/search", params={"q": "msft"}).json()
    assert d["companies"][0]["ticker"] == "MSFT" and d["companies"][0]["in_library"]
    assert d["companies"][0]["industry"] == SOFTWARE and d["note"]
    d = client.get("/api/search", params={"q": "semi", "kind": "industry"}).json()
    assert d["companies"] == [] and any(i["name"] == "Semiconductor" for i in d["industries"])
    assert client.get("/api/search", params={"q": ""}).json() == {"companies": [], "industries": [], "note": None}
    inds = client.get("/api/industries").json()["industries"]
    sw = next(i for i in inds if i["name"] == SOFTWARE)
    assert sw["library"] == ["MSFT"] and sw["member_count"] > 0 and sw["sector"]
    assert not any(i["name"].lower().startswith("total market") for i in inds)


def test_favorites_roundtrip(imported, client):
    assert client.post("/api/favorites", json={"kind": "company", "key": "msft"}).json()["key"] == "MSFT"
    client.post("/api/favorites", json={"kind": "company", "key": "MSFT"})  # 幂等
    assert client.post("/api/favorites", json={"kind": "industry", "key": SOFTWARE}).status_code == 200
    assert client.post("/api/favorites", json={"kind": "industry", "key": "No Such"}).status_code == 404
    fav = client.get("/api/favorites").json()
    assert [c["ticker"] for c in fav["companies"]] == ["MSFT"]
    card = fav["companies"][0]
    assert card["in_library"] and card["metrics"] and card["red_flags"] is not None
    assert [i["name"] for i in fav["industries"]] == [SOFTWARE]
    assert client.get("/api/favorites/company/MSFT").json()["favorite"] is True
    assert client.get("/api/search", params={"q": "MSFT", "kind": "favorite"}).json()["companies"][0]["favorite"]
    client.delete("/api/favorites/company/MSFT")
    assert client.get("/api/favorites/company/MSFT").json()["favorite"] is False
    assert client.get("/api/favorites").json()["companies"] == []


def test_standalone_industry_page_has_no_company_columns_and_same_qfr(imported, client):
    """用户 2026-12-06：独立行业页只显示行业数据；QFR 行业按 Damodaran 行业统一，与公司页一致。"""
    plain = client.get(f"/api/industry/{slugify(SOFTWARE)}").json()
    assert plain["comparison"]["companies"] == []
    assert all(r["cells"] == [] for r in plain["comparison"]["rows"])
    assert any(m["in_library"] for m in plain["members"])  # 成员名单仍标出已入库
    company_tab = client.get("/api/company/MSFT/industry").json()
    assert company_tab["comparison"]["companies"][0]["ticker"] == "MSFT"
    assert plain["context"]["qfr"] == company_tab["context"]["qfr"] == "Publishing Industries"
    qfr_plain = {o["key"]: o["value"] for o in plain["overview"] if o["source"] == "qfr"}
    qfr_tab = {o["key"]: o["value"] for o in company_tab["overview"] if o["source"] == "qfr"}
    assert qfr_plain == qfr_tab and qfr_plain
