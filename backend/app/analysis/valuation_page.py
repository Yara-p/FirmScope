"""公司页“估值&投资”tab 的数据组装（SPEC 8.5）。全部确定性计算，不调用 LLM（AI 小结见 valuation_ai.py）。

1 估值指标（自身 5 年 / 3 年区间 + Damodaran 行业值）· 2 策略 · 3 DCF Scenario Analysis · 4 估值区间 ·
5 反推隐含增长 · 6 总结（投资逻辑板块已按用户要求从页面去掉）。每个板块带 ⓘ 说明（用了什么数据、怎么用、得到什么、怎么看）。
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis import dcf, strategies, theses, valuation_ai
from app.analysis.benchmarks import (
    SOURCE_LABELS,
    IndustryContext,
    assess,
    benchmark_refs,
    company_value,
    context_for_company,
    thresholds_for,
)
from app.analysis.industry import unsupported_reason
from app.analysis.metrics import load_metric_defs
from app.analysis import valuation as valuation_mod
from app.analysis.valuation import compute_valuation, valuation_value
from app.analysis.valuation_history import (
    HISTORY_MULTIPLES,
    multiples_history,
    percentile_rank,
    week52,
    window_stats,
)
from app.data_sources.alphavantage import MonthlySeries
from app.data_sources.base import DataUnavailable
from app.models import Company, DcfScenario

# 估值指标分组（界面按组展示）；trend 组是价格趋势，不是估值倍数
METRIC_GROUPS = [
    {"key": "earnings", "title": "盈利倍数", "metrics": ["pe", "peg", "earnings_yield"]},
    {"key": "ev", "title": "企业价值倍数", "metrics": ["ev_sales", "ev_ebitda", "ev_ebit"]},
    {"key": "cash", "title": "现金流与资产", "metrics": ["fcf_yield", "p_fcf", "ps", "pb"]},
    {"key": "return", "title": "股东回报", "metrics": ["dividend_yield", "shareholder_yield"]},
    {"key": "trend", "title": "价格趋势", "metrics": ["momentum_12_1", "price_vs_sma10", "drawdown_52w"]},
]
TAB_METRICS = [m for g in METRIC_GROUPS if g["key"] != "trend" for m in g["metrics"]]
TREND_METRICS = next(g["metrics"] for g in METRIC_GROUPS if g["key"] == "trend")
# 越低越便宜（倍数）还是越高越便宜（收益率）
CHEAP_WHEN = {m: "low" for m in TAB_METRICS} | {"earnings_yield": "high", "fcf_yield": "high",
                                                 "dividend_yield": "high", "shareholder_yield": "high"}
# 总结里和行业比较的指标（PEG 的行业值用预期增速，口径不同，不比）
SUMMARY_INDUSTRY = ["pe", "ev_sales", "ev_ebitda", "ev_ebit", "pb"]
DISCLAIMER = "不构成投资建议；估值结果只是模型输出，取决于假设。"
EXPLAIN_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "valuation_explain.yaml"


@lru_cache
def load_explain() -> dict[str, dict[str, str]]:
    return yaml.safe_load(EXPLAIN_PATH.read_text(encoding="utf-8"))


def _metric_meta(mid: str) -> dict[str, Any]:
    d = load_metric_defs()[mid]
    return {"metric_id": mid, "name_en": d["name_en"], "unit": d["unit"], "formula": d["formula"],
            "note": d.get("note"), "share_basis": d.get("share_basis"), "explain": load_explain().get(mid),
            "cheap_when": CHEAP_WHEN.get(mid)}


def _res(value: float | None, label: str, inputs: dict[str, Any], reason: str | None, period_end: str | None
         ) -> dict[str, Any]:
    return {"value": value, "label": label, "inputs": inputs, "unavailable_reason": None if value is not None else reason,
            "period_type": "PRICE", "period_end": period_end}


def _pct(x: float, digits: int = 0) -> str:
    return f"{x * 100:.{digits}f}%"


def _fmt(v: float | None, unit: str) -> str:
    if v is None:
        return "—"
    if unit == "ratio":
        return f"{v * 100:.1f}%"
    if unit == "x":
        return f"{v:.1f}x"
    return f"{v:,.2f}"


def _usd(v: float | None) -> str:
    return "—" if v is None else f"${v:,.2f}"


# ---------------------------------------------------------------- 1 估值指标


def extra_metrics(session: Session, company: Company, val: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """EV/Sales、FCF Yield、PEG、Shareholder Yield、P/B、P/FCF、EV/EBIT、Earnings Yield（与 compute_valuation 同口径）。"""
    out: dict[str, dict[str, Any]] = {}
    ids = ("ev_sales", "fcf_yield", "peg", "shareholder_yield", "pb", "p_fcf", "ev_ebit", "earnings_yield")
    mcap_m = val["metrics"].get("market_cap") or {}
    mcap = mcap_m.get("value")
    day = mcap_m.get("period_end")
    if mcap is None:
        reason = mcap_m.get("unavailable_reason") or val.get("unavailable_reason") or "缺 Market Cap"
        return {m: _res(None, "", {}, reason, None) for m in ids}
    base_in = {"price": val["price"], "shares_outstanding": val["shares"], "market_cap": mcap}

    rev, nd, fcf, oi, eq = (company_value(session, company, m)
                            for m in ("revenue", "net_debt", "free_cash_flow", "operating_income", "equity"))
    ev = mcap + nd["value"] if nd else None
    if rev is None or nd is None:
        out["ev_sales"] = _res(None, "", base_in, "缺 Revenue 或 Net Debt", day)
    elif rev["value"] <= 0:
        out["ev_sales"] = _res(None, "", base_in, "Revenue ≤ 0", day)
    else:
        out["ev_sales"] = _res(ev / rev["value"], f"股价 {day} · {rev['label']}",  # type: ignore[operator]
                               {**base_in, "net_debt": nd, "enterprise_value": ev, "revenue": rev}, None, day)
    out["fcf_yield"] = (_res(fcf["value"] / mcap, f"股价 {day} · {fcf['label']}", {**base_in, "free_cash_flow": fcf},
                             None, day) if fcf else _res(None, "", base_in, "缺 Free Cash Flow", day))
    if fcf is None:
        out["p_fcf"] = _res(None, "", base_in, "缺 Free Cash Flow", day)
    elif fcf["value"] <= 0:
        out["p_fcf"] = _res(None, "", base_in, "Free Cash Flow ≤ 0", day)
    else:
        out["p_fcf"] = _res(mcap / fcf["value"], f"股价 {day} · {fcf['label']}", {**base_in, "free_cash_flow": fcf},
                            None, day)
    if eq is None:
        out["pb"] = _res(None, "", base_in, "缺 Shareholders' Equity", day)
    elif eq["value"] <= 0:
        out["pb"] = _res(None, "", base_in, "Shareholders' Equity ≤ 0", day)
    else:
        out["pb"] = _res(mcap / eq["value"], f"股价 {day} · {eq['label']}", {**base_in, "equity": eq}, None, day)
    if oi is None or nd is None:
        r = "缺 Operating Income 或 Net Debt"
        out["ev_ebit"] = _res(None, "", base_in, r, day)
        out["earnings_yield"] = _res(None, "", base_in, r, day)
    else:
        inp = {**base_in, "net_debt": nd, "enterprise_value": ev, "operating_income": oi}
        lab = f"股价 {day} · {oi['label']}"
        out["ev_ebit"] = (_res(ev / oi["value"], lab, inp, None, day) if oi["value"] > 0  # type: ignore[operator]
                          else _res(None, "", inp, "Operating Income ≤ 0", day))
        out["earnings_yield"] = (_res(oi["value"] / ev, lab, inp, None, day) if ev and ev > 0
                                 else _res(None, "", inp, "Enterprise Value ≤ 0", day))

    pe = val["metrics"].get("pe") or {}
    g = company_value(session, company, "eps_cagr_3y")
    if pe.get("value") is None:
        out["peg"] = _res(None, "", base_in, pe.get("unavailable_reason") or "缺 P/E", day)
    elif g is None:
        out["peg"] = _res(None, "", base_in, "缺 Diluted EPS 3Y CAGR", day)
    elif g["value"] <= 0:
        out["peg"] = _res(None, "", base_in, "Diluted EPS 3Y CAGR ≤ 0，PEG 无意义", day)
    else:
        out["peg"] = _res(pe["value"] / (g["value"] * 100), f"P/E {pe['label']} · EPS CAGR {g['label']}",
                          {"pe": pe["value"], "eps_cagr_3y": g}, None, day)

    div, rep = company_value(session, company, "dividends_paid"), company_value(session, company, "share_repurchases")
    if div is None and rep is None:
        out["shareholder_yield"] = _res(None, "", base_in, "未披露 Dividends Paid 和 Share Repurchases", day)
    else:
        total = (div["value"] if div else 0.0) + (rep["value"] if rep else 0.0)
        label = " · ".join(dict.fromkeys(x["label"] for x in (div, rep) if x))
        out["shareholder_yield"] = _res(total / mcap, f"股价 {day} · {label}",
                                        {**base_in, "dividends_paid": div, "share_repurchases": rep}, None, day)
    return out


def trend_metrics(series: MonthlySeries | None, w52: dict[str, Any] | None, price: float | None,
                  reason: str | None, cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """12-1 个月动量、相对 10 个月均线、距 52 周高点（月度复权收盘价）。"""
    if series is None:
        return {m: _res(None, "", {}, reason or "缺月度股价", None) for m in TREND_METRICS}
    bars = series.bars
    day = bars[-1].day.isoformat()
    n, skip, sma = int(cfg["momentum_months"]), int(cfg["momentum_skip"]), int(cfg["sma_months"])
    out: dict[str, dict[str, Any]] = {}
    if len(bars) > n and bars[-1 - n].adjusted_close > 0:
        a, b = bars[-1 - n], bars[-1 - skip]
        out["momentum_12_1"] = _res(b.adjusted_close / a.adjusted_close - 1,
                                    f"复权收盘价 {a.day.isoformat()} → {b.day.isoformat()}",
                                    {"from": a.day.isoformat(), "to": b.day.isoformat()}, None, day)
    else:
        out["momentum_12_1"] = _res(None, "", {}, f"月度数据少于 {n + 1} 个月", day)
    if len(bars) >= sma:
        avg = sum(x.adjusted_close for x in bars[-sma:]) / sma
        out["price_vs_sma10"] = _res(bars[-1].adjusted_close / avg - 1,
                                     f"{bars[-sma].day.isoformat()} – {day} 的 {sma} 个月均线",
                                     {"sma": avg, "months": sma}, None, day)
    else:
        out["price_vs_sma10"] = _res(None, "", {}, f"月度数据少于 {sma} 个月", day)
    if w52 and price:
        out["drawdown_52w"] = _res(1 - price / w52["high"], f"{w52['from']} – {w52['to']} 月度最高价",
                                   {"high_52w": w52["high"], "low_52w": w52["low"]}, None, day)
    else:
        out["drawdown_52w"] = _res(None, "", {}, "缺月度最高 / 最低价", day)
    return out


def _industry_ref(ctx: IndustryContext, mid: str) -> dict[str, Any] | None:
    refs = {r["source"]: r for r in benchmark_refs(ctx, mid) if r.get("value") is not None}
    for s in thresholds_for(ctx.damodaran)["industry_compare"]["priority"]:
        if s in refs:
            r = refs[s]
            return {"value": r["value"], "source": s, "source_label": SOURCE_LABELS[s], "industry": r["industry"],
                    "label": r.get("label"), "note": r.get("note")}
    return None


def _hist_signal(mid: str, pct: float | None, months: int | None) -> dict[str, Any] | None:
    """自身历史分位 → 便宜 / 合理 / 偏贵（倍数：分位低 = 便宜；收益率：分位高 = 便宜）。"""
    if pct is None:
        return None
    cheap_score = 1 - pct if CHEAP_WHEN[mid] == "low" else pct
    sig = "cheap" if cheap_score >= 0.7 else "expensive" if cheap_score <= 0.3 else "fair"
    # 标签只描述数值本身在历史中的位置（用户 2026-12-06：不用“低估值 / 高估值”），含义写在 ⓘ 里
    return {"signal": sig, "text": f"P{round(pct * 100)} · {_position(pct)}"}


def _position(p: float) -> str:
    return ("接近最低" if p <= 0.1 else "偏低" if p <= 0.3 else "中间" if p < 0.7 else "偏高" if p < 0.9 else "接近最高")


# 没有历史区间的指标，用经验区间判断高 / 低（low_below, high_above）
NO_HIST_BANDS = {"peg": (1.0, 2.0), "dividend_yield": (0.01, 0.03), "shareholder_yield": (0.01, 0.03)}


def _reading(m: dict[str, Any], win: str | None, rf: float | None) -> dict[str, str] | None:
    """ⓘ 里的“现在”和“意味着”：当前值处在什么位置 → 套用 high / low 的含义 + 和行业、国债的比较。"""
    v = m["current"].get("value")
    ex = m.get("explain") or {}
    if v is None or not ex:
        return None
    unit, mid = m["unit"], m["metric_id"]
    now = [f"当前 {_fmt(v, unit)}"]
    implies: list[str] = []
    level: str | None = None          # "high" / "low" / None（正常）
    w = ((m.get("history") or {}).get("windows") or {}).get(win or "") if win else None
    if w and w.get("percentile") is not None and w.get("stats"):
        pctl, st = w["percentile"], w["stats"]
        yrs = round(st["months"] / 12)
        pos = {"接近最低": f"接近过去 {yrs} 年最低", "偏低": f"低于过去 {yrs} 年大部分时候",
               "中间": f"在过去 {yrs} 年的中间水平", "偏高": f"高于过去 {yrs} 年大部分时候",
               "接近最高": f"接近过去 {yrs} 年最高"}[_position(pctl)]
        now.append(f"{pos}（第 {round(pctl * 100)} 百分位，{yrs} 年中位数 {_fmt(st['median'], unit)}）")
        level = "low" if pctl <= 0.3 else "high" if pctl >= 0.7 else None
        if level is None:
            implies.append("和自身过去相比处在正常范围。")
    elif m["group"] == "trend":
        if mid == "drawdown_52w":
            level = "high" if v >= 0.2 else "low" if v <= 0.05 else None
            if level is None:
                implies.append("离高点有一段距离，但不算大幅下跌。")
        else:
            level = "high" if v >= 0 else "low"
    elif mid in NO_HIST_BANDS:
        lo, hi = NO_HIST_BANDS[mid]
        level = "low" if v < lo else "high" if v > hi else None
        if level is None:
            implies.append(f"在常见范围内（约 {_fmt(lo, unit)}–{_fmt(hi, unit)}）。")
    if level:
        if w and w.get("percentile") is not None:
            tag = "比自身过去高 → " if level == "high" else "比自身过去低 → "
        elif mid in ("momentum_12_1", "price_vs_sma10"):
            tag = "为正 → " if level == "high" else "为负 → "
        else:
            tag = "偏高 → " if level == "high" else "偏低 → "
        implies.insert(0, tag + ex[level])
    sig, ref = m.get("industry_signal"), m.get("industry")
    if sig and ref:
        now.append(f"行业平均 {_fmt(ref['value'], unit)}")
        yield_like = CHEAP_WHEN.get(mid) == "high"
        if sig["signal"] == "fair":
            implies.append("和同行差不多。")
        elif yield_like:
            implies.append("回报率高于同行。" if sig["diff"] > 0 else "回报率低于同行。")
        else:
            implies.append(f"和同行比价格低 {_pct(-sig['diff'])}，同样买 $1 的利润、营收或资产花的钱更少。" if sig["diff"] < 0
                           else f"和同行比价格高 {_pct(sig['diff'])}，市场给了溢价。")
    if mid in ("fcf_yield", "earnings_yield") and rf is not None:
        gap = v - rf
        now.append(f"10Y 国债 {_fmt(rf, 'ratio')}")
        implies.append(f"比无风险的国债高 {gap * 100:.1f} 个百分点，承担股票风险有一定补偿。" if gap > 0.02 else
                       f"只比国债高 {gap * 100:.1f} 个百分点，承担股票风险的补偿很少。" if gap >= 0 else
                       f"比国债低 {-gap * 100:.1f} 个百分点：现在的回报不如无风险资产，买入要靠未来增长弥补。")
    return {"now": "，".join(now) + "。", "implies": "".join(implies)}


def add_readings(metrics: list[dict[str, Any]], rf: float | None) -> None:
    for m in metrics:
        if m.get("history"):
            m["reading"] = {k: _reading(m, k, rf) for k in ("5y", "3y")}
        else:
            r = _reading(m, None, rf)
            m["reading"] = {"5y": r, "3y": r}


def _ind_signal(mid: str, unit: str, value: float | None, ref: dict[str, Any] | None, cfg: dict[str, Any]
                ) -> dict[str, Any] | None:
    if value is None or ref is None:
        return None
    if unit == "ratio":
        diff, kind, within = value - ref["value"], "pp", abs(value - ref["value"]) <= float(cfg["ratio_band"])
        amount = f"{abs(diff) * 100:.1f} 个百分点"
    else:
        if ref["value"] <= 0:
            return None
        diff, kind = value / ref["value"] - 1, "pct"
        within = abs(diff) <= float(cfg["relative_band"])
        amount = _pct(abs(diff))
    cheaper = diff < 0 if CHEAP_WHEN[mid] == "low" else diff > 0
    sig = "fair" if within else "cheap" if cheaper else "expensive"
    if within:
        text = f"与行业相当（差 {amount}）"
    elif kind == "pct":
        text = f"较行业{'折价' if diff < 0 else '溢价'} {amount}"
    else:   # 收益率类：收益率高 = 估值折价
        text = f"{'高' if diff > 0 else '低'}于行业 {amount}（估值{'折价' if cheaper else '溢价'}）"
    return {"signal": sig, "diff": diff, "kind": kind, "text": text}


def build_metrics(session: Session, company: Company, ctx: IndustryContext, all_vals: dict[str, Any],
                  hist: dict[str, Any] | None, rcfg: dict[str, Any]) -> list[dict[str, Any]]:
    ic = thresholds_for(ctx.damodaran)["industry_compare"]
    band = tuple(rcfg["history_band"])
    out = []
    for g in METRIC_GROUPS:
        for mid in g["metrics"]:
            meta = _metric_meta(mid)
            v = all_vals.get(mid) or _res(None, "", {}, "未计算", None)
            h = None
            if hist and mid in HISTORY_MULTIPLES:
                hm = hist["metrics"][mid]
                pts = hm["points"]
                vals = [p["value"] for p in pts]
                s3, r3 = window_stats(pts, int(rcfg["history_short_months"]), int(rcfg["history_short_min_months"]),
                                      band)  # type: ignore[arg-type]
                windows = {}
                for key, st, reason in (("5y", hm["stats"], hm["unavailable_reason"]), ("3y", s3, r3)):
                    wvals = vals[-st["months"]:] if st else []
                    pct = percentile_rank(wvals, v["value"]) if st and v.get("value") is not None else None
                    windows[key] = {"stats": st, "percentile": pct, "unavailable_reason": reason,
                                    "signal": _hist_signal(mid, pct, st["months"] if st else None)}
                h = {"stats": hm["stats"], "points": pts, "unavailable_reason": hm["unavailable_reason"],
                     "percentile": windows["5y"]["percentile"], "windows": windows}
            ref = _industry_ref(ctx, mid) if g["key"] != "trend" else None
            bench = assess(session, company, ctx, mid, cv=valuation_value(v)) if g["key"] != "trend" else None
            out.append({**meta, "group": g["key"], "current": v, "history": h, "benchmark": bench, "industry": ref,
                        # PEG：Damodaran 行业 PEG 用预期增速，口径不同，不给便宜 / 贵判断（行业值仍在 ⓘ 里）
                        "industry_signal": _ind_signal(mid, meta["unit"], v.get("value"), ref, ic)
                        if g["key"] != "trend" and mid != "peg" else None})
    return out


# ---------------------------------------------------------------- DCF 参数（默认 + 用户覆盖）


def load_overrides(session: Session, company: Company) -> dict[str, dict[str, Any]]:
    return {r.scenario: dict(r.params) for r in session.scalars(
        select(DcfScenario).where(DcfScenario.company_id == company.id))}


def save_overrides(session: Session, company: Company, scenarios: dict[str, dict[str, Any]],
                   deduct_sbc: bool | None) -> None:
    rows = {r.scenario: r for r in session.scalars(select(DcfScenario).where(DcfScenario.company_id == company.id))}
    for s, params in scenarios.items():
        if s not in dcf.SCENARIOS:
            raise ValueError(f"未知情景 {s}")
        clean = {}
        for k, v in params.items():
            if k not in dcf.PARAMS:
                raise ValueError(f"未知参数 {k}")
            if v is not None and not (isinstance(v, (int, float)) and math.isfinite(v)):
                raise ValueError(f"{k} 必须是数字")
            if v is not None:
                clean[k] = float(v)
        if s in rows:
            rows[s].params = clean
        else:
            session.add(DcfScenario(company_id=company.id, scenario=s, params=clean))
    if deduct_sbc is not None:
        if "settings" in rows:
            rows["settings"].params = {"deduct_sbc": deduct_sbc}
        else:
            session.add(DcfScenario(company_id=company.id, scenario="settings", params={"deduct_sbc": deduct_sbc}))
    session.commit()


def reset_overrides(session: Session, company: Company) -> None:
    for r in session.scalars(select(DcfScenario).where(DcfScenario.company_id == company.id)):
        session.delete(r)
    session.commit()


SCENARIO_TEXT = {
    "bear": {
        "choice": {"growth": "分析师最低估计 + 历史 / 行业中较低的一个", "fcf_margin": "最近 5 个财年第 25 百分位",
                   "wacc": "基准 +1 个百分点"},
        "premise": "增长放缓、利润率偏低、市场要求更高回报（利率上升或风险加大）。"
                   "也是模拟里每个假设的最差取值（三项同时出现的可能很小）。",
    },
    "base": {
        "choice": {"growth": "分析师一致预期 + 历史 / 行业平均", "fcf_margin": "最近 5 个财年中位数",
                   "wacc": "CAPM 计算值"},
        "premise": "前两年按分析师一致预期，之后向历史和行业水平靠拢，利润率保持常态，融资环境不变。",
    },
    "bull": {
        "choice": {"growth": "分析师最高估计 + 历史 / 行业中较高的一个", "fcf_margin": "最近 5 个财年第 75 百分位",
                   "wacc": "基准 −1 个百分点"},
        "premise": "保持较高增长、利润率偏高、利率下降或风险溢价收窄。"
                   "也是模拟里每个假设的最好取值（三项同时出现的可能很小）。",
    },
}


def _scenario_explain(s: str, p: dict[str, Any], overridden: list[str], deduct: bool,
                      clamp: tuple[float, float] | None = None) -> dict[str, Any]:
    t = SCENARIO_TEXT[s]
    names = {"growth": "第 1–5 年营收增速", "fcf_margin": "FCF Margin" + "（扣 SBC）" * deduct, "wacc": "WACC"}
    lines = []
    for k, n in names.items():
        how = "手动修改" if k in overridden else t["choice"][k]
        g = p.get("growth")
        if k == "growth" and clamp and k not in overridden and g is not None and (
                math.isclose(g, clamp[1]) or math.isclose(g, clamp[0])):
            how += f"（超出 {_pct(clamp[0])} 到 {_pct(clamp[1])} 的范围，已截断）"
        lines.append(f"{n} {_fmt(p.get(k), 'ratio')}：{how}")
    lines.append(f"永续增长 {_fmt(p.get('terminal_growth'), 'ratio')}：第 6–10 年线性降到这个值" +
                 ("（手动修改）" if "terminal_growth" in overridden else ""))
    return {"assumptions": lines, "premise": t["premise"]}


def build_dcf(session: Session, company: Company, ctx: IndustryContext, val: dict[str, Any]) -> dict[str, Any]:
    cfg = dcf.dcf_config()["dcf"]
    ov = load_overrides(session, company)
    deduct = bool(ov.get("settings", {}).get("deduct_sbc", cfg["deduct_sbc"]))
    mcap = (val["metrics"].get("market_cap") or {}).get("value")
    defaults = dcf.default_assumptions(session, company, ctx, market_cap=mcap, deduct_sbc=deduct)
    params: dict[str, dict[str, Any]] = {}
    overridden: dict[str, list[str]] = {}
    for s in dcf.SCENARIOS:
        p = dict(defaults["scenarios"][s])
        o = ov.get(s, {})
        for k, v in o.items():
            if k in p:
                p[k] = v
        params[s] = p
        overridden[s] = sorted(o)
    rev = company_value(session, company, "revenue")
    nd = company_value(session, company, "net_debt")
    shares = (val.get("shares") or {}).get("value")
    price = (val.get("price") or {}).get("close")
    res = dcf.evaluate(params, revenue0=rev["value"] if rev else None, net_debt=nd["value"] if nd else None,
                       shares=shares, price=price)
    for s in dcf.SCENARIOS:
        gsrc = defaults["sources"]["growth"]
        res["scenarios"][s]["explain"] = _scenario_explain(
            s, params[s], overridden[s], deduct, tuple(gsrc["clamp"]) if gsrc.get("clamped") else None)

    # 反推隐含增长：其他参数取基准情景
    b = params["base"]
    implied: dict[str, Any] = {"value": None, "unavailable_reason": None}
    lo, hi = cfg["reverse_search"]
    if None in (rev, nd, shares, price) or any(b.get(k) is None for k in ("fcf_margin", "wacc", "terminal_growth")):
        implied["unavailable_reason"] = res["scenarios"]["base"]["unavailable_reason"] or "缺股价或基准参数"
    elif b["wacc"] <= b["terminal_growth"]:
        implied["unavailable_reason"] = "WACC 必须高于永续增长率"
    else:
        g = dcf.solve_growth(price, rev["value"], b["fcf_margin"], b["wacc"], b["terminal_growth"],  # type: ignore[index]
                             net_debt=nd["value"], shares=shares, lo=lo, hi=hi,  # type: ignore[index, arg-type]
                             years=int(cfg["years"]), high_growth_years=int(cfg["high_growth_years"]))
        if g is None:
            implied["unavailable_reason"] = (f"在 {lo * 100:g}% 到 {hi * 100:g}% 的增速范围内解不出（或 FCF Margin ≤ 0）")
        implied["value"] = g
    compare = []
    for mid in ("revenue_cagr_3y", "revenue_cagr_5y", "revenue_yoy"):
        cv = company_value(session, company, mid)
        compare.append({"key": mid, "name_en": load_metric_defs()[mid]["name_en"],
                        "value": cv["value"] if cv else None, "label": cv["label"] if cv else None})
    for key, name in (("expected_revenue_growth_2y", "行业 Expected Revenue Growth（未来 2 年）"),
                      ("revenue_cagr_5y", "行业 Revenue 5Y CAGR")):
        st = ctx.stats["damodaran"].get(key)
        compare.append({"key": f"industry_{key}", "name_en": name, "value": st.value if st else None,
                        "label": f"Damodaran {ctx.damodaran}：{st.label}" if st else None})
    cons = (defaults["sources"]["growth"] or {}).get("consensus") or {}
    cg = (cons.get("growth") or {}).get("base")
    compare.append({"key": "consensus_revenue_growth", "name_en": f"分析师一致预期 Revenue 增速（未来 {cons.get('years') or 2} 年）",
                    "value": cg, "label": (f"Alpha Vantage，{(cons.get('used') or {}).get('analysts') or '—'} 位分析师"
                                           if cg is not None else cons.get("unavailable_reason"))})
    hist3 = compare[0]["value"]
    implied["price_at_hist_growth"] = None
    implied["hist_growth_used"] = None
    if hist3 is not None and implied.get("value") is not None:
        used = min(max(hist3, float(cfg["growth_floor"])), float(cfg["growth_cap"]))
        implied["hist_growth_used"] = used
        try:
            implied["price_at_hist_growth"] = dcf.run_dcf(
                rev["value"], used,  # type: ignore[index]
                b["fcf_margin"], b["wacc"], b["terminal_growth"], net_debt=nd["value"], shares=shares,  # type: ignore[index, arg-type]
                years=int(cfg["years"]), high_growth_years=int(cfg["high_growth_years"])).per_share
        except ValueError:
            pass
    implied |= {"basis": {"fcf_margin": b["fcf_margin"], "wacc": b["wacc"], "terminal_growth": b["terminal_growth"]},
                "compare": compare,
                "method": f"二分法求第 1–{cfg['high_growth_years']} 年营收增速，使 DCF 每股价值 = 当前股价；"
                          "其他参数取 Base 情景"}
    implied["explain"] = _implied_explain(implied, price, int(cfg["high_growth_years"]))
    guide = _dcf_guide(res, params, defaults["sources"], price, cfg)
    return {
        "guide": guide,
        **res, "defaults": defaults["scenarios"], "sources": defaults["sources"], "overridden": overridden,
        "deduct_sbc": deduct, "price": price,
        "base_inputs": {"revenue": rev, "net_debt": nd, "shares_outstanding": val.get("shares")},
        "model": {"years": cfg["years"], "high_growth_years": cfg["high_growth_years"],
                  "discounting": "年末折现",
                  "formula": "FCF = Revenue × FCF Margin；终值 = FCF₁₀ × (1 + gT) / (WACC − gT)；"
                             "每股价值 = (EV − Net Debt) / Shares Outstanding",
                  "note": "FCF = Operating Cash Flow − Capex（已扣利息，不是严格的 FCFF），按 WACC 折现是常见简化"},
        "implied_growth": implied,
    }


PARAM_LABEL = {"growth": "营收增速", "fcf_margin": "FCF Margin", "wacc": "WACC", "terminal_growth": "永续增长率"}

SCENARIO_MEANING = {
    "bear": "每个假设都取范围里最差的一端：增长按分析师最低估计、利润率偏低、市场要求更高的回报。",
    "base": "每个假设都取最可能的值：前两年按分析师一致预期，利润率保持常态。",
    "bull": "每个假设都取范围里最好的一端：增长按分析师最高估计、利润率偏高、市场要求的回报更低。",
}


def _dcf_guide(res: dict[str, Any], params: dict[str, dict[str, Any]], src: dict[str, Any], price: float | None,
               cfg: dict[str, Any]) -> dict[str, Any]:
    """DCF 板块的详细说明（用户 2026-12-06）：DCF 是什么、三个情景什么意思怎么来的、概率加权是什么怎么算怎么看。"""
    sc = res["scenarios"]
    hg, years = int(cfg["high_growth_years"]), int(cfg["years"])
    # 共同的数据来源
    sources: list[str] = []
    g = src.get("growth") or {}
    cons = g.get("consensus") or {}
    if g.get("candidates") or cons.get("growth"):
        lo, hi = g.get("clamp") or (None, None)
        parts = []
        if cons.get("growth"):
            cg, n = cons["growth"], cons["years"]
            parts.append(f"分析师一致预期：未来 {n} 年营收年化 {_pct(cg['base'], 1)}（最低 {_pct(cg['bear'], 1)}、最高 "
                         f"{_pct(cg['bull'], 1)}，{(cons.get('used') or {}).get('analysts') or '—'} 位分析师，Alpha Vantage）")
        if g.get("candidates"):
            parts.append("历史 / 行业：" + "、".join(f"{c['label']} {_pct(c['value'], 1)}" for c in g["candidates"]))
        elif cons.get("growth") is None and cons.get("unavailable_reason"):
            pass
        rule = g.get("rule") or ""
        sources.append("营收增速。" + "；".join(parts) + f"。{rule}"
                       + (f"；超出 {_pct(lo)} 到 {_pct(hi)} 的部分截断（太高的增速不可能持续 5 年）" if g.get("clamped") else "")
                       + ("" if cons.get("growth") else f"（无一致预期：{cons.get('unavailable_reason') or '—'}）") + "。")
    fm = src.get("fcf_margin") or {}
    if fm.get("history"):
        hist = "、".join(f"FY{h['fiscal_year']} {_pct(h['value'], 1)}" for h in fm["history"])
        sources.append(f"FCF Margin（每 $1 营收变成多少自由现金流{'，已扣 SBC' if fm.get('deduct_sbc') else ''}）"
                       f"过去 {len(fm['history'])} 个财年：{hist}。Base 取中位数，Bear / Bull 取第 25 / 75 百分位"
                       "（10 年平均利润率的不确定性小于单年波动，所以不用最低 / 最高年份）。")
    w = src.get("wacc") or {}
    wi = w.get("inputs") or {}
    if w.get("value") is not None:
        rf, erp, beta = ((wi.get(k) or {}).get("value") for k in ("risk_free", "erp", "beta"))
        sources.append(f"折现率 WACC {_pct(w['value'], 1)}：投资者要求的年回报率。股权部分 = 10Y 国债 {_pct(rf, 2)} + 行业 Beta "
                       f"{beta:.2f} × 股票风险溢价 {_pct(erp, 2)}，再和债务成本按市值加权。Bear 加 1 个百分点（要求更高回报 → "
                       "价值更低），Bull 减 1 个百分点。" if None not in (rf, erp, beta) else f"折现率 WACC {_pct(w['value'], 1)}。")
    tg = params["base"].get("terminal_growth")
    if tg is not None:
        sources.append(f"第 {years} 年之后按每年 {_pct(tg, 1)} 永续增长（不超过 10Y 国债收益率和 2.5%，长期不可能比经济增长快），三个情景相同。")

    scen = []
    for k in ("bear", "base", "bull"):
        ex = sc[k].get("explain") or {}
        scen.append({"key": k, "label": sc[k]["label"], "per_share": sc[k]["per_share"],
                     "meaning": SCENARIO_MEANING[k],
                     "assumptions": ex.get("assumptions") or [], "premise": ex.get("premise")})

    dist = res.get("distribution") or {}
    dsec: dict[str, Any] = {
        "what": "模拟分布：未来的增速、利润率、折现率都不确定。把每个假设看成一个范围（Bear = 最低、Base = 最可能、"
                "Bull = 最高），随机组合 1 万次，每次算一个每股价值，看结果大多落在哪里。",
        "how": (f"{dist.get('n_valid', 0):,} 次有效模拟；各假设按三角分布独立抽样，固定随机种子（同样输入结果不变）。"
                "P10 = 10% 的结果低于它，P50 = 中位数，P90 = 90% 的结果低于它。") if dist.get("p50") is not None else None,
        "caveat": "百分比是“在这些假设范围内”的模型比例，不是股价涨跌的概率；假设范围本身也可能错。",
        "unavailable_reason": dist.get("unavailable_reason"),
    }
    read = []
    p10, p50, p90 = dist.get("p10"), dist.get("p50"), dist.get("p90")
    if p50 is not None:
        read.append(f"80% 的模拟结果落在 {_usd(p10)}–{_usd(p90)}，中位数 {_usd(p50)}。")
        if price:
            up = p50 / price - 1
            share = dist.get("price_share_above")
            read.append(f"现价 {_usd(price)} 高于 {_pct(dist.get('price_percentile'))} 的模拟结果，"
                        f"{_pct(share)} 的模拟价值高于现价；中位数比现价{'高' if up >= 0 else '低'} {_pct(abs(up))}。")
            mos = float(dcf.dcf_config()["summary"]["margin_of_safety"])
            read.append(f"价值投资通常要求股价比内在价值低 {_pct(mos)} 以上（安全边际，防止假设出错），"
                        f"按中位数对应股价 ≤ {_usd(p50 * (1 - mos))}。")
    b, u = sc["bear"]["per_share"], sc["bull"]["per_share"]
    if b is not None and u is not None and p10 is not None:
        read.append(f"Bear–Bull（{_usd(b)}–{_usd(u)}）是所有假设同时取最差 / 最好的极端组合，模拟里很少出现，只作边界参考。")
    torn = res.get("tornado") or []
    if torn:
        t0 = torn[0]
        read.append(f"区间主要由 {PARAM_LABEL.get(t0['param'], t0['param'])} 决定：只改它，每股价值在 "
                    f"{_usd(min(t0['value_at_low'], t0['value_at_high']))}–{_usd(max(t0['value_at_low'], t0['value_at_high']))} 之间变动。"
                    "想收窄区间，先研究这一项。")
    ts = sc["base"].get("terminal_share")
    if ts is not None and ts > 0.6:
        read.append(f"Base 情景里 {_pct(ts)} 的价值来自第 {years} 年以后（终值）：价值主要取决于长期假设，对 WACC 和永续增长率很敏感。")
    dsec["read"] = read
    return {"what": f"DCF（现金流折现）：预测公司未来 {years} 年每年能产生多少自由现金流（前 {hg} 年按设定增速，之后逐步放缓），"
                    "按投资者要求的回报率折算成今天的价值，加上第 10 年之后的价值（终值），减去净债务，再除以股数，得到每股值多少钱。",
            "sources": sources, "scenarios": scen, "distribution": dsec}


def _implied_explain(ig: dict[str, Any], price: float | None, hg: int) -> dict[str, Any] | None:
    """反推增长的文字解读：市场在假设什么、和历史 / 行业比如何、意味着什么。"""
    g = ig.get("value")
    if g is None or price is None:
        return None
    b = ig["basis"]
    meaning = (f"当前股价 {_usd(price)} 相当于市场假设：未来 {hg} 年营收每年增长 {_pct(g, 1)}，"
               f"之后 5 年逐步降到 {_pct(b['terminal_growth'], 1)}，FCF Margin 保持 {_pct(b['fcf_margin'], 1)}，"
               f"按 WACC {_pct(b['wacc'], 1)} 折现。")
    by = {c["key"]: c for c in ig["compare"]}
    hist = (by.get("revenue_cagr_3y") or {}).get("value")
    ind = (by.get("industry_expected_revenue_growth_2y") or {}).get("value")
    cons = (by.get("consensus_revenue_growth") or {}).get("value")
    refs = [(n, v) for n, v in (("过去 3 年 Revenue CAGR", hist), ("分析师一致预期", cons), ("行业未来 2 年预期", ind))
            if v is not None]
    compare = "；".join(f"{n} {_pct(v, 1)}（{'高' if g > v else '低'} {abs(g - v) * 100:.1f} 个百分点）"
                       for n, v in refs) if refs else None
    verdict = None
    if refs:
        vals = [v for _, v in refs]
        if g > max(vals) + 0.02:
            verdict = ("市场隐含增速比所有参照都高：股价已包含较乐观的增长，之后增长达不到时下跌风险大，"
                       "需要有理由相信公司会加速增长。")
            tone = "expensive"
        elif g < min(vals) - 0.02:
            verdict = "市场隐含增速比所有参照都低：如果公司能做到参照中任意一个增速，股价有上涨空间。"
            tone = "cheap"
        else:
            verdict = "市场隐含增速落在参照之间：估值基本反映了历史、分析师和行业的看法。"
            tone = "fair"
        ph = ig.get("price_at_hist_growth")
        used = ig.get("hist_growth_used")
        if ph is not None and hist is not None and used is not None:
            capped = f"（超过上限，按 {_pct(used, 1)} 计）" if abs(used - hist) > 1e-9 else ""
            verdict += f"按过去 3 年增速 {_pct(hist, 1)}{capped} 计算，DCF 每股约 {_usd(ph)}。"
    else:
        tone = None
    return {"meaning": meaning, "compare": compare, "verdict": verdict, "tone": tone}


# ---------------------------------------------------------------- 4 估值区间


def _range_verdict(price: float | None, lo: float | None, hi: float | None, point: bool, near: float
                   ) -> dict[str, Any] | None:
    if price is None or lo is None or hi is None:
        return None
    lo, hi = min(lo, hi), max(lo, hi)
    if point:
        d = price / lo - 1 if lo > 0 else None
        if d is None:
            return None
        if abs(d) <= near:
            return {"signal": "fair", "text": f"接近隐含价值（差 {_pct(abs(d))}）"}
        return ({"signal": "cheap", "text": f"股价折价 {_pct(-d)}"} if d < 0
                else {"signal": "expensive", "text": f"股价溢价 {_pct(d)}"})
    if price < lo:
        return {"signal": "cheap", "text": f"股价低于区间下沿 {_pct(1 - price / lo)}"}
    if price > hi:
        return {"signal": "expensive", "text": f"股价高于区间上沿 {_pct(price / hi - 1)}"}
    pos = (price - lo) / (hi - lo) if hi > lo else 0.5
    return {"signal": "fair", "text": f"区间内（{_pct(pos)} 位置）"}


def build_range(session: Session, company: Company, ctx: IndustryContext, val: dict[str, Any],
                hist: dict[str, Any] | None, w52: dict[str, Any] | None, dcf_out: dict[str, Any] | None,
                near: float = 0.1) -> dict[str, Any]:
    price = (val.get("price") or {}).get("close")
    shares = (val.get("shares") or {}).get("value")
    ni, rev, eb, nd = (company_value(session, company, m) for m in ("net_income", "revenue", "ebitda", "net_debt"))
    bars: list[dict[str, Any]] = []

    def per_share_equity(mult: float, base: dict[str, Any] | None, ev_based: bool) -> float | None:
        if base is None or shares is None or base["value"] <= 0:
            return None
        if ev_based:
            if nd is None:
                return None
            return (mult * base["value"] - nd["value"]) / shares
        return mult * base["value"] / shares

    if dcf_out:
        sc = dcf_out["scenarios"]
        dist = dcf_out.get("distribution") or {}
        lo, mid_, hi = dist.get("p10"), dist.get("p50"), dist.get("p90")
        b_lo, b_hi = sc["bear"]["per_share"], sc["bull"]["per_share"]
        bars.append({"key": "dcf", "label": "DCF（P10 – P90）", "low": lo, "high": hi, "mid": mid_,
                     "mid_label": "中位数 P50", "unavailable_reason": None if lo is not None and hi is not None
                     else dist.get("unavailable_reason") or sc["base"]["unavailable_reason"],
                     "note": (f"极端组合 Bear–Bull ${b_lo:.2f}–${b_hi:.2f}" if b_lo is not None and b_hi is not None else None),
                     "how": "1 万次 DCF 模拟中间 80% 的结果；竖线 = 中位数"})
    hm = (hist or {}).get("metrics", {})
    for mid, base, ev_based, label in (("pe", ni, False, "历史 P/E"), ("ev_sales", rev, True, "历史 EV/Sales")):
        st = (hm.get(mid) or {}).get("stats")
        if st is None:
            bars.append({"key": f"hist_{mid}", "label": label, "low": None, "high": None, "mid": None,
                         "unavailable_reason": (hm.get(mid) or {}).get("unavailable_reason") or "缺历史数据"})
            continue
        lo = per_share_equity(st["low"], base, ev_based)
        hi = per_share_equity(st["high"], base, ev_based)
        md = per_share_equity(st["median"], base, ev_based)
        b0, b1 = int(st["band"][0] * 100), int(st["band"][1] * 100)
        bars.append({"key": f"hist_{mid}", "label": f"{label}（5 年）",
                     "low": lo, "high": hi, "mid": md, "mid_label": "中位数",
                     "multiples": {"low": st["low"], "high": st["high"], "median": st["median"], "unit": "x"},
                     "base": base, "unavailable_reason": None if lo is not None else "基本面 ≤ 0 或缺股数",
                     "how": f"如果 {label[2:]} 回到过去 5 年常见区间（{b0}–{b1} 分位 "
                            f"{st['low']:.1f}–{st['high']:.1f}x），用当前 {base['label'] if base else ''} 换算的每股价值"})
    for mid, base, ev_based, label in (("pe", ni, False, "行业 P/E"), ("ev_sales", rev, True, "行业 EV/Sales"),
                                       ("ev_ebitda", eb, True, "行业 EV/EBITDA")):
        ref = _industry_ref(ctx, mid)
        if ref is None:
            bars.append({"key": f"ind_{mid}", "label": label, "low": None, "high": None, "mid": None,
                         "unavailable_reason": "缺行业值"})
            continue
        v = per_share_equity(ref["value"], base, ev_based)
        bars.append({"key": f"ind_{mid}", "label": label, "low": v, "high": v, "mid": v, "point": True,
                     "multiples": {"value": ref["value"], "unit": "x"}, "industry": ref, "base": base,
                     "unavailable_reason": None if v is not None else "基本面 ≤ 0 或缺股数",
                     "how": f"按 {ref['industry']} 行业 {label[2:]} {ref['value']:.1f}x 给公司定价的每股价值"})
    if w52:
        bars.append({"key": "w52", "label": "52 周区间", "low": w52["low"], "high": w52["high"], "mid": None,
                     "note": w52["method"], "unavailable_reason": None, "reference": True,
                     "how": "过去 12 个月股价的最低 – 最高（只是参照，不是估值）"})
    else:
        bars.append({"key": "w52", "label": "52 周区间", "low": None, "high": None, "mid": None, "reference": True,
                     "unavailable_reason": "缺月度最高 / 最低价"})
    for b in bars:
        v = _range_verdict(price, b["low"], b["high"], bool(b.get("point")), near)
        if v and b.get("reference"):
            lo_, hi_ = b["low"], b["high"]
            v = {"signal": "ref", "text": f"股价在 52 周区间 {_pct((price - lo_) / (hi_ - lo_))} 位置"
                 if hi_ > lo_ else "—"}
        b["verdict"] = v
    counted = [b["verdict"]["signal"] for b in bars if b.get("verdict") and not b.get("reference")]
    conclusion = None
    if counted:
        n_c, n_f, n_e = counted.count("cheap"), counted.count("fair"), counted.count("expensive")
        lean = ("多数方法指向低估" if n_c > n_f + n_e else "多数方法指向高估" if n_e > n_c + n_f
                else "多数方法指向合理估值" if n_f >= max(n_c, n_e) else "各方法结论分散")
        conclusion = {"cheap": n_c, "fair": n_f, "expensive": n_e, "total": len(counted),
                      "text": f"{len(counted)} 种方法中：{n_c} 种低估、{n_f} 种合理、{n_e} 种高估 → {lean}"}
    return {"price": price, "bars": bars, "conclusion": conclusion,
            "note": "行业值只有单个数（Damodaran 汇总值），画成点；没有行业 FCF Yield 数据"}


# ---------------------------------------------------------------- 7 总结（规则，带理由）


def _item(text: str, why: str) -> dict[str, str]:
    return {"text": text, "why": why}


def _price_signal(dcf_out: dict[str, Any] | None, price: float | None, mos: float,
                  rng: dict[str, Any] | None) -> dict[str, Any]:
    """买入 / 观望 / 卖出（用户 2026-12-06 第六轮；2026-12-15 改用模拟分位数）：纯规则的模型信号，不是个人建议。
    买入：股价 ≤ DCF 模拟中位数 P50 ×（1 − 安全边际）；卖出：股价 ≥ P90（90% 的模拟价值都低于现价）；其余观望。"""
    dist = (dcf_out or {}).get("distribution") or {}
    w, p90 = dist.get("p50"), dist.get("p90")
    if w is None or p90 is None or not price:
        return {"label": None, "unavailable_reason": "缺 DCF 模拟结果或股价，无法给出价格区间"}
    buy_below = w * (1 - mos)
    sell_above = max(p90, w)
    label = "买入" if price <= buy_below else "卖出" if price >= sell_above else "观望"
    zone = {"买入": f"股价 {_usd(price)} 低于买入线 {_usd(buy_below)}",
            "卖出": f"股价 {_usd(price)} 高于卖出线 {_usd(sell_above)}",
            "观望": f"股价 {_usd(price)} 在买入线 {_usd(buy_below)} 和卖出线 {_usd(sell_above)} 之间"}[label]
    # 参考：各估值方法的中间值（DCF 概率加权、历史中位数、行业倍数）分布在哪
    mids = sorted(b["mid"] for b in (rng or {}).get("bars", [])
                  if not b.get("reference") and b.get("mid") is not None and b["mid"] > 0)
    ctx_range = None
    if len(mids) >= 2:
        q1 = mids[(len(mids) - 1) // 4]
        q3 = mids[-1 - (len(mids) - 1) // 4]
        ctx_range = {"low": q1, "high": q3, "n": len(mids),
                     "text": f"{len(mids)} 种估值方法的中间值大多落在 {_usd(q1)}–{_usd(q3)}"}
    return {"label": label, "price": price, "buy_below": buy_below, "sell_above": sell_above,
            "p50": w, "p90": p90, "price_share_above": dist.get("price_share_above"),
            "zone": zone, "context_range": ctx_range,
            "rule": (f"买入线 = DCF 模拟中位数 {_usd(w)} 打 {_pct(1 - mos)} 折（留 {_pct(mos)} 安全边际）；"
                     f"卖出线 = 模拟 P90 {_usd(sell_above)}（股价超过它，说明 90% 的模拟价值都低于现价）；"
                     "中间为观望。这是按规则算出的模型信号，结果取决于 DCF 假设范围。")}


def build_summary(metrics: list[dict[str, Any]], strat: list[dict[str, Any]], dcf_out: dict[str, Any] | None,
                  thesis_items: list[dict[str, Any]], price: float | None, mos: float,
                  context: dict[str, Any] | None = None, range_out: dict[str, Any] | None = None) -> dict[str, Any]:
    """总结（用户 2026-12-06 第三轮）：开头给结论 + 简要理由；每条 = 观点（text）+ 理由（why，数据为辅）。全部规则生成。"""
    ctx = context or {}
    pros: list[dict[str, str]] = []
    cons: list[dict[str, str]] = []
    split: list[dict[str, str]] = []
    conds: list[dict[str, str]] = []
    by = {m["metric_id"]: m for m in metrics}
    score = 0                 # 估值信号：+ 有吸引力，− 偏高
    pos_src: list[str] = []   # 看起来便宜的角度
    neg_src: list[str] = []   # 看起来偏贵的角度
    key_points: list[tuple[int, str]] = []   # (重要性, 观点)，用于开头的简要理由

    # 1 自身历史：多个倍数同时处于低 / 高区
    val_ms = [m for m in metrics if m["group"] != "trend" and m.get("history")]
    sig5 = [(m, (m["history"]["windows"]["5y"].get("signal") or {}).get("signal")) for m in val_ms]
    sig5 = [(m, s) for m, s in sig5 if s]
    if sig5:
        lows = [m for m, s in sig5 if s == "cheap"]
        highs = [m for m, s in sig5 if s == "expensive"]
        pe = by.get("pe")
        pe_st = ((pe or {}).get("history") or {}).get("stats") if pe else None
        eg = (f"例如 P/E {pe['current']['value']:.1f}x，过去 5 年中位数 {pe_st['median']:.1f}x。"
              if pe and pe_st and pe["current"].get("value") else "")
        if len(lows) * 3 >= len(sig5) * 2:
            score += 1
            pos_src.append("自身历史")
            t = "市场给的估值处在公司自身 5 年来最低的区域"
            pros.append(_item(t, f"{len(sig5)} 个有历史数据的估值指标中，{len(lows)} 个处在过去 5 年最便宜的 30% 区间。{eg}"
                                 "多个指标同时如此，说明不是单一指标的偶然；但估值低也可能反映市场担心未来增长放缓。"))
            key_points.append((3, t))
        elif len(highs) * 3 >= len(sig5) * 2:
            score -= 1
            neg_src.append("自身历史")
            t = "市场给的估值高于公司自身常态"
            cons.append(_item(t, f"{len(sig5)} 个有历史数据的估值指标中，{len(highs)} 个处在过去 5 年最贵的 30% 区间。{eg}"
                                 "价格里已经包含了更乐观的预期，增长不及预期时估值有回落压力。"))
            key_points.append((3, t))

    # 2 和同行比：合并成一条，并用利润率 / 增长解释折价或溢价是否合理
    gm, gm_ind = ctx.get("gross_margin"), ctx.get("gross_margin_industry")
    om, om_ind = ctx.get("operating_margin"), ctx.get("operating_margin_industry")
    gr, gr_ind = ctx.get("revenue_cagr_3y"), ctx.get("expected_growth_industry")
    pairs = [(n, a, b) for n, a, b in (("Gross Margin", gm, gm_ind), ("Operating Margin", om, om_ind),
                                       ("营收增速", gr, gr_ind)) if a is not None and b is not None]
    better = [n for n, a, b in pairs if a > b]
    facts = "，".join(f"{n} {_pct(a)}（行业 {_pct(b)}）" for n, a, b in pairs)
    ind = [(by[mid], by[mid]["industry_signal"]) for mid in SUMMARY_INDUSTRY
           if by.get(mid) and by[mid].get("industry_signal") and by[mid]["industry_signal"]["kind"] == "pct"]
    if ind:
        cheap = [(m, s) for m, s in ind if s["signal"] == "cheap"]
        dear = [(m, s) for m, s in ind if s["signal"] == "expensive"]
        stronger = bool(pairs) and len(better) * 2 >= len(pairs)
        if len(cheap) * 2 > len(ind):
            score += 1
            pos_src.append("同行对比")
            rng = sorted(-s["diff"] for _, s in cheap)
            names = "、".join(m["name_en"] for m, _ in cheap)
            span = f"{_pct(rng[0])}" if len(rng) == 1 else f"{_pct(rng[0])}–{_pct(rng[-1])}"
            t = "比同行便宜，而且利润率和增长不弱于同行" if stronger else "比同行便宜，但利润率和增长没有优势"
            why = f"{names} 比行业平均低 {span}。" + (f"{facts}。" if facts else "")
            why += ("利润率和增长更好却更便宜，说明市场可能担心这种优势难以持续；若优势能保持，存在重估空间。" if stronger
                    else "折价可能是对较弱基本面的合理反映，不一定是机会。" if pairs else "需要结合利润率和增长判断折价是否合理。")
            (pros if stronger or not pairs else split).append(_item(t, why))
            key_points.append((3, t))
        elif len(dear) * 2 > len(ind):
            score -= 1
            neg_src.append("同行对比")
            rng = sorted(s["diff"] for _, s in dear)
            names = "、".join(m["name_en"] for m, _ in dear)
            span = f"{_pct(rng[0])}" if len(rng) == 1 else f"{_pct(rng[0])}–{_pct(rng[-1])}"
            t = "比同行贵，溢价有利润率和增长支撑" if stronger else "比同行贵，而且利润率和增长并不更好"
            why = f"{names} 比行业平均高 {span}。" + (f"{facts}。" if facts else "")
            why += ("更高的利润率和增长解释了溢价，但要靠持续跑赢同行来维持。" if stronger
                    else "溢价缺乏利润率或增长的支撑，回落风险较大。")
            (split if stronger else cons).append(_item(t, why))
            key_points.append((3, t))

    # 3 DCF
    dist = (dcf_out or {}).get("distribution") or {}
    if dcf_out and dist.get("p50") and price:
        w = dist["p50"]
        up = w / price - 1
        sc = dcf_out["scenarios"]
        bp = sc["base"]["params"]
        assume = (f"Base 假设未来 5 年营收每年增长 {_fmt(bp.get('growth'), 'ratio')}、FCF Margin "
                  f"{_fmt(bp.get('fcf_margin'), 'ratio')}、折现率 {_fmt(bp.get('wacc'), 'ratio')}。")
        val_line = (f"1 万次模拟的中位数每股 {_usd(w)}，比股价{'高' if up >= 0 else '低'} {_pct(abs(up))}；"
                    f"80% 落在 {_usd(dist.get('p10'))}–{_usd(dist.get('p90'))}。")
        share = dist.get("price_share_above")
        bear_line = ""
        if share is not None:
            if share >= 0.9:
                bear_line = f"{_pct(share)} 的模拟价值高于现价，假设偏差时下行风险也有限。"
            elif share <= 0.1:
                bear_line = f"只有 {_pct(share)} 的模拟价值高于现价，要靠假设范围之外的好结果才撑得起现价。"
            else:
                bear_line = f"{_pct(share)} 的模拟价值高于现价，结论取决于未来更接近哪一端。"
        if up >= mos:
            score += 1
            pos_src.append("现金流模型")
            t = "按现金流折现，股价有足够的安全边际"
            pros.append(_item(t, val_line + bear_line + assume))
        elif up < 0:
            score -= 1
            neg_src.append("现金流模型")
            t = "按现金流折现，当前股价没有安全边际"
            cons.append(_item(t, val_line + bear_line + assume))
        else:
            t = "按现金流折现，股价大致合理，但安全边际不足"
            split.append(_item(t, val_line + f"低于价值投资常要求的 {_pct(mos)} 安全边际。" + assume))
        key_points.append((4, t))
        conds.append(_item(f"股价 ≤ {_usd(w * (1 - mos))}",
                           f"= DCF 模拟中位数 {_usd(w)} 打 {_pct(1 - mos)} 折，留出 {_pct(mos)} 安全边际"))

        # 4 反推隐含增长
        ig = dcf_out["implied_growth"]
        ex = ig.get("explain") or {}
        tone = ex.get("tone")
        if ig.get("value") is not None and tone:
            hist = next((c for c in ig["compare"] if c["key"] == "revenue_cagr_3y"), None)
            why = (f"按现在的股价倒推，市场只要求未来 5 年营收每年增长约 {_pct(ig['value'])}" if tone == "cheap" else
                   f"按现在的股价倒推，市场要求未来 5 年营收每年增长约 {_pct(ig['value'])}")
            why += (f"，过去 3 年实际是 {_pct(hist['value'])}。" if hist and hist["value"] is not None else "。")
            if tone == "cheap":
                score += 1
                pos_src.append("隐含增长")
                pros.append(_item("股价只计入了比历史更低的增长", why + "只要增长不大幅失速，现价的要求不高。"))
            elif tone == "expensive":
                score -= 1
                neg_src.append("隐含增长")
                cons.append(_item("股价计入的增长预期高于历史和行业", why + "需要公司加速增长才能撑住现价。"))
            else:
                split.append(_item("股价计入的增长与历史 / 行业大致一致", why + "估值基本反映了延续现状。"))
            ph = ig.get("price_at_hist_growth")
            if hist and hist["value"] is not None and ig["value"] > hist["value"] and ph is not None:
                conds.append(_item(f"股价 ≤ {_usd(ph)}", f"这个价格只要求公司维持过去 3 年 {_pct(hist['value'])} 的营收增速"))

    # 5 策略：观点 = 策略结论，理由 = 每条规则说明什么（附当前值）
    def crit_reason(rs: list[dict[str, Any]], status: tuple[str, ...], key: str) -> str:
        out = []
        for r in rs:
            if r["status"] in status and r.get(key):
                v = r["value"]
                short = _fmt(v, r["unit"]) if r["compare"] != "history" else f"第 {round(v * 100)} 百分位"
                out.append(f"{r[key]}（{r['name_en']} {short}）")
        return "；".join(out)

    for s in strat:
        res = s["results"]
        ok = crit_reason(res, ("pass",), "pass_means")
        bad = crit_reason(res, ("fail", "partial"), "fail_means")
        if s["verdict"] == "match":
            t = f"{s.get('view_match') or '符合'}（符合 {s['name']}）"
            pros.append(_item(t, ok + "。"))
            if s["key"] in ("quality", "growth"):
                key_points.append((2, t))
        elif s["verdict"] == "mismatch":
            t = f"{s.get('view_mismatch') or '不符合'}（不符合 {s['name']}）"
            cons.append(_item(t, bad + "。" + (f"满足的方面：{ok}。" if ok else "")))
            if s["key"] == "momentum":
                key_points.append((1, t))
        elif s["verdict"] == "partial":
            parts = [f"满足：{ok}" if ok else "", f"不足：{bad}" if bad else ""]
            split.append(_item(f"{s['name']} 部分符合", "；".join(x for x in parts if x) + "。"))

    # 6 现金回报 vs 国债
    rf = ctx.get("risk_free")
    fy = (by.get("fcf_yield") or {}).get("current", {}).get("value")
    if rf is not None and fy is not None:
        if fy < rf:
            cons.append(_item("现在买入的现金回报低于国债",
                              f"FCF Yield {_pct(fy, 1)}，10Y 国债 {_pct(rf, 1)}：每年的自由现金流回报不如无风险资产，"
                              "投资回报要靠未来增长来弥补。"))
        elif fy > rf + 0.02:
            pros.append(_item("现在买入的现金回报明显高于国债",
                              f"FCF Yield {_pct(fy, 1)}，10Y 国债 {_pct(rf, 1)}：即使不增长，现金回报也高于无风险资产。"))

    # 7 价格趋势
    mo = (by.get("momentum_12_1") or {}).get("current", {}).get("value")
    sma = (by.get("price_vs_sma10") or {}).get("current", {}).get("value")
    dd = (by.get("drawdown_52w") or {}).get("current", {}).get("value")
    if mo is not None and sma is not None:
        facts_t = (f"过去 12 个月{'上涨' if mo >= 0 else '下跌'} {_pct(abs(mo))}，"
                   f"股价在 10 个月均线{'上方' if sma >= 0 else '下方'} {_pct(abs(sma))}"
                   + (f"，离 52 周高点 {_pct(dd)}" if dd is not None else ""))
        if mo < 0 and sma < 0:
            t = "价格趋势向下"
            cons.append(_item(t, facts_t + "。市场情绪偏弱，短期内下跌可能延续；逆向投资者会关注，但要先确认基本面没变坏。"))
            key_points.append((2, t))
        elif mo > 0 and sma > 0:
            pros.append(_item("价格处在上升趋势", facts_t + "。市场情绪向好，趋势短期内倾向于延续。"))

    # 8 投资逻辑
    ok_t = [t for t in thesis_items if t["status"] == "pass"]
    bad_t = [t for t in thesis_items if t["status"] == "fail"]
    watch = [t for t in thesis_items if t["status"] == "watch"]
    if thesis_items and ok_t and not bad_t:
        pros.append(_item(f"你的投资逻辑 {len(ok_t)}/{len(thesis_items)} 条仍成立", "；".join(t["text"] for t in ok_t)))
    for t in bad_t:
        cons.append(_item(f"你的投资逻辑不成立：{t['text']}", t.get("reason") or "最新数据不满足你设定的条件"))
    for t in watch:
        split.append(_item(f"你的投资逻辑需关注：{t['text']}", t.get("reason") or "离阈值很近或连续恶化"))

    # 结论：估值信号合计 + 生意质量 + 趋势
    q = next((s for s in strat if s["key"] == "quality"), None)
    quality_good = q is not None and q["verdict"] == "match"
    trend_down = mo is not None and sma is not None and mo < 0 and sma < 0

    if pos_src and neg_src:
        head, stance = f"从{'、'.join(pos_src)}看便宜，但{'、'.join(neg_src)}显示偏贵", "mixed"
    elif score >= 2:
        head, stance = "估值有吸引力：" + "、".join(pos_src) + "都显示便宜", "attractive"
    elif score <= -2:
        head, stance = "估值偏高：" + "、".join(neg_src) + "都显示偏贵", "stretched"
    elif pos_src:
        head, stance = f"从{'、'.join(pos_src)}看便宜，其他角度没有明确信号", "mixed"
    elif neg_src:
        head, stance = f"从{'、'.join(neg_src)}看偏贵，其他角度没有明确信号", "mixed"
    else:
        head, stance = "估值处在合理范围，没有明显信号", "fair"

    tail = (["生意质量高"] if quality_good else []) + (["价格趋势向下"] if trend_down else [])
    headline = head + ("；" + "、".join(tail) if tail else "")
    reasons = [t for _, t in sorted(key_points, key=lambda x: -x[0])][:4]
    signal = _price_signal(dcf_out, price, mos, range_out)
    return {"conclusion": {"headline": headline, "stance": stance, "reasons": reasons, "signal": signal},
            "pros": pros, "cons": cons, "divergences": split, "conditions": conds}


# ---------------------------------------------------------------- 板块 ⓘ 说明


def build_sections(page: dict[str, Any], val: dict[str, Any], rcfg: dict[str, Any], ctx: IndustryContext
                   ) -> dict[str, dict[str, list[str]]]:
    """每个板块：data（用了什么数据）、method（怎么用）、result（得到什么）、read（怎么看）。"""
    price = val.get("price") or {}
    shares = val.get("shares") or {}
    pe = next((m for m in page["metrics"] if m["metric_id"] == "pe"), None)
    ttm = ((pe or {}).get("current") or {}).get("inputs", {}).get("net_income") or {}
    ttm_label = ttm.get("label") if isinstance(ttm, dict) else None
    ind = ctx.damodaran or "—"
    out: dict[str, dict[str, list[str]]] = {}

    # 1 估值指标
    groups = [m for m in page["metrics"] if m["group"] != "trend"]
    h_c = sum(1 for m in groups if ((m.get("history") or {}).get("windows", {}).get("5y", {}).get("signal") or {})
              .get("signal") == "cheap")
    h_e = sum(1 for m in groups if ((m.get("history") or {}).get("windows", {}).get("5y", {}).get("signal") or {})
              .get("signal") == "expensive")
    i_c = sum(1 for m in groups if (m.get("industry_signal") or {}).get("signal") == "cheap")
    i_e = sum(1 for m in groups if (m.get("industry_signal") or {}).get("signal") == "expensive")
    out["metrics"] = {
        "data": [
            f"股价：Alpha Vantage 月度数据，最新收盘 {_usd(price.get('close'))}（{price.get('day', '—')}）",
            f"股数：最新申报封面的 Shares Outstanding（{shares.get('as_of', '—')}）",
            f"财务数：SEC XBRL，最新 TTM（最近 4 个季度合计{'，' + ttm_label if ttm_label else ''}）。"
            "TTM 截止日 = 最新一份 10-Q / 10-K 的期末，下一份申报出来后自动更新",
            f"行业值：Damodaran {ind} 行业汇总值",
        ],
        "method": [
            "当前倍数 = 最新股价 × 股数 ÷ 最新 TTM 财务数",
            f"自身历史：最近 {rcfg['history_months']} 个月（5 年）/ {rcfg['history_short_months']} 个月（3 年），"
            "每个月末用当时股价 × 当时股数 ÷ 当时最新的 TTM（拆股已换算）",
            "分位 = 历史上有多少比例的月份 ≤ 当前值；区间取 10%–90% 分位，去掉极端月份",
            "价格趋势用月度复权收盘价计算",
        ],
        "result": [f"对比自身 5 年：{h_c} 个指标处于估值低位、{h_e} 个处于估值高位；对比行业：{i_c} 个折价、{i_e} 个溢价"],
        "read": [
            "P2 = 第 2 百分位：当前倍数只高于过去 2% 的月份，也就是比过去几乎所有时候都便宜；P90 = 比 90% 的月份都贵",
            "估值低位 / 中位 / 高位：倍数在自身历史的低 30% / 中间 / 高 30%（收益率类反过来：收益率越高，估值越低）",
            "较行业折价 31% = 市场给这家公司的倍数比行业平均低 31%（买同样 $1 的利润或营收付的钱更少）；溢价反之；相差 20% 以内算相当",
            "白话：倍数类（P/E、EV/…、P/…）越低越便宜；收益率类（… Yield）越高越便宜。颜色：蓝 = 低位 / 折价，灰 = 中位 / 相当，橙 = 高位 / 溢价",
            "默认看 5 年：覆盖一个完整的利率和景气周期（如 2022 年加息、2023 年后的 AI 行情），60 个样本更稳；"
            "3 年只有 36 个月，容易被单一阶段主导，但更能反映公司当前的增长阶段，可以切换对比",
            "估值低位不等于值得买：可能是市场预期增长放缓，要结合下面的策略、DCF 和基本面一起看",
        ],
    }

    # 2 策略
    st = page.get("strategies") or []
    cnt = {k: sum(1 for s in st if s["verdict"] == k) for k in ("match", "partial", "mismatch", "na")}
    out["strategies"] = {
        "data": ["上面的估值指标和价格趋势", "财务指标（ROIC、Gross Margin、Revenue CAGR 等，SEC XBRL）",
                 f"Damodaran {ind} 行业值", "规则和阈值：config/strategies.yaml，可在界面修改"],
        "method": ["每个策略 2–3 条规则：满足 ✓；差一点（离阈值 10% 内）~；不满足 ✗；缺数据不计",
                   "全部 ✓ = 符合；得分（✓ 1 分、~ 0.5 分）≥ 一半 = 部分符合；否则不符合"],
        "result": [f"{len(st)} 个策略：符合 {cnt['match']}、部分符合 {cnt['partial']}、不符合 {cnt['mismatch']}"
                   + (f"、数据不足 {cnt['na']}" if cnt["na"] else "")],
        "read": ["策略不是买卖信号：说明这家公司现在像哪种投资风格的标的",
                 "价值 / 逆向和成长 / 动量的信号经常相反，选一种和你持有期、风险偏好一致的风格",
                 "阈值是经验值，可以按自己的标准修改"],
    }

    # 3 DCF
    d = page.get("dcf") or {}
    sc = d.get("scenarios") or {}
    winputs = ((d.get("sources") or {}).get("wacc") or {}).get("inputs") or {}
    rf = (winputs.get("risk_free") or {}).get("value")
    erp = (winputs.get("erp") or {}).get("value")
    beta = (winputs.get("beta") or {}).get("value")
    rev = (d.get("base_inputs") or {}).get("revenue") or {}
    out["dcf"] = {
        "data": [f"Revenue：{rev.get('label', '—')}（SEC XBRL）", "FCF Margin：最近 5 个财年（Operating Cash Flow − Capex）/ Revenue",
                 f"WACC：10Y 国债 {_fmt(rf, 'ratio')}（美国财政部）、ERP {_fmt(erp, 'ratio')}（Damodaran）、"
                 f"行业 Beta {beta:.2f}（Damodaran）" if beta is not None else "WACC：10Y 国债、ERP、行业 Beta",
                 "增速：分析师一致预期（Alpha Vantage）、公司 Revenue 3Y CAGR、Damodaran 行业未来 2 年预期",
                 "Net Debt、Shares Outstanding：最新申报"],
        "method": ["第 1–5 年营收按增速增长，第 6–10 年线性降到永续增长率",
                   "每年 FCF = Revenue × FCF Margin，按 WACC 折现；第 10 年后用永续增长公式算终值",
                   "每股价值 = (企业价值 − Net Debt) ÷ 股数",
                   "Bear / Base / Bull 的参数 = 每个假设的最低 / 最可能 / 最高，三角分布独立抽样 1 万次，取 P10 / P50 / P90",
                   "龙卷风图：一次只把一个假设从最低换到最高，其余用 Base"],
        "result": [f"P10 / P50 / P90 每股 {_usd((d.get('distribution') or {}).get('p10'))} / "
                   f"{_usd((d.get('distribution') or {}).get('p50'))} / {_usd((d.get('distribution') or {}).get('p90'))}，"
                   f"当前股价 {_usd(price.get('close'))}"],
        "read": ["中位数 > 股价 = 模型认为低估；价值投资通常要求 20% 以上的安全边际",
                 "“X% 的模拟价值高于现价”是假设范围内的模型比例，不是股价上涨概率",
                 "龙卷风图最长的一条 = 最值得研究的假设",
                 "终值占比高（> 70%）说明价值主要来自 10 年后，对永续增长和 WACC 很敏感",
                 "假设可以改：点数字修改后保存，可恢复默认"],
    }

    # 4 估值区间
    rng = page.get("range") or {}
    out["range"] = {
        "data": ["DCF 模拟 P10–P90", "自身 5 年 P/E、EV/Sales 区间", f"Damodaran {ind} 行业 P/E、EV/Sales、EV/EBITDA",
                 "过去 12 个月股价（月度最高 / 最低）"],
        "method": ["把每种方法都换算成“每股值多少钱”放在同一条价格轴上",
                   "历史倍数：倍数区间 × 当前 TTM 盈利（或营收，EV 类再减 Net Debt）÷ 股数",
                   "行业倍数：行业值 × 公司当前盈利 / 营收 ÷ 股数（只有一个数，画成点）"],
        "result": [(rng.get("conclusion") or {}).get("text") or "暂无数据"],
        "read": ["红色竖线 = 当前股价。股价在条形左边 = 低估（按这种方法股票值得更多，白话：便宜）；在右边 = 高估（白话：贵）",
                 "折价 30% = 股价比这种方法算出的每股价值低 30%；溢价反之",
                 "多种方法都指向同一边时结论更可靠；方法之间差得远说明估值分歧大",
                 "52 周区间只是参照，不是估值方法"],
    }

    # 5 反推隐含增长
    ig = d.get("implied_growth") or {}
    out["implied"] = {
        "data": ["当前股价", "DCF Base 情景的 FCF Margin、WACC、永续增长", "公司 Revenue 3Y / 5Y CAGR、分析师一致预期、行业增速"],
        "method": [ig.get("method") or "反向求解 DCF：让模型价值正好等于股价"],
        "result": [f"隐含营收增速 {_fmt(ig.get('value'), 'ratio')}" if ig.get("value") is not None
                   else ig.get("unavailable_reason") or "暂无数据"],
        "read": ["这是“股价里已经计入了多少增长”：隐含增速高于公司能做到的增速 = 高估（贵）；低于 = 低估（便宜）",
                 "比直接猜目标价更客观：你只需要判断公司能否达到这个增速"],
    }

    # 6 投资逻辑
    out["theses"] = {
        "data": ["你写下的条件（指标 + 运算符 + 阈值）", "每次新 10-Q / 10-K 入库后的最新指标值"],
        "method": ["自动对照每条条件；满足但离阈值不到 10%，或连续 2 期变差 → 需关注"],
        "result": [f"{len(page.get('theses') or [])} 条逻辑"],
        "read": ["逻辑不成立时，重新审视当初买入的理由，而不是只看股价"],
    }

    # 7 总结
    s = page.get("summary") or {}
    out["summary"] = {
        "data": ["本页所有板块的规则判断结果"],
        "method": ["规则汇总，不调用 AI：自身历史位置、和同行比（结合利润率 / 增长）、DCF 安全边际、反推增长、"
                   "策略结论、现金回报 vs 国债、价格趋势",
                   "开头的结论：估值类信号（历史、同行、DCF、反推增长）相加，≥ 2 有吸引力，≤ −2 偏高，其余为分歧；"
                   "再补充生意质量和价格趋势"],
        "result": [f"支持 {len(s.get('pros', []))} 条、反对 {len(s.get('cons', []))} 条、"
                   f"分歧 {len(s.get('divergences', []))} 条"],
        "read": ["每条点开可看理由；支持和反对的条数不代表结论，要看哪几条对你最重要"],
    }
    return out


# ---------------------------------------------------------------- 入口


def build_page(session: Session, company: Company) -> dict[str, Any]:
    vcfg = dcf.dcf_config()
    rcfg = vcfg["range"]
    unsupported = unsupported_reason(company.sic)
    ctx = context_for_company(session, company)
    val = compute_valuation(session, company)
    extra = extra_metrics(session, company, val)
    price = (val.get("price") or {}).get("close")

    hist = None
    w52 = None
    series = None
    series_reason = val.get("unavailable_reason")
    try:
        series = valuation_mod.price_provider().monthly(company.ticker)   # 走模块属性，测试可替换
        hist = multiples_history(session, company, series, months=int(rcfg["history_months"]),
                                 min_months=int(rcfg["history_min_months"]), band=tuple(rcfg["history_band"]))
        w52 = week52(series, int(rcfg["week52_months"]))
    except DataUnavailable as e:
        series_reason = e.reason
    trend = trend_metrics(series, w52, price, series_reason, vcfg["trend"])
    all_vals = {**val["metrics"], **extra, **trend}

    metrics = build_metrics(session, company, ctx, all_vals, hist, rcfg)
    dcf_out = None if unsupported else build_dcf(session, company, ctx, val)
    rf = None
    try:
        rf = dcf.rate_providers()[0].ten_year().value
    except DataUnavailable:
        pass
    add_readings(metrics, rf)

    # 策略判断用的取数
    derived: dict[str, dict[str, Any] | None] = {}
    if dcf_out and (dcf_out.get("distribution") or {}).get("p50_upside") is not None:
        derived["dcf_upside"] = {"value": dcf_out["distribution"]["p50_upside"], "label": "DCF 模拟中位数"}
    pe_m = next(m for m in metrics if m["metric_id"] == "pe")
    if pe_m["history"] and pe_m["history"]["percentile"] is not None:
        derived["pe_percentile_5y"] = {"value": pe_m["history"]["percentile"], "label": "最近 60 个月"}

    def value_of(mid: str) -> dict[str, Any] | None:
        if mid in derived:
            return derived[mid]
        if mid in all_vals:
            v = all_vals[mid]
            return {"value": v["value"], "label": v["label"]} if v.get("value") is not None else None
        return company_value(session, company, mid)

    def hist_pct(mid: str) -> dict[str, Any] | None:
        m = next((x for x in metrics if x["metric_id"] == mid), None)
        if m and m["history"] and m["history"]["percentile"] is not None:
            return {"value": m["history"]["percentile"], "months": m["history"]["stats"]["months"]}
        return None

    look = strategies.MetricLookup(value=value_of, industry=lambda mid: _industry_ref(ctx, mid), history_pct=hist_pct)
    strat = [] if unsupported else strategies.evaluate_all(session, look)
    price_vals = {**all_vals, **{k: v for k, v in derived.items() if v}}
    thesis_items = theses.evaluate(session, company, price_vals)
    rng = None if unsupported else build_range(session, company, ctx, val, hist, w52, dcf_out,
                                               near=float(rcfg.get("near_band", 0.1)))

    def cv(mid: str) -> float | None:
        x = company_value(session, company, mid)
        return x["value"] if x else None

    def iv(mid: str) -> float | None:
        r = _industry_ref(ctx, mid)
        return r["value"] if r else None

    gstat = ctx.stats["damodaran"].get("expected_revenue_growth_2y")
    sctx = {"gross_margin": cv("gross_margin"), "gross_margin_industry": iv("gross_margin"),
            "operating_margin": cv("operating_margin"), "operating_margin_industry": iv("operating_margin"),
            "revenue_cagr_3y": cv("revenue_cagr_3y"), "expected_growth_industry": gstat.value if gstat else None,
            "risk_free": (((dcf_out or {}).get("sources") or {}).get("wacc") or {}).get("inputs", {})
            .get("risk_free", {}).get("value")}
    summary = ({"conclusion": None, "pros": [], "cons": [], "divergences": [], "conditions": []} if unsupported else
               build_summary(metrics, strat, dcf_out, [], price, float(vcfg["summary"]["margin_of_safety"]),
                             sctx, rng))

    page = {
        "ticker": company.ticker, "name": company.name, "unsupported_reason": unsupported,
        "price": val.get("price"), "shares": val.get("shares"), "price_unavailable_reason": series_reason,
        "industry": ctx.as_dict(),
        "metric_groups": [{"key": g["key"], "title": g["title"]} for g in METRIC_GROUPS],
        "metrics": metrics,
        "history_method": hist["method"] if hist else None, "splits": hist["splits"] if hist else [],
        "history_windows": {"5y": int(rcfg["history_months"]), "3y": int(rcfg["history_short_months"])},
        "week52": w52,
        "strategies": strat,
        "dcf": dcf_out,
        "range": rng,
        "theses": thesis_items,
        "summary": summary,
        "disclaimer": DISCLAIMER,
    }
    page["sections"] = build_sections(page, val, rcfg, ctx)
    page["ai_summary"] = None if unsupported else valuation_ai.load(session, company)
    return page
