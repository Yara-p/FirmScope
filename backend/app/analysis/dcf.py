"""DCF 情景分析、反推隐含增长（SPEC 8.5 第 3、5 项）。全部确定性计算，不调用 LLM。

模型（用户 2026-12-06 批准的口径，参数在 config/valuation.yaml）：
- 起点 Revenue = 最新 TTM（比最新财年新时）或最新财年。
- 第 1–5 年营收增速 g；第 6–10 年线性降到永续增长率 gT；每年 FCF = Revenue × FCF Margin。
- 终值 = FCF₁₀ × (1 + gT) / (WACC − gT)；年末折现；EV − Net Debt = 股权价值；÷ Shares Outstanding = 每股价值。
- 默认值：
  · g（用户 2026-12-15 加一致预期锚定）：长期部分 = 公司 Revenue 3Y CAGR 与 Damodaran 行业 Expected Revenue
    Growth 的平均 / 较小 / 较大；有分析师一致预期时，前 n 年（n ≤ 2）用一致预期年化增速（均值 / 最低 / 最高），
    g = n/5 × 一致预期 + (5 − n)/5 × 长期部分；限制在 [growth_floor, growth_cap]。
  · FCF Margin：最近 5 个财年（默认扣 SBC：(FCF − SBC) / Revenue）；基准 = 中位数，悲观 = 第 25 百分位，
    乐观 = 第 75 百分位（2026-12-15 起，原为平均 / 最低 / 最高）。
- 区间（2026-12-15）：三个情景的参数当作三角分布的 最小 / 最可能 / 最大，各参数独立抽样，固定随机种子
  蒙特卡洛 → P10 / P50 / P90；另做龙卷风敏感性（一次只动一个参数）。
  · WACC（CAPM）：Ke = 10Y 国债 + 行业 Beta × 隐含 ERP；Kd = 10Y 国债 + 行业信用利差；
    权重 = Market Cap 与 Total Debt；悲观 +1pp、乐观 −1pp。
  · gT = min(10Y 国债, terminal_growth_cap)。
- FCF = Operating Cash Flow − Capex，已扣利息（不是严格的 FCFF），按 WACC 折现是常见简化，结果里注明。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.benchmarks import IndustryContext, company_value
from app.config import get_settings, load_yaml_config
from app.data_sources import rates
from app.data_sources.base import DataUnavailable
from app.models import Company, MetricValue

SCENARIOS = ("bear", "base", "bull")
SCENARIO_LABELS = {"bear": "Bear", "base": "Base", "bull": "Bull"}
PARAMS = ("growth", "fcf_margin", "wacc", "terminal_growth", "probability")


def dcf_config() -> dict[str, Any]:
    return load_yaml_config("valuation")


def rate_providers() -> tuple[rates.TreasuryProvider, rates.DamodaranERPProvider]:
    """测试里 monkeypatch，避免联网。"""
    return rates.treasury, rates.damodaran_erp


def estimates_provider() -> Any:
    """一致预期和股价同一个 Alpha Vantage provider（测试里 conftest 替换成离线夹具）。"""
    from app.analysis import valuation
    return valuation.price_provider()


def wacc_file(period: str) -> Path:
    """已下载的 Damodaran wacc.xls（测试里 monkeypatch 到夹具目录）。"""
    return get_settings().data_dir / "raw" / "damodaran" / period / "wacc.xls"


# ---------------------------------------------------------------- 核心计算


@dataclass(frozen=True)
class DcfResult:
    per_share: float
    enterprise_value: float
    equity_value: float
    pv_fcf: float
    pv_terminal: float
    terminal_share: float
    rows: list[dict[str, float]]


def run_dcf(revenue0: float, growth: float, margin: float, wacc: float, terminal_growth: float, *,
            net_debt: float, shares: float, years: int = 10, high_growth_years: int = 5) -> DcfResult:
    if wacc <= terminal_growth:
        raise ValueError("WACC 必须高于永续增长率")
    if shares <= 0:
        raise ValueError("股数必须为正")
    rev, pv, rows = revenue0, 0.0, []
    fcf, df = 0.0, 1.0
    fade = years - high_growth_years
    for t in range(1, years + 1):
        g = growth if t <= high_growth_years else growth + (terminal_growth - growth) * (t - high_growth_years) / fade
        rev *= 1 + g
        fcf = rev * margin
        df = (1 + wacc) ** t
        pv += fcf / df
        rows.append({"year": t, "growth": g, "revenue": rev, "fcf": fcf, "discount_factor": 1 / df, "pv": fcf / df})
    tv = fcf * (1 + terminal_growth) / (wacc - terminal_growth)
    pv_tv = tv / df
    ev = pv + pv_tv
    equity = ev - net_debt
    return DcfResult(equity / shares, ev, equity, pv, pv_tv, pv_tv / ev if ev else float("nan"), rows)


def solve_growth(target_per_share: float, revenue0: float, margin: float, wacc: float, terminal_growth: float, *,
                 net_debt: float, shares: float, lo: float, hi: float, years: int = 10,
                 high_growth_years: int = 5) -> float | None:
    """二分法求第 1–5 年增速，使每股价值 = 目标价；margin ≤ 0 或目标不在区间内返回 None。"""
    if margin <= 0:
        return None

    def f(g: float) -> float:
        return run_dcf(revenue0, g, margin, wacc, terminal_growth, net_debt=net_debt, shares=shares, years=years,
                       high_growth_years=high_growth_years).per_share - target_per_share

    flo, fhi = f(lo), f(hi)
    if flo > 0 or fhi < 0:
        return None
    for _ in range(100):
        mid = (lo + hi) / 2
        if f(mid) > 0:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-7:
            break
    return (lo + hi) / 2


# ---------------------------------------------------------------- 默认假设


def _fy_rows(session: Session, company: Company, metric_id: str, n: int) -> list[MetricValue]:
    rows = list(session.scalars(select(MetricValue).where(
        MetricValue.company_id == company.id, MetricValue.metric_id == metric_id, MetricValue.period_type == "FY",
        MetricValue.value.is_not(None)).order_by(MetricValue.fiscal_year.desc()).limit(n)))
    return rows


def margin_history(session: Session, company: Company, years: int, deduct_sbc: bool) -> list[dict[str, Any]]:
    fcf = {r.fiscal_year: r for r in _fy_rows(session, company, "fcf_margin", years)}
    sbc = {r.fiscal_year: r for r in _fy_rows(session, company, "sbc_to_revenue", years)}
    out = []
    for fy in sorted(fcf, reverse=True):
        m = fcf[fy].value
        item: dict[str, Any] = {"fiscal_year": fy, "fcf_margin": m, "sbc_to_revenue": sbc[fy].value if fy in sbc else None}
        if deduct_sbc:
            if fy not in sbc:
                continue   # 缺 SBC 的年份不参与（不按 0 计）
            item["value"] = m - sbc[fy].value  # type: ignore[operator]
        else:
            item["value"] = m
        out.append(item)
    return out


def _stat(ctx: IndustryContext, key: str) -> dict[str, Any] | None:
    st = ctx.stats["damodaran"].get(key)
    if st is None or st.value is None:
        return None
    return {"value": st.value, "label": st.label, "period": st.period, "industry": ctx.damodaran,
            "file": st.dataset.file_name, "url": st.dataset.url}


def wacc_inputs(session: Session, company: Company, ctx: IndustryContext, market_cap: float | None) -> dict[str, Any]:
    """CAPM WACC 的全部输入和结果；缺任何一项时 value 为 None 并给出原因。"""
    cfg = dcf_config()
    out: dict[str, Any] = {"value": None, "unavailable_reason": None, "inputs": {}}
    tr, erp_p = rate_providers()
    try:
        rf = tr.ten_year()
        out["inputs"]["risk_free"] = rf.as_dict()
    except DataUnavailable as e:
        out["unavailable_reason"] = f"无风险利率：{e.reason}"
        return out
    try:
        erp = erp_p.latest()
        out["inputs"]["erp"] = erp.as_dict()
    except DataUnavailable as e:
        out["unavailable_reason"] = f"ERP：{e.reason}"
        return out
    beta, kd_ind, ref = _stat(ctx, "beta"), _stat(ctx, "cost_of_debt"), _stat(ctx, "wacc")
    out["inputs"] |= {"beta": beta, "industry_cost_of_debt": kd_ind, "industry_wacc": ref}
    if ctx.damodaran is None:
        out["unavailable_reason"] = ctx.damodaran_reason or "找不到 Damodaran 行业"
        return out
    if beta is None or kd_ind is None:
        out["unavailable_reason"] = "Damodaran wacc.xls 缺该行业的 Beta / Cost of Debt（需导入 wacc.xls）"
        return out
    if market_cap is None:
        out["unavailable_reason"] = "缺 Market Cap，无法计算权重"
        return out
    period = kd_ind["period"]
    rf_dam = rates.damodaran_wacc_riskfree(wacc_file(period))
    if rf_dam is None:
        out["unavailable_reason"] = "读不到 wacc.xls 表头的 Long Term Treasury bond rate，无法换算信用利差"
        return out
    debt = company_value(session, company, "total_debt")
    d = debt["value"] if debt else 0.0
    tax = float(cfg["wacc"]["marginal_tax_rate"])
    ke = rf.value + beta["value"] * erp.value
    spread = kd_ind["value"] - rf_dam
    kd = rf.value + spread
    wd = d / (d + market_cap) if d + market_cap > 0 else 0.0
    value = ke * (1 - wd) + kd * (1 - tax) * wd
    out["value"] = value
    out["inputs"] |= {
        "cost_of_equity": ke, "credit_spread": spread, "damodaran_riskfree": rf_dam, "pre_tax_cost_of_debt": kd,
        "marginal_tax_rate": tax, "total_debt": debt, "market_cap": market_cap, "debt_weight": wd,
    }
    out["formula"] = ("WACC = Ke × E/(D+E) + Kd × (1 − t) × D/(D+E)；Ke = Rf + Beta × ERP；"
                      "Kd = Rf + (行业 Cost of Debt − Damodaran 所用国债利率)")
    if debt is None:
        out["note"] = "未取到 Total Debt，按无债务计算"
    return out


def consensus_growth(session: Session, company: Company, max_years: int = 2) -> dict[str, Any]:
    """分析师一致预期营收 → 年化增速（相对最新财年实际营收）。

    取财年结束日晚于最新实际财年、且相隔不超过 max_years 年的最远一期：g = (预期营收 / 实际营收)^(1/n) − 1；
    均值 / 最低 / 最高 各算一次。缺数据返回 {"growth": None, "unavailable_reason": ...}。"""
    out: dict[str, Any] = {"growth": None, "unavailable_reason": None}
    rows = _fy_rows(session, company, "revenue", 1)
    if not rows or not rows[0].value or rows[0].value <= 0:
        out["unavailable_reason"] = "缺最新财年 Revenue"
        return out
    actual = rows[0]
    try:
        est = estimates_provider().estimates(company.ticker)
    except DataUnavailable as e:
        out["unavailable_reason"] = e.reason
        return out
    out |= {"source": "Alpha Vantage EARNINGS_ESTIMATES", "url": est.url,
            "fetched_at": est.fetched_at.isoformat(), "stale": est.stale}
    fy_end: date = actual.period_end
    picks = []
    for a in est.annual:
        n = round((a.fiscal_year_end - fy_end).days / 365.25)
        if 1 <= n <= max_years and a.revenue_avg and a.revenue_avg > 0:
            picks.append((n, a))
    out["estimates"] = [{"fiscal_year_end": a.fiscal_year_end.isoformat(), "years_ahead": n, "revenue_avg": a.revenue_avg,
                         "revenue_low": a.revenue_low, "revenue_high": a.revenue_high,
                         "analysts": a.revenue_analysts} for n, a in picks]
    out["actual"] = {"fiscal_year": actual.fiscal_year, "period_end": fy_end.isoformat(), "revenue": actual.value}
    if not picks:
        out["unavailable_reason"] = "没有最新财年之后 1–2 年的营收预期"
        return out
    n, a = max(picks, key=lambda x: x[0])

    def ann(v: float | None) -> float | None:
        return (v / actual.value) ** (1 / n) - 1 if v and v > 0 else None

    g_avg = ann(a.revenue_avg)
    g_lo, g_hi = ann(a.revenue_low), ann(a.revenue_high)
    out["years"] = n
    out["used"] = {"fiscal_year_end": a.fiscal_year_end.isoformat(), "analysts": a.revenue_analysts}
    out["growth"] = {"bear": g_lo if g_lo is not None else g_avg, "base": g_avg,
                     "bull": g_hi if g_hi is not None else g_avg}
    out["formula"] = f"(财年 {a.fiscal_year_end.isoformat()} 营收预期 ÷ FY{actual.fiscal_year} 实际营收)^(1/{n}) − 1"
    return out


def default_assumptions(session: Session, company: Company, ctx: IndustryContext, *, market_cap: float | None,
                        deduct_sbc: bool) -> dict[str, Any]:
    """三个情景的默认参数 + 每个参数的来源说明；缺数据时对应参数为 None。"""
    cfg = dcf_config()["dcf"]
    shift = float(dcf_config()["wacc"]["scenario_shift"])
    cap, floor = float(cfg["growth_cap"]), float(cfg["growth_floor"])
    src: dict[str, Any] = {}

    # 增速：长期部分（历史 / 行业）
    cands = []
    hist = company_value(session, company, "revenue_cagr_3y")
    if hist:
        cands.append({"key": "company", "label": f"Revenue 3Y CAGR（{hist['label']}）", "value": hist["value"]})
    ind = _stat(ctx, "expected_revenue_growth_2y")
    if ind:
        cands.append({"key": "industry", "label": f"Damodaran {ind['industry']} {ind['label']}", "value": ind["value"]})
    growth: dict[str, float | None] = dict.fromkeys(SCENARIOS)
    clamped = False
    cons = consensus_growth(session, company, int(cfg.get("consensus_years", 2)))
    long: dict[str, float] | None = None
    if cands:
        vals = [c["value"] for c in cands]
        long = {"bear": min(vals), "base": sum(vals) / len(vals), "bull": max(vals)}
    hg = int(cfg["high_growth_years"])
    raw: dict[str, float] | None = None
    if cons.get("growth") and long:
        n = cons["years"]
        w_c = n / hg
        raw = {s: w_c * cons["growth"][s] + (1 - w_c) * long[s] for s in SCENARIOS}
        rule = (f"前 {n} 年用分析师一致预期，后 {hg - n} 年用历史 / 行业：g = {n}/{hg} × 一致预期 + {hg - n}/{hg} × 长期；"
                "基准 = 均值 + 平均，悲观 = 最低估计 + 较小值，乐观 = 最高估计 + 较大值")
    elif cons.get("growth"):
        raw = dict(cons["growth"])
        rule = "只有一致预期：基准 = 均值，悲观 = 最低估计，乐观 = 最高估计"
    elif long:
        raw = long
        rule = "基准 = 平均，悲观 = 较小值，乐观 = 较大值（无分析师一致预期）"
    else:
        rule = ""
    if raw:
        for k, v in raw.items():
            growth[k] = min(max(v, floor), cap)
            clamped |= growth[k] != v
    src["growth"] = {"candidates": cands, "consensus": cons, "long": long, "rule": rule,
                     "clamp": [floor, cap], "clamped": clamped,
                     "unavailable_reason": None if raw else "缺 Revenue 3Y CAGR、行业预期增速和分析师一致预期"}

    # FCF Margin
    hist_m = margin_history(session, company, int(cfg["fcf_margin_years"]), deduct_sbc)
    margin: dict[str, float | None] = dict.fromkeys(SCENARIOS)
    if hist_m:
        vals = np.array([h["value"] for h in hist_m])
        q1, med, q3 = (float(np.percentile(vals, q)) for q in (25, 50, 75))
        margin = {"bear": q1, "base": med, "bull": q3}
    src["fcf_margin"] = {
        "history": hist_m, "deduct_sbc": deduct_sbc,
        "rule": f"最近 {cfg['fcf_margin_years']} 个财年{'（FCF − SBC）/ Revenue' if deduct_sbc else ' FCF Margin'}："
                "基准 = 中位数，悲观 = 第 25 百分位，乐观 = 第 75 百分位（线性插值；排除单个异常年份）",
        "unavailable_reason": None if hist_m else "缺最近财年的 FCF Margin" + ("（或 SBC）" if deduct_sbc else ""),
    }

    # WACC
    w = wacc_inputs(session, company, ctx, market_cap)
    wacc: dict[str, float | None] = dict.fromkeys(SCENARIOS)
    if w["value"] is not None:
        wacc = {"bear": w["value"] + shift, "base": w["value"], "bull": w["value"] - shift}
    src["wacc"] = {**w, "rule": f"悲观 +{shift * 100:g}pp，乐观 −{shift * 100:g}pp"}

    # 永续增长
    tg: float | None = None
    rf = (w["inputs"].get("risk_free") or {}).get("value")
    tcap = float(cfg["terminal_growth_cap"])
    if rf is not None:
        tg = min(rf, tcap)
    src["terminal_growth"] = {"rule": f"min(10Y 国债收益率, {tcap * 100:g}%)", "risk_free": rf,
                              "unavailable_reason": None if tg is not None else "缺 10Y 国债收益率"}
    probs = cfg["probabilities"]
    src["probability"] = {"rule": "config/valuation.yaml dcf.probabilities"}
    scen = {s: {"growth": growth[s], "fcf_margin": margin[s], "wacc": wacc[s], "terminal_growth": tg,
                "probability": float(probs[s])} for s in SCENARIOS}
    return {"scenarios": scen, "sources": src}


# ---------------------------------------------------------------- 组合


def evaluate(scenarios: dict[str, dict[str, float | None]], *, revenue0: float | None, net_debt: float | None,
             shares: float | None, price: float | None) -> dict[str, Any]:
    """按参数算三个情景、概率加权值；缺参数的情景给出原因。"""
    cfg = dcf_config()["dcf"]
    years, hg = int(cfg["years"]), int(cfg["high_growth_years"])
    out: dict[str, Any] = {}
    missing_base = [n for n, v in (("Revenue", revenue0), ("Net Debt", net_debt), ("Shares Outstanding", shares))
                    if v is None]
    for s in SCENARIOS:
        p = scenarios[s]
        res: dict[str, Any] = {"params": p, "label": SCENARIO_LABELS[s], "per_share": None, "upside": None,
                               "unavailable_reason": None}
        miss = missing_base + [k for k in ("growth", "fcf_margin", "wacc", "terminal_growth") if p.get(k) is None]
        if miss:
            res["unavailable_reason"] = "缺 " + "、".join(miss)
        else:
            try:
                r = run_dcf(revenue0, p["growth"], p["fcf_margin"], p["wacc"], p["terminal_growth"],  # type: ignore[arg-type]
                            net_debt=net_debt, shares=shares, years=years, high_growth_years=hg)  # type: ignore[arg-type]
                res |= {"per_share": r.per_share, "enterprise_value": r.enterprise_value,
                        "equity_value": r.equity_value, "pv_fcf": r.pv_fcf, "pv_terminal": r.pv_terminal,
                        "terminal_share": r.terminal_share, "rows": r.rows,
                        "upside": r.per_share / price - 1 if price else None}
            except ValueError as e:
                res["unavailable_reason"] = str(e)
        out[s] = res
    weighted = None
    probs = {s: scenarios[s].get("probability") for s in SCENARIOS}
    reason = None
    if all(out[s]["per_share"] is not None for s in SCENARIOS) and all(v is not None for v in probs.values()):
        total = sum(probs.values())  # type: ignore[arg-type]
        if total > 0:
            weighted = sum(out[s]["per_share"] * probs[s] for s in SCENARIOS) / total  # type: ignore[operator]
        else:
            reason = "概率之和为 0"
    else:
        reason = "有情景无法计算"
    dist: dict[str, Any] = {"unavailable_reason": "缺 " + "、".join(missing_base) if missing_base else None}
    torn: list[dict[str, Any]] = []
    if not missing_base:
        mc = dcf_config().get("monte_carlo") or {}
        dist = simulate(scenarios, revenue0=revenue0, net_debt=net_debt, shares=shares, price=price,  # type: ignore[arg-type]
                        n=int(mc.get("samples", 10000)), seed=int(mc.get("seed", 20261215)), years=years,
                        high_growth_years=hg)
        torn = tornado(scenarios, revenue0=revenue0, net_debt=net_debt, shares=shares,  # type: ignore[arg-type]
                       years=years, high_growth_years=hg, terminal_shift=float(mc.get("tornado_terminal_shift", 0.005)))
    return {"scenarios": out, "distribution": dist, "tornado": torn, "weighted": weighted, "weighted_upside": weighted / price - 1 if weighted and price else None,
            "weighted_unavailable_reason": None if weighted is not None else reason,
            "probability_sum": sum(v for v in probs.values() if v is not None)}


# ---------------------------------------------------------------- 分布与敏感性（2026-12-15）

DIST_PARAMS = ("growth", "fcf_margin", "wacc", "terminal_growth")
PARAM_NAMES = {"growth": "营收增速", "fcf_margin": "FCF Margin", "wacc": "WACC", "terminal_growth": "永续增长率"}


def triangle_bounds(scenarios: dict[str, dict[str, float | None]], k: str) -> tuple[float, float, float] | None:
    """三个情景的参数 → 三角分布（最小，最可能 = Base，最大）。"""
    vals = [scenarios[s].get(k) for s in SCENARIOS]
    if any(v is None for v in vals):
        return None
    base = scenarios["base"][k]
    return min(vals), base, max(vals)  # type: ignore[return-value, type-var]


def dcf_vector(revenue0: float, g: np.ndarray, m: np.ndarray, w: np.ndarray, tg: np.ndarray, *, net_debt: float,
               shares: float, years: int, high_growth_years: int) -> np.ndarray:
    """run_dcf 的向量版（同一公式，测试里逐个核对）。"""
    fade = years - high_growth_years
    rev = np.full_like(g, revenue0, dtype=float)
    pv = np.zeros_like(g, dtype=float)
    fcf = np.zeros_like(g, dtype=float)
    df = np.ones_like(g, dtype=float)
    for t in range(1, years + 1):
        gt = g if t <= high_growth_years else g + (tg - g) * (t - high_growth_years) / fade
        rev = rev * (1 + gt)
        fcf = rev * m
        df = (1 + w) ** t
        pv = pv + fcf / df
    tv = fcf * (1 + tg) / (w - tg)
    return (pv + tv / df - net_debt) / shares


def simulate(scenarios: dict[str, dict[str, float | None]], *, revenue0: float, net_debt: float, shares: float,
             price: float | None, n: int, seed: int, years: int, high_growth_years: int, bins: int = 40
             ) -> dict[str, Any]:
    """蒙特卡洛：各参数独立按三角分布抽样，固定种子（同样输入永远同样结果）。"""
    rng = np.random.default_rng(seed)
    draws: dict[str, np.ndarray] = {}
    for k in DIST_PARAMS:
        b = triangle_bounds(scenarios, k)
        if b is None:
            return {"unavailable_reason": f"缺 {PARAM_NAMES[k]}"}
        lo, mode, hi = b
        draws[k] = np.full(n, mode) if hi - lo < 1e-12 else rng.triangular(lo, mode, hi, n)
    ok = draws["wacc"] - draws["terminal_growth"] > 1e-4
    vals = dcf_vector(revenue0, draws["growth"][ok], draws["fcf_margin"][ok], draws["wacc"][ok],
                      draws["terminal_growth"][ok], net_debt=net_debt, shares=shares, years=years,
                      high_growth_years=high_growth_years)
    if vals.size < n * 0.5:
        return {"unavailable_reason": "超过一半的抽样 WACC ≤ 永续增长率，无法计算"}
    pct = {f"p{q}": float(np.percentile(vals, q)) for q in (5, 10, 25, 50, 75, 90, 95)}
    lo_h, hi_h = float(np.percentile(vals, 1)), float(np.percentile(vals, 99))
    counts, edges = np.histogram(np.clip(vals, lo_h, hi_h), bins=bins, range=(lo_h, hi_h))
    out: dict[str, Any] = {
        "n": n, "n_valid": int(vals.size), "seed": seed, **pct, "mean": float(vals.mean()),
        "histogram": {"edges": [float(e) for e in edges], "counts": [int(c) for c in counts]},
        "bounds": {k: dict(zip(("low", "mode", "high"), triangle_bounds(scenarios, k) or (), strict=False))
                   for k in DIST_PARAMS},
        "price_share_above": None, "price_percentile": None, "unavailable_reason": None,
    }
    if price:
        below = float((vals < price).mean())
        out["price_percentile"] = below            # 现价高于多少比例的模拟结果
        out["price_share_above"] = 1 - below       # 多少比例的模拟价值高于现价
        out["p50_upside"] = pct["p50"] / price - 1
    return out


def tornado(scenarios: dict[str, dict[str, float | None]], *, revenue0: float, net_debt: float, shares: float,
            years: int, high_growth_years: int, terminal_shift: float) -> list[dict[str, Any]]:
    """一次只把一个参数从悲观值换到乐观值（其余 Base），看每股价值变多少；按影响从大到小。
    永续增长三个情景相同时按 ± terminal_shift 做敏感性（模拟里仍固定）。"""
    base = scenarios["base"]
    if any(base.get(k) is None for k in DIST_PARAMS):
        return []

    def val(over: dict[str, float]) -> float | None:
        p = {k: base[k] for k in DIST_PARAMS} | over
        try:
            return run_dcf(revenue0, p["growth"], p["fcf_margin"], p["wacc"], p["terminal_growth"],  # type: ignore[arg-type]
                           net_debt=net_debt, shares=shares, years=years, high_growth_years=high_growth_years).per_share
        except ValueError:
            return None

    rows = []
    for k in DIST_PARAMS:
        b = triangle_bounds(scenarios, k)
        if b is None:
            continue
        lo, mode, hi = b
        note = None
        if hi - lo < 1e-12:
            if k != "terminal_growth":
                continue
            lo, hi = mode - terminal_shift, mode + terminal_shift
            note = f"三个情景相同，按 ±{terminal_shift * 100:g}pp 做敏感性；模拟中固定"
        v_lo, v_hi = val({k: lo}), val({k: hi})
        if v_lo is None or v_hi is None:
            continue
        rows.append({"param": k, "low_input": lo, "high_input": hi, "value_at_low": v_lo, "value_at_high": v_hi,
                     "spread": abs(v_hi - v_lo), "note": note})
    rows.sort(key=lambda r: -r["spread"])
    return rows
