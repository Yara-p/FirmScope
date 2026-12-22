"""行业页 / 公司页“行业”tab（SPEC 8.4）的数据组装。只读已导入的行业基准和库里已有公司的指标，不调用 LLM。

- 行业 = Damodaran 行业（名单来自 indname.xlsx）；QFR 行业按 SIC 人工对照（config/benchmarks.yaml）。
- 横向对比表的公司列只用库里已有的公司（用户自己研究过的），不为比较去下载其他公司数据（用户 2026-12-03）。
- 竞争格局（市场份额）、上下游、行业风险、政策趋势：没有免费的结构化数据源，显示“暂无数据”和原因。
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.benchmarks import (
    IndustryContext,
    assess,
    benchmark_refs,
    company_value,
    context_for_company,
    context_for_industry,
    dataset_info,
    dominant_sic,
    members_dataset_id,
    slugify,
)
from app.analysis.company_info import load_explain
from app.analysis.industry import unsupported_industry
from app.analysis.metrics import load_metric_defs
from app.analysis.valuation import VALUATION_METRICS, compute_valuation, valuation_value
from app.models import Company, IndustryMember

# 按分类排列（用户 2026-12-04 要求补充更多指标；估值 / 风险需要股价，见 analysis/valuation.py）
COMPARE_METRICS = [
    "gross_margin", "operating_margin", "net_margin", "roe", "roic", "effective_tax_rate",   # Profitability
    "capex_to_revenue", "rd_to_revenue",                                                    # Reinvestment
    "asset_turnover", "dso", "dio", "dpo",                                                  # Efficiency
    "current_ratio",                                                                        # Liquidity
    "debt_to_assets", "debt_to_ebitda", "interest_coverage",                                # Leverage
    "sbc_to_revenue", "payout_ratio",                                                       # Shareholder
    "market_cap", "pe", "ps", "ev_ebitda", "dividend_yield",                                # Valuation
    "volatility",                                                                           # Risk
]

DAMODARAN_OVERVIEW = [
    ("firms", "Number of Firms"), ("market_cap", "Market Cap"), ("revenue", "Revenue"),
    ("operating_income", "Operating Income"), ("net_income", "Net Income"),
    ("revenue_cagr_5y", "Revenue 5Y CAGR"), ("net_income_cagr_5y", "Net Income 5Y CAGR"),
    ("expected_revenue_growth_2y", "Expected Revenue Growth (2Y)"), ("avg_company_age", "Average Company Age"),
]
QFR_OVERVIEW = [("net_sales_ttm", "Net Sales (TTM)"), ("revenue_yoy_q", "Net Sales YoY (latest quarter)")]

NOT_AVAILABLE = {
    "competition": "市场份额需要付费行业数据库（IBISWorld、Statista 等），没有可程序化获取的免费来源",
    "value_chain": "上下游和议价能力没有结构化数据源",
    "risks": "行业风险需要行业报告或网络搜索，尚未接入",
    "policy": "政策环境和发展趋势需要网络搜索，尚未接入",
}


def _members(session: Session, industry: str) -> list[IndustryMember]:
    ds_id = members_dataset_id(session)
    if ds_id is None:
        return []
    return list(session.scalars(select(IndustryMember).where(
        IndustryMember.dataset_id == ds_id, IndustryMember.industry == industry).order_by(IndustryMember.company_name)))


def _overview(ctx: IndustryContext) -> list[dict[str, Any]]:
    items = []
    for source, keys in (("damodaran", DAMODARAN_OVERVIEW), ("qfr", QFR_OVERVIEW)):
        stats = ctx.stats[source]
        for key, name_en in keys:
            st = stats.get(key)
            if st is None:
                continue
            items.append({"key": key, "name_en": name_en, "source": source, "industry": getattr(ctx, source),
                          "value": st.value, "unit": st.unit, "label": st.label, "period": st.period,
                          "unavailable_reason": None if st.value is not None else "数据集里为空"})
    return items


def build_industry(session: Session, industry: str, highlight: Company | None = None) -> dict[str, Any]:
    members = _members(session, industry)
    sic = dominant_sic(session, industry)
    if highlight is not None:
        ctx = context_for_company(session, highlight)
        # 公司在 Damodaran 里属于别的行业时，仍按本页行业比较
        if ctx.damodaran != industry:
            ctx = context_for_industry(session, industry, highlight.sic)
    else:
        ctx = context_for_industry(session, industry, sic)

    member_tickers = {m.ticker for m in members}
    # 独立行业页只显示行业本身的数据，不放公司列（用户 2026-12-06）；公司页“行业”tab 才放公司和库里的同行
    library = [] if highlight is None else list(session.scalars(
        select(Company).where(Company.ticker.in_(member_tickers)).order_by(Company.ticker)))
    in_library = set(session.scalars(select(Company.ticker).where(Company.ticker.in_(member_tickers))))
    if highlight is not None and highlight.id not in {c.id for c in library}:
        library.insert(0, highlight)
    elif highlight is not None:
        library.sort(key=lambda c: c.id != highlight.id)

    sectors = Counter(m.sector for m in members if m.sector)
    unsupported = unsupported_industry(highlight.sic if highlight else sic)
    defs = load_metric_defs()

    rows = []
    prices: dict[str, Any] = {}
    if unsupported is None:
        valuations = {c.ticker: compute_valuation(session, c) for c in library}
        prices = {t: v["price"] for t, v in valuations.items() if v["price"]}
        for mid in COMPARE_METRICS:
            d = defs[mid]
            cells = []
            for c in library:
                if mid in VALUATION_METRICS:
                    cv = valuation_value(valuations[c.ticker]["metrics"][mid])
                else:
                    cv = company_value(session, c, mid)
                a = assess(session, c, ctx, mid, cv=cv)
                cells.append({"ticker": c.ticker, "value": cv, "status": a["status"],
                              "status_label": a["status_label"], "basis": a["basis"], "rule": a["rule"],
                              "explain": a["explain"],
                              "diff": a["diff"]})
            ranked = [x for x in cells if x["value"] is not None]
            best = worst = None
            if len(ranked) >= 2 and d["direction"] != "neutral":
                key = (lambda x: x["value"]["value"])
                hi, lo = max(ranked, key=key), min(ranked, key=key)
                best, worst = (hi, lo) if d["direction"] == "higher_better" else (lo, hi)
            rows.append({
                "metric_id": mid, "name_en": d["name_en"], "group": d.get("group"), "unit": d["unit"],
                "direction": d["direction"], "formula": d["formula"],
                "meaning": load_explain().get(mid, {}).get("meaning"), "caution": load_explain().get(mid, {}).get("caution"),
                "cells": cells,
                "refs": benchmark_refs(ctx, mid),
                "best": best["ticker"] if best else None, "worst": worst["ticker"] if worst else None,
            })

    datasets_used = sorted({(s.dataset.source, s.dataset.file_name): dataset_info(s.dataset)
                            for src in ctx.stats.values() for s in src.values()}.values(),
                           key=lambda d: (d["source"], d["file_name"]))

    return {
        "industry": {"name": industry, "slug": slugify(industry), "sector": sectors.most_common(1)[0][0] if sectors else None,
                     "member_count": len(members), "dominant_sic": sic},
        "context": ctx.as_dict(),
        "highlight": highlight.ticker if highlight else None,
        "unsupported": {"label": unsupported} if unsupported else None,
        "overview": _overview(ctx),
        "comparison": {"companies": [{"ticker": c.ticker, "name": c.name} for c in library], "rows": rows},
        "members": [{"name": m.company_name, "ticker": m.ticker, "exchange_ticker": m.exchange_ticker,
                     "in_library": m.ticker in in_library} for m in members],
        "not_available": NOT_AVAILABLE,
        "prices": prices,
        "datasets": datasets_used,
    }

