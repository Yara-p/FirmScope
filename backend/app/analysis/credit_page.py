"""公司页“债券与信用”tab（SPEC 8.6，阶段 7）。

数字：XBRL（metric_values、申报实例）、规则解析的债务表、Damodaran 合成评级表、FRED ICE BofA OAS、财政部收益率、
用户手动输入的债券价格。文字：LLM 抽取的优先级 / 条款 / 评级（按需生成，带核对过的出处）。
结论和总结全部由规则生成；没有免费的个券价格源（用户 2026-12-06），所以价格相关的结果都写明口径。
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis import credit as cr
from app.analysis.benchmarks import context_for_company
from app.analysis.industry import unsupported_reason
from app.data_sources.base import DataUnavailable
from app.data_sources.credit_market import (
    DamodaranRatingsProvider,
    FredSpreadProvider,
    credit_config,
    treasury_yield,
)
from app.extraction.credit_tasks import load_notes
from app.models import Bond, BondPrice, Company, Covenant, ExtractionJob, MetricValue, Rating
from app.pipeline.debt import ensure_bonds, ensure_xbrl_ratings, latest_10k

EXPLAIN_PATH = Path(__file__).resolve().parents[1] / "knowledge" / "credit_explain.yaml"


@lru_cache(maxsize=1)
def load_explain() -> dict[str, Any]:
    return yaml.safe_load(EXPLAIN_PATH.read_text(encoding="utf-8")) or {}


def ratings_provider() -> DamodaranRatingsProvider:
    return DamodaranRatingsProvider()


def spread_provider() -> FredSpreadProvider:
    return FredSpreadProvider()


def treasury(tenor: float) -> dict[str, Any] | None:
    try:
        return treasury_yield(tenor)
    except DataUnavailable:
        return None


def section_info() -> dict[str, dict[str, list[str]]]:
    """板块 ⓘ：和估值&投资 tab 同样的四栏（用了什么数据 / 怎么用 / 得到什么 / 怎么看）。"""
    out = {}
    for k, v in (load_explain().get("sections") or {}).items():
        out[k] = {"data": [v["data"]] if v.get("data") else [], "method": [v["how"]] if v.get("how") else [],
                  "result": [v["result"]] if v.get("result") else [], "read": [v["read"]] if v.get("read") else []}
    return out


# ---------------------------------------------------------------- 取数


class Facts:
    """metric_values 的读取：最新值（TTM 比 FY 新就用 TTM）、某期末的值、财年序列。"""

    def __init__(self, session: Session, company: Company):
        rows = session.scalars(select(MetricValue).where(MetricValue.company_id == company.id,
                                                         MetricValue.period_type.in_(("FY", "TTM")))).all()
        self.by: dict[str, list[MetricValue]] = {}
        for r in rows:
            self.by.setdefault(r.metric_id, []).append(r)

    def latest(self, mid: str) -> MetricValue | None:
        rows = [r for r in self.by.get(mid, []) if r.value is not None]
        if not rows:
            return None
        return max(rows, key=lambda r: (r.period_end, r.period_type == "FY"))

    def latest_any(self, mid: str) -> MetricValue | None:
        rows = self.by.get(mid, [])
        return max(rows, key=lambda r: (r.period_end, r.period_type == "FY")) if rows else None

    def at(self, mid: str, end: date, ptype: str = "FY") -> float | None:
        for r in self.by.get(mid, []):
            if r.period_end == end and r.period_type == ptype and r.value is not None:
                return r.value
        return None

    def fy_series(self, mid: str, n: int = 6) -> list[MetricValue]:
        rows = sorted((r for r in self.by.get(mid, []) if r.period_type == "FY"), key=lambda r: r.period_end)
        return rows[-n:]

    def periods(self, mid: str) -> list[MetricValue]:
        """FY + TTM，同一期末只留一条（FY 优先），按时间升序。"""
        seen: dict[date, MetricValue] = {}
        for r in sorted(self.by.get(mid, []), key=lambda r: r.period_type != "FY"):
            if r.value is not None:
                seen.setdefault(r.period_end, r)
        return [seen[d] for d in sorted(seen)]


def _label(r: MetricValue | None) -> str | None:
    if r is None:
        return None
    return f"FY{r.fiscal_year}" if r.period_type == "FY" else f"TTM 截至 {r.period_end.isoformat()}"


def _val(r: MetricValue | None) -> float | None:
    return r.value if r is not None else None


def _usd(v: float | None) -> str:
    if v is None:
        return "—"
    if v == 0:
        return "$0"
    a = abs(v)
    s = f"${a / 1e9:,.2f}B" if a >= 1e9 else f"${a / 1e6:,.0f}M"
    return ("−" if v < 0 else "") + s


def _pct(v: float | None, d: int = 1) -> str:
    return "—" if v is None else f"{v * 100:.{d}f}%"


def _x(v: float | None) -> str:
    return "—" if v is None else f"{v:.1f}x"


# ---------------------------------------------------------------- 指标卡


def _band(mid: str, v: float | None) -> dict[str, str] | None:
    """按 credit_explain.yaml 的分档给出“现在 / 意味着”（规则文字）。"""
    if v is None:
        return None
    spec = load_explain().get("metrics", {}).get(mid, {})
    for b in spec.get("bands", []):
        lo, hi = b.get("min"), b.get("max")
        if (lo is None or v >= lo) and (hi is None or v < hi):
            return {"tone": b["tone"], "label": b["label"], "means": b["means"]}
    return None


def card(mid: str, name_en: str, value: float | None, unit: str, *, period: str | None, reason: str | None,
         formula: str, history: list[dict[str, Any]] | None = None, note: str | None = None) -> dict[str, Any]:
    spec = load_explain().get("metrics", {}).get(mid, {})
    return {"metric_id": mid, "name_en": name_en, "value": value, "unit": unit, "period": period,
            "unavailable_reason": None if value is not None else (reason or "暂无数据"), "formula": formula,
            "history": history or [], "note": note, "band": _band(mid, value),
            "explain": {k: spec.get(k) for k in ("what", "high", "low")}}


def metric_card(f: Facts, mid: str, name_en: str, unit: str, formula: str) -> dict[str, Any]:
    r = f.latest(mid)
    any_r = f.latest_any(mid)
    hist = [{"label": f"FY{x.fiscal_year}", "value": x.value} for x in f.fy_series(mid)]
    return card(mid, name_en, _val(r), unit, period=_label(r),
                reason=any_r.unavailable_reason if any_r is not None and r is None else None,
                formula=formula, history=hist)


# ---------------------------------------------------------------- 主体


def build_page(session: Session, company: Company) -> dict[str, Any]:
    cfg = credit_config()
    out: dict[str, Any] = {"ticker": company.ticker, "status": "ok",
                           "terms": load_explain().get("terms", []), "sections": section_info()}
    reason = unsupported_reason(company.sic)
    if reason:
        out |= {"status": "unsupported", "reason": reason}
        return out
    filing = latest_10k(session, company)
    if filing is None or filing.report_date is None:
        out |= {"status": "unsupported", "reason": "没有 10-K，无法读取债务附注"}
        return out
    f = Facts(session, company)
    fy_end = filing.report_date
    fy = filing.fiscal_year or fy_end.year

    total_debt = f.latest("total_debt")
    mat_keys = ["debt_principal_maturing_y1", "debt_principal_maturing_y2", "debt_principal_maturing_y3",
                "debt_principal_maturing_y4", "debt_principal_maturing_y5", "debt_principal_maturing_after5"]
    mats = {k: f.at(k, fy_end) for k in mat_keys}
    mat_total = sum(v for v in mats.values() if v is not None) if any(v is not None for v in mats.values()) else None
    ref_total = mat_total or f.at("total_debt", fy_end)
    bonds = ensure_bonds(session, company, ref_total)
    llm_bonds = session.scalars(select(Bond).where(Bond.company_id == company.id, Bond.source == "llm")
                                .order_by(Bond.seq)).all()
    if not bonds and llm_bonds:
        bonds = list(llm_bonds)
    ensure_xbrl_ratings(session, company, filing)

    has_debt = (total_debt is not None and (total_debt.value or 0) > 0) or bool(bonds)
    out["as_of"] = {"filing": {"form": filing.form, "filing_date": filing.filing_date.isoformat(),
                               "report_date": fy_end.isoformat(), "url": filing.url, "fiscal_year": fy},
                    "latest_period": _label(total_debt)}
    liquidity = build_liquidity(f, mats, cfg)
    out["liquidity"] = liquidity
    out["extraction"] = extraction_state(session, company, filing)
    if not has_debt:
        out |= {"status": "no_debt", "reason": "最新申报没有有息负债（Total Debt = 0 或未披露）"}
        return out

    ctx = context_for_company(session, company)
    val = _valuation(session, company)
    as_of = fy_end
    bond_dicts = [_bond_dict(b) for b in bonds]
    prices = latest_prices(session, company, bonds)

    ratings_tbl, ratings_reason = _ratings_table()
    implied = implied_rating(f, ratings_tbl, ratings_reason, (val.get("market_cap") or {}).get("value"))
    rating_rows = [r for r in session.scalars(select(Rating).where(Rating.company_id == company.id,
                                                                   Rating.source.in_(("xbrl", "llm")))).all()]
    portfolio = portfolio_pricing(f, fy_end, bond_dicts, mat_total, cfg)
    out["maturity_wall"] = build_wall(f, mats, fy, liquidity)
    cov_cards = build_coverage(session, company, f, liquidity, mats, val)["cards"]
    out["overview"] = build_overview(f, bond_dicts, as_of, portfolio, cfg, liquidity, cov_cards, out["maturity_wall"])
    out["bonds"] = build_bond_rows(company, bond_dicts, prices, as_of, cfg, total_debt)
    out["sections"]["bonds"]["result"] = bond_list_notes(out["bonds"])
    out["ratings"] = build_ratings(rating_rows, implied, portfolio, f, val, cfg)
    portfolio["reading"] = portfolio_reading(portfolio, out["ratings"])
    covs = session.scalars(select(Covenant).where(Covenant.company_id == company.id).order_by(Covenant.seq)).all()
    out["covenants"] = build_covenants(covs, f, load_notes(session, company, "debt_terms"))
    rec = build_recovery(f, bond_dicts, liquidity, ctx, cfg)
    out["recovery"] = rec
    # 单券的悲观回收率
    for row in out["bonds"]["rows"]:
        cls = row["class"]
        row["bear_recovery"] = (rec.get("bear") or {}).get("by_class", {}).get(cls)
    out["stock_vs_bond"] = build_stock_vs_bond(session, company, ctx, val, f, rec, portfolio, liquidity, cfg)
    flags = credit_flags(f, covs, rating_rows, liquidity, out["ratings"], cfg, out["covenants"])
    out["red_flags"] = flags
    out["summary"] = build_summary(out, implied, rating_rows, liquidity, flags, cfg)
    out["invest_summary"] = build_invest_summary(out, implied, cfg)
    return out


# ---------------------------------------------------------------- 1. 债务全景


def _bond_dict(b: Bond) -> dict[str, Any]:
    terms = (b.details or {}).get("terms") or {}
    seniority = b.seniority or "unknown"
    return {"id": b.id, "key": b.key, "name": b.name, "issuer": b.issuer, "coupon": b.coupon,
            "coupon_max": b.coupon_max, "maturity_year": b.maturity_year, "maturity_year_max": b.maturity_year_max,
            "maturity_date": b.maturity_date.isoformat() if b.maturity_date else None, "principal": b.principal,
            "principal_prior": b.principal_prior, "currency": b.currency, "seniority": seniority,
            "rate_type": b.rate_type, "source": b.source, "needs_review": b.needs_review,
            "is_loan": bool((b.details or {}).get("is_loan")), "guaranteed_by": terms.get("guaranteed_by") or None,
            "citations": terms.get("citations") or (b.details or {}).get("citations") or [],
            "reconciliation": (b.details or {}).get("reconciliation"), "scale_note": (b.details or {}).get("scale_note")}


def _class(seniority: str, cfg: dict[str, Any]) -> str:
    return seniority if seniority in cr.CLASS_ORDER else cfg["recovery"]["unknown_seniority_as"]


def portfolio_pricing(f: Facts, fy_end: date, bonds: list[dict[str, Any]], mat_total: float | None,
                      cfg: dict[str, Any]) -> dict[str, Any]:
    """组合层面：公允价值 / 本金 → 隐含价格 → 隐含收益率 → 减同期限国债 = 隐含利差（同一份 10-K 期末）。"""
    fv = f.at("long_term_debt_fair_value", fy_end)
    principal = mat_total or (sum(b["principal"] or 0 for b in bonds) or None)
    wac, wac_cov = cr.weighted_coupon(bonds)
    wam, _ = cr.weighted_maturity(bonds, fy_end)
    out: dict[str, Any] = {"as_of": fy_end.isoformat(), "fair_value": fv, "principal": principal, "wac": wac,
                           "wam": wam, "price": None, "yield": None, "spread": None, "treasury": None,
                           "unavailable_reason": None, "terms": load_explain().get("portfolio_terms", {}),
                           "reading": []}
    if fv is None:
        out["unavailable_reason"] = "XBRL 没有 Long-Term Debt Fair Value"
        return out
    if not principal:
        out["unavailable_reason"] = "没有本金合计（到期表或债券清单）"
        return out
    out["price"] = fv / principal * 100
    if wac is None or wam is None or wam <= 0:
        out["unavailable_reason"] = "缺加权平均票息或剩余期限"
        return out
    y = cr.ytm(out["price"], wac, wam, int(cfg["coupon_frequency"]))
    out["yield"] = y
    t = _treasury_on(fy_end, wam)
    tenors = credit_config()["treasury_tenors"]
    col = min(tenors, key=lambda c: abs(tenors[c] - wam))
    out["treasury"] = {"value": t, "as_of": fy_end.isoformat(), "column": col} if t is not None else None
    if y is not None and t is not None:
        out["spread"] = y - t
    return out


def _debt_split(r: MetricValue | None) -> tuple[float | None, float | None]:
    """Total Debt 的分项（metric inputs）：短期 = 长期债当期部分 + 短期借款；长期 = 非流动部分。"""
    if r is None or r.value is None:
        return None, None
    inp = r.inputs or {}
    v = lambda k: (inp.get(k) or {}).get("value")  # noqa: E731
    cur, stb, lt = v("long_term_debt_current"), v("short_term_borrowings"), v("long_term_debt_noncurrent")
    st = (cur or 0) + (stb or 0) if (cur is not None or stb is not None) else (0.0 if lt is not None else None)
    return st, lt


def _split_series(f: Facts, which: int) -> list[dict[str, Any]]:
    return [{"label": f"FY{r.fiscal_year}", "value": _debt_split(r)[which]} for r in f.fy_series("total_debt")]


def _pt(text: str, why: str) -> dict[str, str]:
    return {"text": text, "why": why}


def build_overview(f: Facts, bonds: list[dict[str, Any]], as_of: date, portfolio: dict[str, Any],
                   cfg: dict[str, Any], liquidity: dict[str, Any], coverage_cards: list[dict[str, Any]],
                   wall: dict[str, Any] | None = None) -> dict[str, Any]:
    """债务全景（含偿债能力，用户 2026-12-06 第二轮合并）：规模与期限 / 现金储备 / 偿债能力三组卡片 + 规则小结。"""
    total = sum(b["principal"] or 0 for b in bonds)
    seniority_known = [b for b in bonds if b["seniority"] != "unknown"]
    secured = sum(b["principal"] or 0 for b in bonds if b["seniority"] == "secured")
    fixed = sum(b["principal"] or 0 for b in bonds if b["rate_type"] == "fixed")
    wac, wac_cov = cr.weighted_coupon(bonds)
    wam, _ = cr.weighted_maturity(bonds, as_of)
    td, nd = f.latest("total_debt"), f.latest("net_debt")
    st, lt = _debt_split(td)
    cash = f.latest("cash_and_short_term_investments")
    cash_st = (cash.value / st) if cash is not None and st else None
    td_formula = "Long-Term Debt (Noncurrent + Current) + Short-Term Borrowings"
    size = [
        metric_card(f, "total_debt", "Total Debt", "USD", td_formula),
        card("short_term_debt", "Short-Term Debt", st, "USD", period=_label(td), reason="资产负债表没有债务分项",
             formula="Long-Term Debt (Current) + Short-Term Borrowings / Commercial Paper",
             history=_split_series(f, 0),
             note=f"占 Total Debt {_pct(st / td.value)}" if st is not None and td is not None and td.value else None),
        card("long_term_debt", "Long-Term Debt", lt, "USD", period=_label(td), reason="资产负债表没有 Long-Term Debt (Noncurrent)",
             formula="Long-Term Debt (Noncurrent)", history=_split_series(f, 1)),
        metric_card(f, "net_debt", "Net Debt", "USD", "Total Debt − Cash & Short-Term Investments"),
        card("wam", "Weighted Avg Maturity", wam, "years", period=f"债券清单，自 {as_of.isoformat()}", reason="清单没有到期年",
             formula="Σ 剩余年限 × 本金 / Σ 本金"),
        card("wac", "Weighted Avg Coupon", wac, "ratio", period=f"债券清单 {as_of.isoformat()}",
             reason="清单没有票息", formula="Σ 票息 × 本金 / Σ 本金（票息区间取中点）",
             note=f"覆盖清单本金 {wac_cov * 100:.0f}%" if wac is not None else None),
        card("fixed_share", "Fixed-rate Share", fixed / total if total else None, "ratio",
             period=f"债券清单 {as_of.isoformat()}", reason="没有债券清单",
             formula="固定利率本金 / 清单本金合计", note="清单里未写明利率的授信 / 贷款按非固定计"),
        card("secured_share", "Secured Share", secured / total if total and seniority_known else None, "ratio",
             period=f"债券清单 {as_of.isoformat()}",
             reason="优先级未抽取（点“抽取债务条款”）" if bonds and not seniority_known else "没有债券清单",
             formula="Secured 本金 / 清单本金合计"),
    ]
    by_cov = {c["metric_id"]: c for c in coverage_cards}
    reserve = [
        card("cash", "Cash & Short-Term Investments", _val(cash), "USD", period=_label(cash), reason="没有现金数据",
             formula="Cash & Equivalents + Short-Term Investments",
             history=[{"label": f"FY{r.fiscal_year}", "value": r.value} for r in f.fy_series("cash_and_short_term_investments")]),
        card("cash_to_st_debt", "Cash / Short-Term Debt", cash_st, "x", period=_label(td),
             reason="没有一年内到期债务" if st == 0 else "缺现金或短期债务", formula="Cash & Short-Term Investments / Short-Term Debt"),
        by_cov["liquidity_coverage"],
        by_cov["current_ratio"],
    ]
    solvency = [by_cov[k] for k in ("net_debt_to_ebitda", "ebitda_to_interest", "interest_coverage", "fcf_to_debt", "altman_z")]
    groups = [{"key": "size", "title": "规模与期限", "cards": size},
              {"key": "reserve", "title": "现金储备", "cards": reserve},
              {"key": "solvency", "title": "偿债能力", "cards": solvency}]
    summary = overview_summary(f, {c["metric_id"]: c for g in groups for c in g["cards"]}, liquidity, wall)
    # 用户 2026-12-06：抽取不到 / 查不到的指标不显示
    groups = [g | {"cards": [c for c in g["cards"] if c.get("value") is not None]} for g in groups]
    groups = [g for g in groups if g["cards"]]
    return {"groups": groups, "portfolio": portfolio, "list_total": total or None,
            "total_debt": _val(td), "net_debt": _val(nd), "summary": summary}


def _lev_label(b: dict[str, Any]) -> str:
    lab = b.get("label", "")
    return lab if "杠杆" in lab else f"杠杆{lab}"


def overview_summary(f: Facts, c: dict[str, dict[str, Any]], liquidity: dict[str, Any],
                     wall: dict[str, Any] | None) -> dict[str, Any]:
    """债务全景小结（规则）：杠杆 → 近期到期与现金 → 付息 → 期限与利率结构 → 优先级。每条 = 观点 + 数据理由。"""
    pts: list[dict[str, str]] = []
    heads: list[str] = []
    v = lambda k: c.get(k, {}).get("value")  # noqa: E731
    band = lambda k: c.get(k, {}).get("band") or {}  # noqa: E731
    td, nd, cash, st = v("total_debt"), v("net_debt"), v("cash"), v("short_term_debt")
    eb = _val(f.latest("ebitda"))
    lev = v("net_debt_to_ebitda")
    if lev is not None:
        b = band("net_debt_to_ebitda")
        if lev < 0:
            t = f"净现金：现金比债务多 {_usd(-nd) if nd is not None else '—'}"
        else:
            t = f"{_lev_label(b)}：净债务是 EBITDA 的 {lev:.1f} 倍"
        why = (f"Total Debt {_usd(td)} − 现金 {_usd(cash)} = Net Debt {_usd(nd)}；EBITDA {_usd(eb)}"
               f"（{c['net_debt_to_ebitda'].get('period') or ''}）。{b.get('means', '')}")
        fd = v("fcf_to_debt")
        if fd is not None:
            why += f"；FCF 一年能还 {_pct(fd)} 的债务" + (
                "，不到 1 年就能还清" if fd >= 1 else f"，约 {1 / fd:.0f} 年还清" if fd > 0 else "，FCF 为负") + "。"
        pts.append(_pt(t, why))
        heads.append("净现金" if lev < 0 else _lev_label(b))
    # 近期到期 vs 现金 / FCF
    due, hz = liquidity.get("due_within_horizon"), liquidity["horizon_years"]
    fcf = (wall or {}).get("fcf")
    if due is not None and cash is not None:
        cov = liquidity.get("coverage")
        if cov is not None and cov >= 1:
            t, h = f"近期到期压力小：现金就够还未来 {hz} 年到期", "近期到期压力小"
        elif fcf is not None and fcf > 0 and cash + fcf * hz >= due:
            t, h = f"现金不够还未来 {hz} 年到期，但加上 FCF 可以覆盖", "近期到期可用 FCF 覆盖"
        else:
            t, h = f"未来 {hz} 年到期超过现金和 FCF，需要再融资", "近期依赖再融资"
        why = f"一年内到期 {_usd(st)}" + (f"（占 Total Debt {_pct(st / td)}）" if st is not None and td else "")
        why += f"；未来 {hz} 年到期 {_usd(due)}，现金 {_usd(cash)}"
        if fcf is not None:
            why += f"，FCF {_usd(fcf)}/年"
        why += "。" + ("未用授信额度没有 XBRL 数据，没算进去。" if liquidity.get("revolver_available") is None else "")
        if h == "近期依赖再融资":
            why += "现金和 FCF 都覆盖不了的部分要借新还旧，利率高或信用变差时成本上升。"
        pts.append(_pt(t, why))
        heads.append(h)
    # 付息
    ei, ic = v("ebitda_to_interest"), v("interest_coverage")
    if ei is not None or ic is not None:
        b = band("ebitda_to_interest") or band("interest_coverage")
        ie = _val(f.latest("interest_expense"))
        t = f"付息能力{b.get('label', '')}" + (f"：EBITDA 是利息的 {ei:.1f} 倍" if ei is not None else "")
        why = f"利息 {_usd(ie)}/年；EBITDA / Interest {_x(ei)}，EBIT / Interest {_x(ic)}。{b.get('means', '')}。"
        pts.append(_pt(t, why))
        heads.append(f"付息{b.get('label', '')}")
    # 期限与利率
    wam, wac, fx = v("wam"), v("wac"), v("fixed_share")
    if wam is not None:
        t = f"债务期限{'较长' if wam >= 7 else ('适中' if wam >= 4 else '较短')}：平均 {wam:.1f} 年后到期"
        why = f"平均票息 {_pct(wac, 2)}"
        if fx is not None:
            why += f"，固定利率占 {_pct(fx, 0)}"
            why += "：利率上升不会马上增加利息，但到期再融资要按当时利率。" if fx >= 0.7 else "：浮动利率多，加息会直接增加利息支出。"
        else:
            why += "。"
        pts.append(_pt(t, why))
    ss = v("secured_share")
    if ss is not None and ss > 0:
        t = f"有担保债务占 {_pct(ss, 0)}"
        why = ("大部分债务有资产抵押，违约时无担保债权人排在后面，回收率低（见回收率）。" if ss >= 0.5 else
               "有担保债务排在前面受偿，无担保债的回收率会被摊薄。")
        pts.append(_pt(t, why))
    return {"headline": "、".join(heads) if heads else "暂无足够数据", "points": pts}


def latest_prices(session: Session, company: Company, bonds: list[Bond]) -> dict[str, BondPrice]:
    keys = [f"{company.ticker}|{b.key}" for b in bonds]
    rows = session.scalars(select(BondPrice).where(BondPrice.bond_key.in_(keys))
                           .order_by(BondPrice.price_date, BondPrice.id)).all()
    return {r.bond_key: r for r in rows}


def single_bond(b: dict[str, Any], price: BondPrice | None, as_of: date, cfg: dict[str, Any]) -> dict[str, Any] | None:
    """单券分析：YTM、修正久期、利率 ±1% / 利差 +2% 的价格变化（久期近似）。没有手动价格时按面值假设。"""
    if b["coupon"] is None or b["coupon_max"] is not None or b["maturity_year_max"] is not None:
        return None
    today = price.price_date if price else date.today()
    yrs = cr.maturity_years(b, today)
    if yrs is None:
        return None
    if yrs <= 0:
        return {"matured": True}
    freq = int(cfg["coupon_frequency"])
    p = price.price if price else 100.0
    y = cr.ytm(p, b["coupon"], yrs, freq)
    if y is None:
        return None
    d = cr.modified_duration(y, b["coupon"], yrs, freq)
    sh = cfg["shocks"]
    t = treasury(yrs)
    return {"price": p, "price_date": price.price_date.isoformat() if price else None,
            "price_source": "手动输入" if price else None, "assumed_par": price is None, "years": yrs, "ytm": y,
            "modified_duration": d, "rate_up": cr.shock_change(d, sh["rate"]), "rate_down": cr.shock_change(d, -sh["rate"]),
            "spread_up": cr.shock_change(d, sh["spread"]), "spread": (y - t["value"]) if t else None,
            "treasury": t, "maturity_estimated": b["maturity_date"] is None}


def build_bond_rows(company: Company, bonds: list[dict[str, Any]], prices: dict[str, BondPrice], as_of: date,
                    cfg: dict[str, Any], latest_debt: MetricValue | None = None) -> dict[str, Any]:
    rows = []
    for b in bonds:
        pr = prices.get(f"{company.ticker}|{b['key']}")
        rows.append({**b, "class": _class(b["seniority"], cfg), "class_label": cr.CLASS_LABELS[_class(b["seniority"], cfg)],
                     "analysis": single_bond(b, pr, as_of, cfg),
                     "manual_price": {"price": pr.price, "date": pr.price_date.isoformat(), "note": pr.note} if pr else None})
    rec = bonds[0]["reconciliation"] if bonds else None
    src = sorted({b["source"] for b in bonds})
    stale = None
    if latest_debt is not None and bonds:
        lt = sum(b["principal"] or 0 for b in bonds)
        if lt and latest_debt.period_end > as_of and abs(latest_debt.value - lt) > 0.1 * lt:
            stale = (f"清单来自 10-K（期末 {as_of.isoformat()}）；之后 {_label(latest_debt)} 的 Total Debt 为 "
                     f"{_usd(latest_debt.value)}，债务可能有新发行或偿还，清单要等下一份 10-K 更新")
    return {"rows": rows, "reconciliation": rec, "sources": src, "as_of": as_of.isoformat(), "stale_note": stale,
            "scale_note": bonds[0]["scale_note"] if bonds else None}


# ---------------------------------------------------------------- 2. 到期墙 + 流动性


def build_liquidity(f: Facts, mats: dict[str, float | None], cfg: dict[str, Any]) -> dict[str, Any]:
    cash = f.latest("cash_and_short_term_investments")
    avail = f.latest("revolver_available")
    cap = f.latest("revolver_capacity")
    td = f.latest("total_debt")
    # 授信数据要和最新期末对得上；陈旧的（比最新债务期末早一年以上）不用
    def fresh(r: MetricValue | None) -> MetricValue | None:
        if r is None or td is None:
            return r
        return r if (td.period_end - r.period_end).days <= 400 else None

    avail, cap = fresh(avail), fresh(cap)
    horizon = int(cfg["liquidity"]["horizon_years"])
    keys = ["debt_principal_maturing_y1", "debt_principal_maturing_y2", "debt_principal_maturing_y3",
            "debt_principal_maturing_y4", "debt_principal_maturing_y5"][:horizon]
    due = [mats.get(k) for k in keys]
    due_total = sum(v for v in due if v is not None) if any(v is not None for v in due) else None
    available = (_val(cash) or 0) + (_val(avail) or 0) if cash is not None else None
    return {"cash": _val(cash), "cash_period": _label(cash), "revolver_available": _val(avail),
            "revolver_capacity": _val(cap), "revolver_period": _label(avail or cap), "available": available,
            "horizon_years": horizon, "due_within_horizon": due_total,
            "coverage": (available / due_total) if available is not None and due_total else None,
            "shortfall": (due_total > available) if available is not None and due_total is not None else None,
            "note": None if avail is not None else "XBRL 没有最新的未用授信额度，可动用资金只算现金"}


def build_wall(f: Facts, mats: dict[str, float | None], fy: int | None, liquidity: dict[str, Any]) -> dict[str, Any]:
    labels = ["y1", "y2", "y3", "y4", "y5", "after5"]
    bars = []
    for i, (k, v) in enumerate(mats.items()):
        year = f"FY{fy + i + 1}" if fy and i < 5 else ("之后" if i == 5 else f"第 {i + 1} 年")
        bars.append({"key": labels[i], "label": year, "principal": v})
    fcf = f.latest("free_cash_flow")
    have = any(b["principal"] is not None for b in bars)
    return {"bars": bars, "fcf": _val(fcf), "fcf_period": _label(fcf),
            "fcf_note": "FCF 线 = 最近一期 FCF（假设不变，仅作对照）",
            "available": liquidity["available"], "what": load_explain()["sections"]["wall"].get("what"),
            "points": wall_points(bars, _val(fcf), _label(fcf), liquidity) if have else [],
            "unavailable_reason": None if have else "XBRL 没有到期表（LongTermDebtMaturitiesRepaymentsOfPrincipal…）"}


def wall_points(bars: list[dict[str, Any]], fcf: float | None, fcf_period: str | None,
                liquidity: dict[str, Any]) -> list[dict[str, str]]:
    """到期墙解读（规则）：最集中的年份、超过一年 FCF 的年份、现金 + 5 年 FCF 能否覆盖 5 年到期。"""
    five = [b for b in bars if b["key"] != "after5" and b["principal"] is not None]
    after = next((b["principal"] for b in bars if b["key"] == "after5"), None)
    total = sum(b["principal"] or 0 for b in bars)
    sum5 = sum(b["principal"] for b in five)
    pts = []
    if five and sum5 > 0:
        peak = max(five, key=lambda b: b["principal"])
        pts.append(_pt(f"未来 5 年到期最集中在 {peak['label']}：{_usd(peak['principal'])}",
                       f"5 年合计到期 {_usd(sum5)}，占全部到期本金 {_pct(sum5 / total if total else None, 0)}；"
                       f"5 年以后还有 {_usd(after)}。到期越集中，那一年的再融资风险越大。"))
    if fcf is not None and five:
        if fcf <= 0:
            pts.append(_pt("FCF 为负，到期本金全部要靠现金或再融资",
                           f"FCF {_usd(fcf)}（{fcf_period}）。经营现金流不够覆盖资本开支时，还债只能靠现金或借新还旧。"))
        else:
            over = [b["label"] for b in five if b["principal"] > fcf]
            if over:
                pts.append(_pt(f"{'、'.join(over)} 的到期超过一年 FCF",
                               f"FCF {_usd(fcf)}/年（{fcf_period}，假设不变）。这些年份当年现金流还不完，"
                               "要动用现金或借新还旧；利率高或信用变差时，新债的利息会更高。"))
            else:
                pts.append(_pt("未来 5 年每年到期都低于一年 FCF",
                               f"FCF {_usd(fcf)}/年（{fcf_period}，假设不变），不借新债也能按期还本。"))
            cash = liquidity.get("cash") or 0
            if sum5 > 0:
                cover = (cash + fcf * 5) / sum5
                pts.append(_pt(f"现金 + 5 年 FCF 能覆盖 5 年到期的 {cover:.1f} 倍",
                               f"现金 {_usd(cash)} + 5 × FCF {_usd(fcf)} 对比 5 年到期 {_usd(sum5)}。"
                               + ("大于 1：即使债市暂时借不到钱，也能自己还本（前提是不把 FCF 都用于分红回购）。" if cover >= 1 else
                                  "小于 1：差额必须再融资，依赖债市一直愿意借钱给它。")))
    return pts


def bond_list_notes(b: dict[str, Any]) -> list[str]:
    """债务全景 ⓘ 的“得到什么”：清单核对和时效（不放在页面正文）。"""
    out = []
    rec = b.get("reconciliation")
    if rec:
        line = f"债券清单合计 {_usd(rec.get('list_total'))}"
        if rec.get("table_total") is not None:
            line += f"，附注合计行 {_usd(rec['table_total'])}"
        if rec.get("xbrl_total_debt") is not None:
            line += f"，XBRL 本金 {_usd(rec['xbrl_total_debt'])}（差 {_pct(rec.get('diff_vs_xbrl'))}）"
        out.append(line + f"；清单截至 {b['as_of']}")
    if b.get("stale_note"):
        out.append(b["stale_note"])
    out.append("单只债券没有免费的成交价，可在“报价”列输入券商报价；没有报价时不算 YTM 和利差，久期和价格冲击按面值 100 估算（标 *）")
    return out


def _index_at(idx: dict[str, Any] | None, d: str) -> float | None:
    pts = (idx or {}).get("points") or []
    before = [p for p in pts if p["date"] <= d]
    p = before[-1] if before else (pts[0] if pts else None)
    return p["value"] if p else None


def _bp(v: float | None) -> str:
    return "—" if v is None else f"{v * 1e4:.0f}bp"


def portfolio_reading(pf: dict[str, Any], ratings: dict[str, Any]) -> list[dict[str, str]]:
    """组合隐含定价的解读（规则）：价格相对面值 → 利差和付息能力 / 同评级指数比。"""
    p = pf.get("price")
    if p is None:
        return []
    pts = []
    wac, y = pf.get("wac"), pf.get("yield")
    base = f"Fair Value {_usd(pf['fair_value'])} ÷ Principal {_usd(pf['principal'])}。"
    if p < 99.5:
        why = base + (f"市场要求的收益率 {_pct(y, 2)} 高于平均票息 {_pct(wac, 2)}，所以价格低于面值；" if y is not None and wac is not None else "")
        why += "多数是发行后利率上升造成的，不一定代表信用变差（信用变化看利差）。"
        why += f"换句话说，现在花 ${p:.1f} 就能买到到期还 $100 的债，持有到期多拿 ${100 - p:.1f}，这部分加上票息构成隐含收益率。"
        pts.append(_pt(f"整个债务组合按面值的 {p:.1f}% 交易（折价 {100 - p:.1f}%）", why))
    elif p > 100.5:
        why = base + (f"市场要求的收益率 {_pct(y, 2)} 低于平均票息 {_pct(wac, 2)}，所以价格高于面值。" if y is not None and wac is not None else "")
        pts.append(_pt(f"整个债务组合按面值的 {p:.1f}% 交易（溢价）", why))
    else:
        pts.append(_pt("整个债务组合接近面值交易", base + "市场要求的收益率和票息差不多。"))
    sp = pf.get("spread")
    if sp is None:
        return pts
    if sp < 0:
        pts.append(_pt(f"隐含利差为负（{_bp(sp)}），只作方向参考",
                       "这是用加权平均票息和剩余期限近似整个组合，长期低票息老债多时误差大；信用风险看评级与利差一节。"))
        return pts
    im = ratings.get("implied") or {}
    idx = (ratings.get("spreads") or {}).get("index")
    iv = _index_at(idx, pf["as_of"])
    why = f"隐含收益率 {_pct(y, 2)} − {pf['treasury']['column']} 国债 {_pct(pf['treasury']['value'], 2)}。"
    refs = []
    if im.get("spread") is not None:
        refs.append(f"按付息能力（隐含评级 {im['rating']}）合理利差约 {_bp(im['spread'])}")
    if iv is not None:
        refs.append(f"{idx['rating']} 级公司债指数同期 {_bp(iv)}")
    if refs:
        why += "；".join(refs) + "。"
    ref = im.get("spread") if im.get("spread") is not None else iv
    if ref:
        if sp < ref * 0.7:
            why += "市场给的利差更低：债券投资者认为它比这些指标显示的更安全（例如规模大、现金流稳定、资产可抵押）。"
        elif sp > ref * 1.3:
            why += "市场给的利差更高：债券投资者比指标显示的更担心。"
        else:
            why += "和指标显示的风险大致相符。"
    why += f"按 Principal {_usd(pf['principal'])} 算，相当于公司每年比美国政府借同样的钱多付约 {_usd(sp * pf['principal'])} 的风险成本。"
    pts.append(_pt(f"比同期限国债多 {_bp(sp)}：这是市场要的违约风险补偿", why))
    if y is not None and wac is not None and abs(y - wac) >= 0.0025:
        gap = y - wac
        why = (f"隐含收益率 {_pct(y, 2)} 是公司现在新借钱的大致成本，平均票息 {_pct(wac, 2)} 是旧债的成本。"
               f"每借新还旧 $10B，利息每年{'多' if gap > 0 else '少'}约 {_usd(abs(gap) * 1e10)}。")
        if gap > 0:
            why += "到期越集中（见到期墙），利息支出上升越快，付息能力会被压低。"
        else:
            why += "再融资会降低利息支出。"
        pts.append(_pt(f"再融资成本{'高于' if gap > 0 else '低于'}现有票息 {abs(gap) * 100:.2f}pp", why))
    return pts


# ---------------------------------------------------------------- 3. 偿债能力


def build_coverage(session: Session, company: Company, f: Facts, liquidity: dict[str, Any],
                   mats: dict[str, float | None], val: dict[str, Any] | None = None) -> dict[str, Any]:
    cards = [
        metric_card(f, "net_debt_to_ebitda", "Net Debt / EBITDA", "x", "Net Debt / EBITDA"),
        metric_card(f, "ebitda_to_interest", "EBITDA / Interest", "x", "EBITDA / Interest Expense"),
        metric_card(f, "interest_coverage", "Interest Coverage (EBIT)", "x", "Operating Income / Interest Expense"),
        metric_card(f, "fcf_to_debt", "FCF / Total Debt", "ratio", "Free Cash Flow / Total Debt"),
        metric_card(f, "current_ratio", "Current Ratio", "x", "Current Assets / Current Liabilities"),
        card("liquidity_coverage", f"Liquidity / {liquidity['horizon_years']}Y Maturities", liquidity["coverage"], "x",
             period=liquidity["cash_period"],
             reason="没有到期表" if liquidity["due_within_horizon"] is None else "缺现金数据",
             formula=f"(Cash & Short-Term Investments + 未用授信) / 未来 {liquidity['horizon_years']} 年到期本金",
             note=liquidity["note"]),
    ]
    cards.append(altman_card(f, val or _valuation(session, company)))
    return {"cards": cards}


def altman_card(f: Facts, val: dict[str, Any]) -> dict[str, Any]:
    need = {k: f.latest(k) for k in ("current_assets", "current_liabilities", "retained_earnings", "operating_income",
                                     "revenue", "total_assets", "total_liabilities")}
    mve = (val.get("market_cap") or {}).get("value")
    missing = [k for k, v in need.items() if v is None] + (["Market Cap"] if mve is None else [])
    formula = "1.2 WC/TA + 1.4 RE/TA + 3.3 EBIT/TA + 0.6 Market Cap/TL + 1.0 Revenue/TA"
    if missing:
        names = {"current_assets": "Current Assets", "current_liabilities": "Current Liabilities",
                 "retained_earnings": "Retained Earnings", "operating_income": "Operating Income",
                 "revenue": "Revenue", "total_assets": "Total Assets", "total_liabilities": "Total Liabilities"}
        return card("altman_z", "Altman Z", None, "score", period=None,
                    reason="缺 " + "、".join(names.get(m, m) for m in missing), formula=formula)
    v = {k: r.value for k, r in need.items()}  # type: ignore[union-attr]
    if v["total_assets"] <= 0 or v["total_liabilities"] <= 0:
        return card("altman_z", "Altman Z", None, "score", period=None, reason="Total Assets / Liabilities ≤ 0",
                    formula=formula)
    z = cr.altman_z(v["current_assets"] - v["current_liabilities"], v["retained_earnings"], v["operating_income"],
                    mve, v["revenue"], v["total_assets"], v["total_liabilities"])
    return card("altman_z", "Altman Z", z, "score", period=_label(need["total_assets"]), reason=None, formula=formula,
                note=f"{cr.altman_zone(z)}；原始模型针对制造业，对重资产、高回购（Retained Earnings 为负）的公司偏保守")


# ---------------------------------------------------------------- 4. 评级与利差


def _ratings_table():
    try:
        return ratings_provider().table(), None
    except DataUnavailable as e:
        return None, e.reason


def implied_rating(f: Facts, tbl: Any, tbl_reason: str | None, market_cap: float | None) -> dict[str, Any]:
    cov = f.latest("interest_coverage")
    out: dict[str, Any] = {"coverage": _val(cov), "period": _label(cov), "rating": None, "sp": None, "spread": None,
                           "table": None, "unavailable_reason": None, "boundary": None}
    if tbl is None:
        out["unavailable_reason"] = tbl_reason
        return out
    small = market_cap is not None and market_cap < float(credit_config()["damodaran_ratings"]["small_firm_market_cap"])
    out["table"] = "小公司 / 高风险公司表" if small else "大公司表（非金融）"
    out["source"] = {"label": "Damodaran 合成评级表", "url": tbl.page, "stale": tbl.stale}
    if cov is None:
        any_cov = f.latest_any("interest_coverage")
        out["unavailable_reason"] = (any_cov.unavailable_reason if any_cov else None) or "没有 Interest Coverage"
        return out
    latest_any = max((r.period_end for rows in f.by.values() for r in rows if r.value is not None), default=None)
    if latest_any and (latest_any - cov.period_end).days > 400:
        out["stale_note"] = f"最新可用的 Interest Coverage 是 {_label(cov)}（之后未披露 Interest Expense）"
    row = tbl.lookup(cov.value, small)
    if row is None:
        out["unavailable_reason"] = "覆盖倍数不在表的范围内"
        return out
    rows = tbl.small if small else tbl.large
    idx = rows.index(row)
    out |= {"rating": row.rating, "sp": cr.to_sp(row.rating), "spread": row.spread,
            "rows": [{"low": r.low, "high": r.high, "rating": r.rating, "spread": r.spread, "current": r is row}
                     for r in rows]}
    if idx > 0:
        out["boundary"] = {"below": row.low, "next": rows[idx - 1].rating}
    return out


def build_ratings(rows: list[Rating], implied: dict[str, Any], portfolio: dict[str, Any], f: Facts,
                  val: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    actual = []
    for r in rows:
        sp = cr.to_sp(r.rating)
        actual.append({"agency": r.agency, "rating": r.rating, "sp": sp, "outlook": r.outlook, "scope": r.scope,
                       "as_of": r.as_of.isoformat() if r.as_of else None, "source": r.source, "citations": r.citations,
                       "vs_implied": cr.notch_diff(sp, implied["sp"]) if sp and implied.get("sp") else None})
    ref_sp = next((a["sp"] for a in actual if a["sp"]), None) or implied.get("sp")
    spreads: dict[str, Any] = {"bucket": None, "index": None, "company": [], "unavailable_reason": None}
    if ref_sp:
        b = cr.bucket(ref_sp)
        spreads["bucket"] = b
        spreads["bucket_basis"] = "实际评级" if any(a["sp"] for a in actual) else "隐含评级"
        try:
            s = spread_provider().series(b)
            spreads["index"] = {"series": s.series, "rating": b, "latest": s.latest[1] if s.latest else None,
                                "latest_date": s.latest[0].isoformat() if s.latest else None, "url": s.url,
                                "stale": s.stale,
                                "points": [{"date": d.isoformat(), "value": v} for d, v in s.monthly()]}
            spreads["company"] = company_spread_history(f, portfolio, s.points[0][0] if s.points else None, cfg)
        except DataUnavailable as e:
            spreads["unavailable_reason"] = e.reason
    else:
        spreads["unavailable_reason"] = "没有实际评级，也算不出隐含评级"
    spreads["divergence"] = divergence(spreads, val, cfg)
    out = {"actual": actual, "implied": implied, "spreads": spreads}
    out["points"] = rating_points(out)
    return out


def rating_points(r: dict[str, Any]) -> list[dict[str, str]]:
    """评级与利差的解读（规则）：隐含评级 → 离降档多远 → 实际评级对比 → 市场利差对比 → 股债信号。"""
    im, sp = r["implied"], r["spreads"]
    pts = []
    if im.get("rating") and im.get("coverage") is not None:
        ig = im.get("sp") and cr.bucket(im["sp"]) in ("AAA", "AA", "A", "BBB")
        pts.append(_pt(f"按付息能力相当于 {im['rating']}（{'投资级' if ig else '投机级'}）",
                       f"EBIT 是利息的 {im['coverage']:.1f} 倍（{im['period']}）；Damodaran 把这个倍数归入 {im['rating']}，"
                       f"这一档公司借钱平均要比国债多付 {_pct(im['spread'], 2)}。"
                       + ("投资级：违约概率低。" if ig else "投机级（高收益债）：违约概率明显更高，再融资更依赖市场情绪。")))
        bd, rows = im.get("boundary"), im.get("rows") or []
        if bd and im["coverage"] > 0:
            drop = 1 - bd["below"] / im["coverage"]
            i = next((k for k, x in enumerate(rows) if x["current"]), None)
            nxt = rows[i - 1]["spread"] if i else None
            t = (f"EBIT 下降 {_pct(drop, 0)} 才会降一档" if drop >= 0.3 else
                 f"离降档很近：EBIT 再降 {_pct(drop, 0)} 就降到 {bd['next']}")
            why = f"EBIT / Interest 跌破 {bd['below']:.2f}x 降到 {bd['next']}"
            if nxt is not None:
                why += f"，对应利差 {_pct(nxt, 2)}（多 {_bp(nxt - im['spread'])}）：新借的钱利息更高，已发债券价格下跌"
            pts.append(_pt(t, why + "。"))
    a = next((x for x in r["actual"] if x["vs_implied"] is not None), None)
    if a:
        d = a["vs_implied"]
        if d > 0:
            pts.append(_pt(f"实际评级 {a['rating']} 比隐含评级高 {d} 级",
                           "评级机构还看规模、行业地位、资产质量等定性因素；财务指标比评级显示的弱，"
                           "指标不改善时，评级下调的可能大于上调。"))
        elif d < 0:
            pts.append(_pt(f"实际评级 {a['rating']} 比隐含评级低 {-d} 级", "财务指标比评级显示的更好，评级有上调空间。"))
        else:
            pts.append(_pt(f"实际评级 {a['rating']} 与隐含评级一致", "评级和财务指标相符。"))
    comp, idx = sp.get("company") or [], sp.get("index")
    if comp and idx and comp[-1]["spread"] >= 0:
        c = comp[-1]
        iv = _index_at(idx, c["date"])
        if iv is not None:
            diff = c["spread"] - iv
            why = f"公司隐含利差 {_bp(c['spread'])}（{c['date']}，公允价值推算），{idx['rating']} 级指数同期 {_bp(iv)}。"
            why += ("债券投资者认为它比同评级公司安全得多，隐含评级可能低估了它的信用（例如一次性亏损拉低了 EBIT）。" if diff < -0.02 else
                    "债券投资者认为它比同评级公司更安全。" if diff < -0.005 else
                    "债券投资者比对同评级公司更担心，要更高的补偿。" if diff > 0.005 else "和同评级公司差不多。")
            pts.append(_pt(f"市场利差比 {idx['rating']} 级指数{'低' if diff < 0 else '高'} {_bp(abs(diff))}", why))
    dv = sp.get("divergence") or {}
    if dv.get("status") in ("背离", "一致") and dv.get("widen") is not None:
        w, ret = dv["widen"], dv["stock_return"]
        facts = f"隐含利差一年{'收窄' if w < 0 else '扩大'} {_bp(abs(w))}，股价一年 {_pct(ret)}。"
        if dv["status"] == "背离" and w < 0:
            pts.append(_pt("债市变乐观，股市变悲观", facts + "利差收窄说明债券投资者认为还债更有保障；股价下跌更可能反映对增长"
                           "或估值的担心，而不是违约风险。对债权人影响小，对股东是估值问题。"))
        elif dv["status"] == "背离":
            pts.append(_pt("债市在担心，股市还没反应", facts + "债券投资者对违约风险更敏感，利差扩大常常早于股价下跌；"
                           "持有股票要留意下行风险。"))
        else:
            pts.append(_pt("股债没有明显背离", facts + "利差变化不到 50bp 或股价变化不大，债市和股市没有给出相反的信号。"))
    return pts


def _treasury_on(d: date, tenor: float) -> float | None:
    from app.data_sources.rates import TreasuryProvider, _cfg

    cfgv = _cfg()["risk_free"]
    tenors = credit_config()["treasury_tenors"]
    col = min(tenors, key=lambda c: abs(tenors[c] - tenor))
    prov = TreasuryProvider()
    try:
        content, _, _ = prov._get(f"treasury_{d.year}.csv", cfgv["url"].format(year=d.year),
                                  (float(cfgv["ttl_hours"]) * 3600) if d.year == date.today().year else 10 ** 9)
    except DataUnavailable:
        return None
    import csv
    import io
    from datetime import datetime

    best = None
    for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
        raw, day = (row.get(col) or "").strip(), (row.get("Date") or "").strip()
        if not raw or not day:
            continue
        dd = datetime.strptime(day, "%m/%d/%Y").date()
        if dd <= d and (best is None or dd > best[0]):
            best = (dd, float(raw) / 100)
    return best[1] if best else None


def company_spread_history(f: Facts, portfolio: dict[str, Any], since: date | None, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """各期末：Long-Term Debt Fair Value / Total Debt（账面）≈ 组合价格 → 用当前清单的票息和期限求隐含利差（近似）。"""
    wac, wam = portfolio.get("wac"), portfolio.get("wam")
    if wac is None or not wam:
        return []
    out = []
    debt = {r.period_end: r.value for r in f.periods("total_debt")}
    for r in f.periods("long_term_debt_fair_value"):
        if since and r.period_end < since:
            continue
        d = debt.get(r.period_end)
        if not d:
            continue
        price = r.value / d * 100
        y = cr.ytm(price, wac, wam, int(cfg["coupon_frequency"]))
        t = _treasury_on(r.period_end, wam)
        if y is None or t is None:
            continue
        out.append({"date": r.period_end.isoformat(), "price": price, "yield": y, "spread": y - t})
    return out


def divergence(spreads: dict[str, Any], val: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any] | None:
    """股债信号背离：组合隐含利差一年扩大超过阈值，股价一年却没跌。"""
    pts = spreads.get("company") or []
    ret = val.get("return_12m")
    if len(pts) < 2 or ret is None:
        return {"status": "暂无", "text": "需要至少两期公允价值和 12 个月股价"}
    last = pts[-1]
    ld = date.fromisoformat(last["date"])
    base = next((p for p in reversed(pts[:-1]) if (ld - date.fromisoformat(p["date"])).days >= 300), None)
    if base is None:
        return {"status": "暂无", "text": "公允价值不足一年"}
    widen = last["spread"] - base["spread"]
    th = float(cfg["red_flags"]["spread_widen_bp"])
    if widen > th and ret >= 0:
        return {"status": "背离", "widen": widen, "stock_return": ret,
                "text": f"隐含利差一年扩大 {widen * 1e4:.0f}bp，股价一年 {_pct(ret)}：债市比股市更担心"}
    if widen < -th and ret < -0.2:
        return {"status": "背离", "widen": widen, "stock_return": ret,
                "text": f"隐含利差一年收窄 {-widen * 1e4:.0f}bp，股价一年 {_pct(ret)}：股市比债市更悲观"}
    return {"status": "一致", "widen": widen, "stock_return": ret,
            "text": f"隐含利差一年变化 {widen * 1e4:+.0f}bp，股价一年 {_pct(ret)}"}


# ---------------------------------------------------------------- 5. 条款与保护


def build_covenants(covs: list[Covenant], f: Facts, notes: dict[str, Any] | None) -> dict[str, Any]:
    metric_map = {"leverage": ("debt_to_ebitda", "Debt / EBITDA"), "secured_leverage": (None, None),
                  "interest_coverage": ("interest_coverage", "Interest Coverage")}
    items = []
    for c in covs:
        room = None
        if c.metric and c.threshold is not None and c.threshold_op:
            mid, name = metric_map.get(c.metric, (None, None))
            r = f.latest(mid) if mid else None
            if r is not None:
                room = {"metric_en": name, "value": r.value, "period": _label(r),
                        "headroom": cr.headroom(r.value, c.threshold, c.threshold_op),
                        "note": "GAAP 近似：契约用自己定义的 Consolidated EBITDA 等口径，实际余量可能不同"}
        items.append({"kind": c.kind, "title": c.title, "summary": c.summary, "applies_to": c.applies_to,
                      "metric": c.metric, "threshold": c.threshold, "threshold_op": c.threshold_op,
                      "needs_review": c.needs_review, "citations": c.citations, "headroom": room})
    dn = (notes or {}).get("notes") or {}
    return {"items": items, "revolver": dn.get("revolver"), "structure": dn.get("structure_note")}


def extraction_state(session: Session, company: Company, filing: Any) -> dict[str, Any]:
    jobs = session.scalars(select(ExtractionJob).where(ExtractionJob.company_id == company.id,
                                                       ExtractionJob.filing_id == filing.id,
                                                       ExtractionJob.task.in_(("extract_debt_terms",
                                                                               "extract_covenants")))).all()
    st = {j.task: {"status": j.status, "updated_at": j.updated_at.isoformat() if j.updated_at else None,
                   "error": j.error, "note": j.note} for j in jobs}
    return {"debt_terms": st.get("extract_debt_terms"), "covenants": st.get("extract_covenants"),
            "done": all(st.get(t, {}).get("status") == "done" for t in ("extract_debt_terms", "extract_covenants"))}


# ---------------------------------------------------------------- 6. 回收率


def _claims(bonds: list[dict[str, Any]], liquidity: dict[str, Any], f: Facts, cfg: dict[str, Any]) -> tuple[dict[str, float], list[str]]:
    notes = []
    claims: dict[str, float] = {}
    if bonds:
        for b in bonds:
            k = _class(b["seniority"], cfg)
            claims[k] = claims.get(k, 0.0) + (b["principal"] or 0)
        if any(b["seniority"] == "unknown" for b in bonds):
            notes.append("部分债务优先级未抽取，按 Senior Unsecured 计")
    else:
        td = f.latest("total_debt")
        if td is not None:
            claims["senior_unsecured"] = td.value
            notes.append("没有逐只清单，全部债务按 Senior Unsecured 计")
    if cfg["recovery"]["revolver_fully_drawn"] and liquidity.get("revolver_available"):
        loan = next((b for b in bonds if b["is_loan"] and b["seniority"] != "unknown"), None)
        k = _class(loan["seniority"], cfg) if loan else cfg["recovery"]["unknown_seniority_as"]
        claims[k] = claims.get(k, 0.0) + liquidity["revolver_available"]
        notes.append(f"假设违约前未用授信 {_usd(liquidity['revolver_available'])} 全部提用（计入 {cr.CLASS_LABELS[k]}）")
    return claims, notes


def build_recovery(f: Facts, bonds: list[dict[str, Any]], liquidity: dict[str, Any], ctx: Any,
                   cfg: dict[str, Any]) -> dict[str, Any]:
    from app.analysis.valuation_page import _industry_ref

    rc = cfg["recovery"]
    eb = f.latest("ebitda")
    mult = _industry_ref(ctx, "ev_ebitda")
    out: dict[str, Any] = {"ebitda": _val(eb), "ebitda_period": _label(eb), "multiple": mult, "base": None,
                           "bear": None, "unavailable_reason": None, "assumptions": rc}
    if eb is None or eb.value <= 0:
        out["unavailable_reason"] = "EBITDA 缺失或 ≤ 0"
        return out
    if mult is None:
        out["unavailable_reason"] = "没有行业 EV / EBITDA（Damodaran）"
        return out
    claims, notes = _claims(bonds, liquidity, f, cfg)
    out["notes"] = notes
    for s, eh, mh in (("base", rc["base_ebitda_haircut"], 0.0), ("bear", rc["bear_ebitda_haircut"], rc["bear_multiple_haircut"])):
        ev = eb.value * (1 - eh) * mult["value"] * (1 - mh)
        w = cr.waterfall(ev, claims, float(rc["admin_claims"]))
        d = w.as_dict()
        d["by_class"] = {k: w.recovery(k) for k in cr.CLASS_ORDER if claims.get(k, 0) > 0}
        d["ebitda_haircut"], d["multiple_haircut"] = eh, mh
        d["multiple"] = mult["value"] * (1 - mh)
        out[s] = d
    out["what"] = load_explain()["sections"]["recovery"].get("what")
    out["points"] = recovery_points(out)
    return out


def recovery_points(r: dict[str, Any]) -> list[dict[str, str]]:
    """回收率解读（规则）：违约时公司值多少 → 每一层拿回多少 → 股东剩多少。"""
    base, bear = r.get("base"), r.get("bear")
    if not base or not bear:
        return []
    m = r["multiple"]
    adm = float(r["assumptions"]["admin_claims"])
    pts = [_pt(f"如果违约，公司大约值 {_usd(bear['enterprise_value'])}（悲观）到 {_usd(base['enterprise_value'])}（正常）",
               f"正常情景 = EBITDA {_usd(r['ebitda'])}（{r['ebitda_period']}）× {m['industry']} 行业 EV / EBITDA {m['value']:.1f}x；"
               f"悲观情景 EBITDA 降 {_pct(bear['ebitda_haircut'], 0)}、倍数降 {_pct(bear['multiple_haircut'], 0)}。"
               f"先扣 {_pct(adm, 0)} 破产费用，剩下的按受偿顺序分。")]
    prior_claim = 0.0
    prior_labels: list[str] = []
    for c in bear["classes"]:
        b_rec = base["by_class"].get(c["class"])
        br = c["recovery"]
        why = (f"悲观情景可分配 {_usd(bear['distributable'])}；" +
               (f"先还排在前面的 {'、'.join(prior_labels)} {_usd(prior_claim)}，" if prior_labels else "") +
               f"{c['label']} 债权 {_usd(c['claim'])} 拿到 {_usd(c['recovered'])}。")
        if br is not None:
            why += (f"悲观情景每 $100 损失约 ${(1 - br) * 100:.0f}" +
                    ("，损失有限。" if round(br, 2) >= 0.7 else "，大部分本金拿不回来。" if br < 0.4 else "。"))
        pts.append(_pt(f"{c['label']}：每 $100 正常情景拿回 ${(b_rec or 0) * 100:.0f}，悲观情景 ${(br or 0) * 100:.0f}", why))
        prior_claim += c["claim"]
        prior_labels.append(c["label"])
    eq = bear["equity_residual"]
    pts.append(_pt("股东：" + (f"悲观情景还剩 {_usd(eq)}" if eq > 0 else "悲观情景什么都剩不下"),
                   "股东排在最后，企业价值先还完全部债务，剩下的才归股东。"
                   + ("" if eq > 0 else "这就是同一家公司“买债比买股安全”的原因。")))
    return pts


# ---------------------------------------------------------------- 7. 买股还是买债


def _valuation(session: Session, company: Company) -> dict[str, Any]:
    from app.analysis.valuation import compute_valuation, price_provider

    v = compute_valuation(session, company)
    out = {"market_cap": v["metrics"].get("market_cap"), "price": v.get("price"),
           "dividend_yield": (v["metrics"].get("dividend_yield") or {}).get("value"), "raw": v, "return_12m": None}
    try:
        s = price_provider().monthly(company.ticker)
        bars = s.bars
        if len(bars) >= 13:
            out["return_12m"] = bars[-1].adjusted_close / bars[-13].adjusted_close - 1
    except Exception:  # noqa: BLE001
        pass
    return out


def build_stock_vs_bond(session: Session, company: Company, ctx: Any, val: dict[str, Any], f: Facts,
                        rec: dict[str, Any], portfolio: dict[str, Any], liquidity: dict[str, Any],
                        cfg: dict[str, Any]) -> dict[str, Any]:
    from app.analysis.valuation_page import build_dcf

    out: dict[str, Any] = {"scenarios": [], "rows": [], "unavailable_reason": None, "default_trigger": None,
                           "assumptions": []}
    raw = val["raw"]
    price = (raw.get("price") or {}).get("close")
    try:
        dcf_res = build_dcf(session, company, ctx, raw)
    except Exception as e:  # noqa: BLE001
        out["unavailable_reason"] = f"DCF 无法计算：{e}"
        return out
    sc = dcf_res.get("scenarios") or {}
    if price is None or any((sc.get(s) or {}).get("per_share") is None for s in ("bear", "base", "bull")):
        out["unavailable_reason"] = "缺股价或 DCF 情景（见估值&投资 tab）"
        return out
    probs = {s: (sc[s]["params"].get("probability") or 0) for s in ("bear", "base", "bull")}
    tot = sum(probs.values()) or 1
    probs = {k: v / tot for k, v in probs.items()}
    # 违约触发（规则）
    dt = cfg["default_triggers"]
    eb, ie, oi = f.latest("ebitda"), f.latest("interest_expense"), f.latest("operating_income")
    reasons = []
    bear_cov = None
    if eb and ie and oi and ie.value > 0:
        bear_cov = (oi.value - eb.value * cfg["recovery"]["bear_ebitda_haircut"]) / ie.value
        if bear_cov < dt["bear_interest_coverage_below"]:
            reasons.append(f"Bear 情景 EBIT / Interest ≈ {bear_cov:.1f}x，低于 {dt['bear_interest_coverage_below']}x")
    if dt["maturities_exceed_liquidity"] and liquidity.get("shortfall"):
        reasons.append(f"未来 {liquidity['horizon_years']} 年到期本金超过现金 + 未用授信")
    default_bear = bool(reasons)
    out["default_trigger"] = {"bear_default": default_bear, "reasons": reasons, "bear_coverage": bear_cov}
    div = val.get("dividend_yield") or 0.0
    mcap = (val.get("market_cap") or {}).get("value")
    bear_rec = rec.get("bear") or {}
    labels = {"bear": "Bear", "base": "Base", "bull": "Bull"}
    out["scenarios"] = [{"key": s, "label": labels[s], "probability": probs[s],
                         "default": s == "bear" and default_bear} for s in ("bear", "base", "bull")]
    # 股票：1 年内股价回到该情景的 DCF 每股价值 + 股息；违约情景用回收率瀑布剩给股东的部分
    stock = {}
    for s in ("bear", "base", "bull"):
        if s == "bear" and default_bear and mcap:
            stock[s] = (bear_rec.get("equity_residual") or 0) / mcap - 1
        else:
            # 每股价值为负 = 股权价值归零，最多亏 100%
            stock[s] = max(-1.0, sc[s]["per_share"] / price - 1 + div)
    rows = [{"key": "equity", "label": "Stock", "returns": stock}]
    y = portfolio.get("yield")
    yield_basis = "组合隐含收益率（公允价值推算）" if y is not None else "加权平均票息（按面值）"
    y = y if y is not None else portfolio.get("wac")
    bond_price = (portfolio.get("price") or 100.0) / 100
    for cls, rr in (bear_rec.get("by_class") or {}).items():
        if y is None:
            break
        r = {}
        for s in ("bear", "base", "bull"):
            r[s] = (rr or 0) / bond_price - 1 if (s == "bear" and default_bear) else y
        rows.append({"key": cls, "label": cr.CLASS_LABELS[cls], "returns": r})
    for row in rows:
        row["expected"] = sum(probs[s] * row["returns"][s] for s in probs)
        row["max_loss"] = min(row["returns"].values())
    out["rows"] = rows
    out["assumptions"] = [
        "股票：1 年内股价回到该情景的 DCF 每股价值（估值&投资 tab），加股息率",
        f"债券：不违约时 1 年回报 ≈ {yield_basis}（价格不变）",
        "违约情景：债券按悲观回收率（回收率一节）÷ 当前组合价格；股票按瀑布剩给股东的部分 ÷ 市值",
        "概率与估值&投资 tab 的 DCF 情景概率相同",
    ]
    if y is None:
        out["unavailable_reason"] = "缺债券收益率（没有公允价值和票息）"
    return out


# ---------------------------------------------------------------- 信用红旗


def credit_flags(f: Facts, covs: list[Covenant], ratings: list[Rating], liquidity: dict[str, Any],
                 rating_out: dict[str, Any], cfg: dict[str, Any], cov_out: dict[str, Any]) -> list[dict[str, Any]]:
    rf = cfg["red_flags"]
    flags = []

    def add(fid: str, title: str, status: str, detail: str) -> None:
        flags.append({"id": fid, "title": title, "status": status, "detail": detail})

    nd = [r.value for r in f.fy_series("net_debt_to_ebitda") if r.value is not None]
    streak = cr.rising_streak(nd)
    n = int(rf["leverage_rise_years"])
    add("leverage_rising", "杠杆持续上升", "警示" if streak >= n else ("关注" if streak == n - 1 else "正常"),
        f"Net Debt / EBITDA 连续 {streak} 个财年上升" + (f"，最新 {nd[-1]:.1f}x" if nd else ""))
    # 只看维持型契约（发生型超限只限制新举债 / 分红，不构成违约）。GAAP 近似为负 ≠ 已违约：
    # 契约用自己的 Consolidated EBITDA（通常加回减值、重组等），公司没披露违约时多半是口径差异 → 只标“关注”。
    tight = [c for c in cov_out["items"] if c["kind"] == "maintenance" and c["headroom"]
             and c["headroom"]["headroom"] is not None and c["headroom"]["headroom"] < rf["covenant_headroom_warn"]]
    over = [c for c in tight if c["headroom"]["headroom"] < 0]
    add("covenant_headroom", "契约余量缩小",
        "关注" if tight and len(over) == len(tight) else ("警示" if tight else ("正常" if cov_out["items"] else "暂无")),
        "；".join(f"{c['title']} 余量 {_pct(c['headroom']['headroom'], 0)}（GAAP 近似）" for c in tight)
        + ("。GAAP 近似已超阈值，但契约按调整后 EBITDA 计算，申报未提违约，多为口径差异，需核对" if over else "")
        if tight else ("各维持型契约余量充足或未抽到阈值" if cov_out["items"] else "条款未抽取"))
    neg = [r for r in ratings if cr.negative_outlook(r.outlook)]
    add("outlook_negative", "评级展望转负面", "警示" if neg else ("正常" if ratings else "暂无"),
        "；".join(f"{r.agency} {r.rating} 展望 {r.outlook}" for r in neg) or ("没有负面展望" if ratings else "申报未披露评级"))
    sf = liquidity.get("shortfall")
    add("maturity_liquidity", f"{liquidity['horizon_years']} 年内大额到期但流动性不足",
        "警示" if sf else ("正常" if sf is not None else "暂无"),
        f"未来 {liquidity['horizon_years']} 年到期 {_usd(liquidity.get('due_within_horizon'))}，"
        f"可动用 {_usd(liquidity.get('available'))}" if sf is not None else "缺到期表或现金数据")
    buy, fcf = f.latest("share_repurchases"), f.latest("free_cash_flow")
    tds = [r.value for r in f.fy_series("total_debt", 2) if r.value is not None]
    if buy and fcf and len(tds) == 2:
        bad = buy.value > fcf.value * rf["debt_funded_buyback_ratio"] and tds[1] > tds[0]
        add("debt_buyback", "借债回购", "警示" if bad else "正常",
            f"回购 {_usd(buy.value)}、FCF {_usd(fcf.value)}，Total Debt {'增加' if tds[1] > tds[0] else '没有增加'}")
    else:
        add("debt_buyback", "借债回购", "暂无", "缺回购、FCF 或两年债务数据")
    dv = rating_out["spreads"].get("divergence") or {}
    st = dv.get("status")
    add("spread_vs_stock", "利差扩大但股价未跌", "警示" if st == "背离" and (dv.get("widen") or 0) > 0 else
        ("暂无" if st in (None, "暂无") else "正常"), dv.get("text") or "暂无")
    return flags


# ---------------------------------------------------------------- 8. 信用总结


def build_summary(page: dict[str, Any], implied: dict[str, Any], ratings: list[Rating], liquidity: dict[str, Any],
                  flags: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    """信用总结（用户 2026-12-06 第二轮）：违约风险档 + 一句结论，然后编号要点，每条 = 观点 + 数据理由。全部规则。"""
    bands = cfg["risk_bands"]
    actual_sp = next((cr.to_sp(r.rating) for r in ratings if cr.to_sp(r.rating)), None)
    ref = actual_sp or implied.get("sp")
    level = None
    heads: list[str] = []
    pts: list[dict[str, str]] = []
    rp = (page.get("ratings") or {}).get("points") or []
    if ref:
        b = cr.bucket(ref)
        level = "低" if b in bands["low"] else ("中" if b in bands["medium"] else "高")
        heads.append(f"申报披露评级 {ref}" if actual_sp else f"隐含评级 {implied['rating']}")
        why = (f"{'申报披露的评级' if actual_sp else '公司没有在申报里披露评级，按付息能力推算'}：{ref}，"
               f"属于{'投资级' if b in ('AAA', 'AA', 'A', 'BBB') else '投机级'}。")
        if implied.get("coverage") is not None:
            why += f"EBIT / Interest {implied['coverage']:.1f}x（{implied['period']}）对应 {implied['rating']}。"
        mkt = next((x for x in rp if x["text"].startswith("市场利差")), None)
        if mkt:
            why += mkt["text"] + "：" + mkt["why"]
        pts.append(_pt(f"信用等级相当于 {ref}", why))
    lev = _overview_card(page, "net_debt_to_ebitda")
    if lev and lev.get("band"):
        heads.append(_lev_label(lev["band"]))
    ov = (page.get("overview") or {}).get("summary") or {}
    pts.extend(ov.get("points", [])[:3])
    if liquidity.get("shortfall"):
        heads.append(f"{liquidity['horizon_years']} 年内到期超过现金")
        if level in ("低", "中"):
            level = {"低": "中", "中": "高"}[level]
    bear = ((page.get("recovery") or {}).get("bear")) or {}
    if bear.get("classes"):
        parts = [f"{c['label']} 约 {_pct(c['recovery'], 0)}" for c in bear["classes"]]
        eq = bear.get("equity_residual") or 0
        pts.append(_pt("违约时的回收率（悲观）：" + "，".join(parts),
                       "受偿顺序决定损失；" + ("股东什么都剩不下。" if eq <= 0 else f"股东还剩 {_usd(eq)}。")
                       + "买债时选排在前面的那一层。"))
    for fl in flags:
        if fl["status"] in ("警示", "关注") and fl["id"] != "maturity_liquidity":
            d = fl["detail"]
            pts.append(_pt(f"{fl['status']}：{fl['title']}", d if d.endswith("。") else d + "。"))
            if fl["status"] == "警示":
                heads.append(fl["title"])
    dv = next((x for x in rp if x["text"] in ("债市变乐观，股市变悲观", "债市在担心，股市还没反应")), None)
    if dv:
        pts.append(dv)
    headline = (f"违约风险{level}" if level else "违约风险暂无法判断") + ("：" + "、".join(heads[:4]) if heads else "")
    return {"level": level, "headline": headline, "points": pts}


def _overview_card(page: dict[str, Any], mid: str) -> dict[str, Any] | None:
    return next((c for g in (page.get("overview") or {}).get("groups", []) for c in g["cards"] if c["metric_id"] == mid), None)


def _signed(v: float) -> str:
    return f"{'+' if v >= 0 else ''}{v * 100:.1f}%"


def build_invest_summary(page: dict[str, Any], implied: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """投资总结（规则，用户 2026-12-06 第三轮）：一句结论（买股还是买债、买哪一层），然后编号分点说明理由；
    个人投资者怎么落地（起投、流动性、ETF）也作为一条要点，不再单独成框。"""
    sb = page.get("stock_vs_bond") or {}
    pf = (page.get("overview") or {}).get("portfolio") or {}
    rows = sb.get("rows") or []
    stock = next((r for r in rows if r["key"] == "equity"), None)
    bonds = [r for r in rows if r["key"] != "equity"]
    retail = cfg["retail"]
    ref = implied.get("sp")
    ig = ref is not None and cr.bucket(ref) in ("AAA", "AA", "A", "BBB")
    out: dict[str, Any] = {"headline": None, "stance": None, "points": []}
    if sb.get("unavailable_reason") or stock is None or not bonds:
        out["headline"] = f"暂无：{sb.get('unavailable_reason') or '缺股票或债券回报情景'}"
        return out
    best = max(bonds, key=lambda r: (r["expected"], r["max_loss"]))
    bl = best["label"]
    if best["expected"] < 0 and stock["expected"] < 0:
        stance = "neither"
        head = (f"股票和债券的期望回报都为负（股票 {_signed(stock['expected'])}，{bl} {_signed(best['expected'])}），"
                "现在都缺乏吸引力")
    elif best["expected"] >= stock["expected"] and best["max_loss"] >= stock["max_loss"]:
        stance = "bond"
        head = (f"{bl} 债券比股票更有吸引力：期望回报更高（{_signed(best['expected'])} vs {_signed(stock['expected'])}），"
                f"最坏情况也更小（{_signed(best['max_loss'])} vs {_signed(stock['max_loss'])}）")
    elif best["max_loss"] > stock["max_loss"]:
        stance = "mixed"
        head = (f"股票期望回报更高（{_signed(stock['expected'])}），但 {bl} 债券的下行小得多"
                f"（最坏 {_signed(best['max_loss'])}，股票 {_signed(stock['max_loss'])}）：看重安全选债，愿意赌上涨选股")
    else:
        stance = "stock"
        head = f"股票在期望回报（{_signed(stock['expected'])}）和下行风险上都不比债券差"
    out["headline"], out["stance"] = head, stance

    scen = sb.get("scenarios") or []
    probs = "、".join(f"{x['label']} {_pct(x['probability'], 0)}" for x in scen)
    bear_default = any(x["key"] == "bear" and x["default"] for x in scen)
    dt = sb.get("default_trigger") or {}
    r, br = stock["returns"], best["returns"]
    lab = {x["key"]: x["label"] for x in scen}
    pts: list[dict[str, str]] = []

    # 1 期望回报：两边每个情景的回报
    why = (f"按估值&投资 tab 的 DCF 情景概率（{probs}）加权。"
           f"股票：{'、'.join(f'{lab.get(k, k)} {_signed(v)}' for k, v in r.items())}；"
           f"{bl} 债券：{'、'.join(f'{lab.get(k, k)} {_signed(v)}' for k, v in br.items())}。")
    if bear_default:
        why += "Bear 情景按违约算（" + "；".join(dt.get("reasons") or []) + "），债券按悲观回收率拿回本金。"
    pts.append(_pt(f"期望 1 年回报：{bl} {_signed(best['expected'])}，股票 {_signed(stock['expected'])}", why))

    # 2 股票回报靠哪个情景：只有一个情景赚钱时，结论高度依赖它
    probs_k = {x["key"]: x["probability"] for x in scen}
    contrib = {k: probs_k.get(k, 0) * v for k, v in r.items()}
    winners = [k for k, v in r.items() if v > 0]
    if len(winners) == 1 and stock["expected"] > 0:
        k = winners[0]
        pts.append(_pt(f"股票的期望回报全靠 {lab.get(k, k)} 情景",
                       f"{lab.get(k, k)} 情景贡献 {_signed(contrib[k])}，其余情景合计 {_signed(stock['expected'] - contrib[k])}。"
                       f"只要 {lab.get(k, k)} 情景的假设（增长、利润率）稍微保守一点，股票的期望回报就会大幅下降；"
                       "先到估值&投资 tab 核对 DCF 假设，再看这个结论。"))
    elif stock["expected"] < 0 and r.get("bull", 0) > 0:
        pts.append(_pt("股票只有乐观情景才赚钱",
                       f"Bull {_signed(r['bull'])}，但 Base {_signed(r.get('base', 0))}；概率加权后为负。"))

    # 3 最坏情况
    pts.append(_pt(f"最坏情况：{bl} {_signed(best['max_loss'])}，股票 {_signed(stock['max_loss'])}",
                   "债券的回报有上限（不违约就拿约定的收益率），但违约时按受偿顺序拿回本金，跌幅有底；"
                   "股票上不封顶，但排在所有债权人后面，违约时通常归零。"
                   + (f"这里的 {_signed(best['max_loss'])} 来自 Bear 情景违约后的回收折损。" if bear_default else "")))

    # 4 利差补偿：够不够，换成每 $10,000 的利息说明
    sp, im_sp, y = pf.get("spread"), implied.get("spread"), pf.get("yield")
    if sp is not None and sp >= 0 and im_sp is not None:
        why = f"组合隐含利差 {_bp(sp)}，隐含评级 {implied['rating']} 对应的合理利差 {_bp(im_sp)}。"
        if y is not None:
            why += (f"直观地说：买 $10,000 这家公司的债，一年收益约 ${y * 1e4:,.0f}，"
                    f"其中约 ${sp * 1e4:,.0f} 是承担违约风险的额外补偿（其余是同期国债就有的收益）。")
        if sp >= im_sp:
            pts.append(_pt("利差补偿充分", why + "市场给的补偿不低于付息能力对应的水平，违约风险有足够的利息补偿。"))
        else:
            pts.append(_pt("利差补偿偏低", why + "债券价格已经假设公司信用比 GAAP 指标显示的更好；"
                                            "指标不改善时利差可能扩大，债券价格下跌。"))

    # 5 买哪一层
    bear_cls = (((page.get("recovery") or {}).get("bear")) or {}).get("classes") or []
    if len(bear_cls) > 1:
        top = max(bear_cls, key=lambda c: c["recovery"] or 0)
        pts.append(_pt(f"买债选 {top['label']}",
                       "；".join(f"{c['label']} 悲观回收 {_pct(c['recovery'], 0)}" for c in bear_cls)
                       + "。同一家公司，排在前面的债券违约时拿回更多，收益率通常低一些；"
                       f"在债券清单一节按 Seniority 列找 {top['label']} 的券。"))

    # 6 个人投资者怎么落地（原“个人投资者买公司债”框）
    etf_label = "投资级公司债 ETF" if ig else "高收益债 ETF"
    etfs = " / ".join(retail["etfs"]["investment_grade" if ig else "high_yield"])
    notes = "；".join(n.rstrip("。") for n in retail["notes"])
    if stance in ("bond", "mixed"):
        txt = f"个人投资者怎么买：单只 {bl} 债券或 {etf_label}"
        why = (f"单只债券在券商的债券平台按 CUSIP 买，锁定这家公司的收益率和受偿顺序。门槛：{notes}。"
               f"只想要信用利差、不想押一家公司，可以看 {etf_label}（{etfs}）：分散到几百家发行人，随时可在交易所买卖，"
               "但收益率和风险是整个指数的，不是这家公司的。")
    else:
        txt = "个人投资者：这家公司的债现在不是首选"
        why = (f"即使要买，单只公司债门槛也高：{notes}。"
               f"想配置信用债可以看 {etf_label}（{etfs}），分散单一公司的违约风险。")
    pts.append(_pt(txt, why))

    # 7 会改变结论的信号
    watch = []
    if implied.get("boundary"):
        bd = implied["boundary"]
        watch.append(f"EBIT / Interest 跌破 {bd['below']:.2f}x（隐含评级降到 {bd['next']}）")
    lev = _overview_card(page, "net_debt_to_ebitda")
    if lev and lev.get("value") is not None:
        watch.append(f"Net Debt / EBITDA 继续上升（现在 {lev['value']:.1f}x）")
    liq = page.get("liquidity") or {}
    if liq.get("due_within_horizon"):
        watch.append(f"未来 {liq['horizon_years']} 年到期 {_usd(liq['due_within_horizon'])} 能否顺利再融资")
    for c in (page.get("covenants") or {}).get("items", []):
        h = c.get("headroom") or {}
        if c.get("kind") == "maintenance" and h.get("headroom") is not None:
            watch.append(f"{c['title']} 余量（现在 {_pct(h['headroom'], 0)}，GAAP 近似）")
    if watch:
        pts.append(_pt("会改变结论的信号", "；".join(watch[:4]) + "。这些恶化时，债券的违约风险和股票的下行风险都会上升；"
                                          "反过来，杠杆下降、付息能力改善会让利差收窄、债券价格上涨。"))
    out["points"] = pts
    return out
