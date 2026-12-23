"""公司信息 tab 的数字部分（SPEC 8.3 第 4、5 点）：从 metric_values 组装指标卡片、三年核心财务表、红旗。

只读已入库的确定性结果，不调用 LLM、不重新计算指标；同比只做简单的两期比较，公式写在返回值里。
"""

from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.benchmarks import assess, context_for_company
from app.analysis.industry import unsupported_industry, unsupported_reason
from app.analysis.metrics import load_metric_defs
from app.analysis.red_flags import FlagResult, FySeries, evaluate
from app.analysis.text_flags import evaluate_text
from app.analysis.valuation import VALUATION_METRICS, compute_valuation, valuation_value
from app.data_sources.sec import filing_url
from app.models import Company, Filing, MetricValue
from app.pipeline.standardize import load_concepts

# 关键财务卡片，按分类排列即展示顺序（用户 2026-12-01 确认 12 张；2026-12-04 要求补充更多指标）
INFO_CARDS = [
    "revenue_yoy",
    "gross_margin", "operating_margin", "net_margin", "roe", "roic", "effective_tax_rate",
    "fcf_margin", "ocf_to_net_income",
    "capex_to_revenue", "rd_to_revenue",
    "asset_turnover", "dso", "dio", "dpo",
    "current_ratio",
    "net_debt_to_ebitda", "debt_to_ebitda", "debt_to_assets", "interest_coverage",
    "diluted_shares_change", "sbc_to_revenue", "payout_ratio",
]
# 估值 / 风险卡片（需要股价，见 analysis/valuation.py），排在最后
VALUATION_CARDS = VALUATION_METRICS
# 三年核心财务表（按 Income Statement → Cash Flow → Balance Sheet 排列）
FINANCIAL_ROWS = [
    "revenue", "gross_profit", "research_and_development", "operating_income", "ebitda", "net_income",
    "eps_diluted", "diluted_shares",
    "operating_cash_flow", "capex", "free_cash_flow", "dividends_paid",
    "total_debt", "net_debt",
]
TREND_YEARS = 5
TABLE_YEARS = 3
BENCHMARK_NOTE = "行业基准：Damodaran 行业汇总值 + Census QFR 最新季度汇总值；只有汇总值、没有公司分布，所以显示高于 / 接近 / 低于行业，不显示百分位"


def _cell(r: MetricValue | None, fy: int, metric_id: str) -> dict[str, Any]:
    if r is None:
        return {"fiscal_year": fy, "period_end": None, "value": None,
                "unavailable_reason": f"未计算 {metric_id}（FY{fy}）", "inputs": None}
    return {"fiscal_year": fy, "period_end": r.period_end.isoformat(), "value": r.value,
            "unavailable_reason": r.unavailable_reason, "inputs": r.inputs}


def _change(cur: float | None, prev: float | None, unit: str) -> dict[str, Any]:
    """较上年变化：金额 / 股数用百分比变化；比率、倍数、天数用差值（比率即百分点）。"""
    if cur is None or prev is None:
        return {"value": None, "kind": None, "formula": None, "unavailable_reason": "本期或上年缺数据"}
    if unit in ("USD", "shares", "USD/shares"):
        if prev <= 0:
            return {"value": None, "kind": "pct", "formula": "本期 / 上年 − 1",
                    "unavailable_reason": "上年值 ≤ 0，同比无意义"}
        return {"value": cur / prev - 1, "kind": "pct", "formula": "本期 / 上年 − 1", "unavailable_reason": None}
    kind = "pp" if unit == "ratio" else unit
    return {"value": cur - prev, "kind": kind, "formula": "本期 − 上年", "unavailable_reason": None}


def _collect_accessions(obj: Any, out: set[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "accessions" and isinstance(v, list):
                out.update(a for a in v if isinstance(a, str))
            else:
                _collect_accessions(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_accessions(v, out)


def _flag_dict(f: FlagResult) -> dict[str, Any]:
    d = asdict(f)
    d["status_label"] = f.status_label
    return d


EXPLAIN_PATH = Path(__file__).resolve().parents[1] / "knowledge" / "metric_explain.yaml"


@lru_cache(maxsize=1)
def load_explain() -> dict[str, dict[str, str]]:
    """指标卡 ⓘ 的通俗解释（规则文字，不调用 LLM）。"""
    return yaml.safe_load(EXPLAIN_PATH.read_text(encoding="utf-8")) or {}


def _meta(mid: str, d: dict[str, Any]) -> dict[str, Any]:
    return {
        "metric_id": mid, "name": d["name"], "name_en": d["name_en"], "group": d.get("group"), "unit": d["unit"],
        "direction": d["direction"], "formula": d["formula"], "formula_version": str(d["formula_version"]),
        "note": d.get("note"), "balance": d.get("balance"), "share_basis": d.get("share_basis"), "basis": "GAAP",
        "meaning": load_explain().get(mid, {}).get("meaning"),
        "caution": load_explain().get(mid, {}).get("caution"),
    }


def display_names() -> dict[str, str]:
    """inputs 里出现的科目 / 指标 id → 英文显示名（界面上指标名一律用英文）。"""
    names = {cid: c.name_en for cid, c in load_concepts().items()}
    names.update({mid: d["name_en"] for mid, d in load_metric_defs().items()})
    return names


def _valuation_cards(session: Session, company: Company, ctx: Any, info: dict[str, Any],
                     defs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """估值 / 风险卡片：只有最新值（股价每天变，不做历史趋势和同比）。"""
    val = compute_valuation(session, company)
    info["price"] = val["price"]
    out = []
    for mid in VALUATION_CARDS:
        v = val["metrics"][mid]
        out.append({
            **_meta(mid, defs[mid]), "period_type": "PRICE",
            "current": {"fiscal_year": None, "period_end": v["period_end"], "value": v["value"], "label": v["label"],
                        "unavailable_reason": v["unavailable_reason"], "inputs": v["inputs"]},
            "yoy": {"value": None, "kind": None, "formula": None, "unavailable_reason": None, "base_fiscal_year": None},
            "trend": [], "ttm": None,
            "benchmark": assess(session, company, ctx, mid, cv=valuation_value(v)),
        })
    return out


def _check_index(session: Session, company: Company):
    """阶段 8：卡片 / 表格单元的复核摘要（XBRL vs FMP）。最新申报还没复核过就先跑一次。"""
    from app.analysis import source_checks as sc

    try:
        sc.ensure_checks(session, company)
    except Exception:  # noqa: BLE001 — 复核失败不影响页面，Data Checks 模块会显示原因
        session.rollback()
    rows = sc.load_checks(session, company)
    names = display_names()
    index, coverage = sc.card_check_index(rows, names), sc.coverage_note(rows)

    def get(metric_id: str, fy: int | None, inputs: dict[str, Any] | None) -> dict[str, Any] | None:
        return sc.card_check(index, metric_id, fy, inputs, coverage, names) if rows else None
    return get


def build_company_info(session: Session, company: Company, *, sec_only: bool = False) -> dict[str, Any]:
    latest = session.scalars(
        select(Filing).where(Filing.company_id == company.id, Filing.form.in_(("10-K", "10-Q", "10-K/A", "10-Q/A")))
        .order_by(Filing.filing_date.desc()).limit(1)
    ).first()
    info: dict[str, Any] = {
        "company": {
            "ticker": company.ticker, "name": company.name, "cik": company.cik, "sic": company.sic,
            "sic_description": company.sic_description, "fiscal_year_end": company.fiscal_year_end,
            "exchange": company.exchange,
            "latest_filing": None if latest is None else {
                "form": latest.form, "filing_date": latest.filing_date.isoformat(),
                "report_date": latest.report_date.isoformat() if latest.report_date else None,
                "accession_number": latest.accession_number,
                "url": latest.url or filing_url(company.cik, latest.accession_number),
            },
        },
        "unsupported": None,
        "latest_fiscal_year": None,
        "cards": [], "financials": None, "red_flags": [], "sources": {},
        "benchmark_note": BENCHMARK_NOTE,
        "industry": None,
        "price": None,
        "names": display_names(),
    }
    ctx = context_for_company(session, company)
    info["industry"] = ctx.as_dict()
    label = unsupported_industry(company.sic)
    if label is not None:
        info["unsupported"] = {"label": label, "reason": unsupported_reason(company.sic)}
        return info

    fy_rows = list(session.scalars(select(MetricValue).where(
        MetricValue.company_id == company.id, MetricValue.period_type == "FY")))
    series = FySeries.from_rows(fy_rows)
    fy = series.latest_year("revenue")
    info["latest_fiscal_year"] = fy
    if fy is None:
        info["red_flags"] = [_flag_dict(f) for f in evaluate(series, text_results=evaluate_text(session, company, None))]
        return info

    # 最新 TTM（只在比最新财年更新时附上）
    ttm_rows = list(session.scalars(select(MetricValue).where(
        MetricValue.company_id == company.id, MetricValue.period_type == "TTM",
        MetricValue.metric_id.in_(INFO_CARDS))))
    checks = None if sec_only else _check_index(session, company)
    cards, financials = assemble_statements(fy, fy_rows, ttm_rows, checks)
    for card in cards:
        card["benchmark"] = assess(session, company, ctx, card["metric_id"])
    info["cards"] = cards if sec_only else cards + _valuation_cards(session, company, ctx, info, load_metric_defs())
    info["financials"] = financials
    info["red_flags"] = [_flag_dict(f) for f in evaluate(series, fy, text_results=evaluate_text(session, company, fy))]

    accs: set[str] = set()
    _collect_accessions([cards, financials, info["red_flags"]], accs)
    filings = {f.accession_number: f for f in session.scalars(
        select(Filing).where(Filing.company_id == company.id, Filing.accession_number.in_(accs)))}
    info["sources"] = {
        a: {"accession_number": a,
            "form": filings[a].form if a in filings else None,
            "filing_date": filings[a].filing_date.isoformat() if a in filings else None,
            "url": (filings[a].url if a in filings and filings[a].url else filing_url(company.cik, a))}
        for a in sorted(accs)
    }
    return info


def assemble_statements(fy: int, fy_rows: list[MetricValue], ttm_rows: list[MetricValue], checks=None,
                        *, card_ids=INFO_CARDS, row_ids=FINANCIAL_ROWS):
    """Build the same cards and financial table for the database and static SEC editions."""
    defs = load_metric_defs()
    by_key = {(r.metric_id, r.fiscal_year): r for r in fy_rows}
    latest_ttm: dict[str, MetricValue] = {}
    for r in ttm_rows:
        if r.metric_id not in latest_ttm or r.period_end > latest_ttm[r.metric_id].period_end:
            latest_ttm[r.metric_id] = r
    fy_end = by_key.get(("revenue", fy))

    cards = []
    for mid in card_ids:
        d = defs[mid]
        cur, prev = by_key.get((mid, fy)), by_key.get((mid, fy - 1))
        current = _cell(cur, fy, mid)
        ttm = latest_ttm.get(mid)
        ttm_out = None
        if ttm is not None and fy_end is not None and ttm.period_end > fy_end.period_end:
            ttm_out = {"label": f"TTM 截至 {ttm.period_end.isoformat()}", "fiscal_year": ttm.fiscal_year,
                       "fiscal_period": ttm.fiscal_period, "period_end": ttm.period_end.isoformat(),
                       "value": ttm.value, "unavailable_reason": ttm.unavailable_reason, "inputs": ttm.inputs}
        cards.append({
            **_meta(mid, d), "period_type": "FY", "current": current,
            "yoy": {**_change(current["value"], prev.value if prev else None, d["unit"]), "base_fiscal_year": fy - 1},
            "trend": [_cell(by_key.get((mid, y)), y, mid) for y in range(fy - TREND_YEARS + 1, fy + 1)],
            "ttm": ttm_out,
        })
    for card in cards:
        card["check"] = checks(card["metric_id"], fy, card["current"]["inputs"]) if checks else None

    years = list(range(fy - TABLE_YEARS + 1, fy + 1))
    rows = []
    for mid in row_ids:
        d = defs[mid]
        cells = []
        for y in years:
            c = _cell(by_key.get((mid, y)), y, mid)
            prev = by_key.get((mid, y - 1))
            c["yoy"] = _change(c["value"], prev.value if prev else None, d["unit"])
            c["check"] = checks(mid, y, c["inputs"]) if checks else None
            cells.append(c)
        rows.append({**_meta(mid, d), "cells": cells})
    return cards, {"period_type": "FY", "years": years, "rows": rows}
