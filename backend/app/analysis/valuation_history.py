"""估值倍数的自身历史区间（最近 60 个月末）和 52 周区间。全部确定性计算，不调用 LLM。

口径：
- 每个月末：市值 = 当月收盘价（未复权）× 当时最新的封面股数（dei:EntityCommonStockSharesOutstanding，
  封面日期 ≤ 月末）。若封面日期和月末之间发生拆股，用拆股系数把封面股数换算到月末口径。
- 拆股识别：Alpha Vantage 月度序列的 adjusted close / close 在拆股当月会跳变（≥ 1.4 倍或 ≤ 0.7 倍），
  跳变倍数取整为拆股比例（< 5 取最接近的 0.5 倍，≥ 5 取整数）。分红只让该比值缓慢变化，不会被误判。
- 基本面：metric_values 里期末日 ≤ 月末的最新 TTM（没有则财年）值；按期末日对齐，未考虑申报滞后。
- 52 周区间：最近 12 根月线的最高 / 最低价，按拆股系数换算到当前股数口径。
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_sources.alphavantage import MonthlyBar, MonthlySeries
from app.models import Company, MetricValue, XbrlFact

HISTORY_MULTIPLES = ["pe", "ps", "ev_sales", "ev_ebitda", "fcf_yield", "pb", "p_fcf", "ev_ebit", "earnings_yield"]
SPLIT_UP, SPLIT_DOWN = 1.4, 0.7


def detect_splits(bars: list[MonthlyBar]) -> list[tuple[date, float]]:
    """返回 [(拆股所在月的月线日期, 拆股比例)]；比例 > 1 为正拆（1 股变 k 股），< 1 为合股。"""
    out = []
    for prev, cur in zip(bars, bars[1:], strict=False):
        if prev.close <= 0 or cur.close <= 0 or prev.adjusted_close <= 0:
            continue
        r = (cur.adjusted_close / cur.close) / (prev.adjusted_close / prev.close)
        if r >= SPLIT_UP:
            k = round(r * 2) / 2 if r < 5 else float(round(r))
            out.append((cur.day, k))
        elif r <= SPLIT_DOWN:
            inv = 1 / r
            k = round(inv * 2) / 2 if inv < 5 else float(round(inv))
            out.append((cur.day, 1 / k))
    return out


def split_factor_after(splits: list[tuple[date, float]], d: date) -> float:
    """d 之后（不含 d 所在月线）发生的拆股比例连乘：d 时的 1 股 = 现在的 factor 股。"""
    f = 1.0
    for day, k in splits:
        if day > d:
            f *= k
    return f


@dataclass(frozen=True)
class _Pt:
    end: date
    value: float
    label: str


def _metric_points(session: Session, company: Company, metric_id: str) -> list[_Pt]:
    rows = session.scalars(select(MetricValue).where(
        MetricValue.company_id == company.id, MetricValue.metric_id == metric_id,
        MetricValue.period_type.in_(("TTM", "FY")), MetricValue.value.is_not(None)))
    by_end: dict[date, _Pt] = {}
    for r in rows:
        label = f"TTM 截至 {r.period_end.isoformat()}" if r.period_type == "TTM" else f"FY{r.fiscal_year}"
        if r.period_end not in by_end or r.period_type == "TTM":
            by_end[r.period_end] = _Pt(r.period_end, float(r.value), label)  # type: ignore[arg-type]
    return sorted(by_end.values(), key=lambda p: p.end)


def _asof(points: list[_Pt], d: date) -> _Pt | None:
    i = bisect.bisect_right([p.end for p in points], d)
    return points[i - 1] if i else None


def _cover_shares(session: Session, company: Company) -> list[tuple[date, float]]:
    rows = session.scalars(select(XbrlFact).where(
        XbrlFact.company_id == company.id, XbrlFact.taxonomy == "dei",
        XbrlFact.tag == "EntityCommonStockSharesOutstanding",
    ).order_by(XbrlFact.period_end, XbrlFact.filed.desc()))
    out: dict[date, float] = {}
    for f in rows:
        out.setdefault(f.period_end, f.value)   # 同一封面日期取最新申报的值（与 valuation.shares_outstanding 一致）
    return sorted(out.items())


def percentile_rank(values: list[float], x: float) -> float:
    """x 在 values 中的分位：≤ x 的比例（0–1）。"""
    if not values:
        return float("nan")
    return sum(v <= x for v in values) / len(values)


def quantile(values: list[float], q: float) -> float:
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def multiples_history(session: Session, company: Company, series: MonthlySeries, *, months: int,
                      min_months: int, band: tuple[float, float]) -> dict[str, Any]:
    """{metric_id: {points: [{date, value}], stats: {...} | None, unavailable_reason}} + 口径说明。"""
    bars = series.bars[-months:]
    splits = detect_splits(series.bars)
    covers = _cover_shares(session, company)
    cover_days = [c[0] for c in covers]
    need = {"net_income", "revenue", "ebitda", "free_cash_flow", "net_debt", "operating_income", "equity"}
    pts = {m: _metric_points(session, company, m) for m in need}

    series_out: dict[str, list[dict[str, Any]]] = {m: [] for m in HISTORY_MULTIPLES}
    for b in bars:
        i = bisect.bisect_right(cover_days, b.day)
        if not i:
            continue
        c_day, c_shares = covers[i - 1]
        # 封面日期之后、月末之前发生的拆股：换算封面股数
        shares = c_shares * split_factor_after(splits, c_day) / split_factor_after(splits, b.day)
        mcap = b.close * shares
        f = {m: _asof(pts[m], b.day) for m in need}

        def add(mid: str, v: float | None, b: MonthlyBar = b) -> None:
            if v is not None:
                series_out[mid].append({"date": b.day.isoformat(), "value": v})

        ni, rev, eb, fcf, nd = (f[k] for k in ("net_income", "revenue", "ebitda", "free_cash_flow", "net_debt"))
        add("pe", mcap / ni.value if ni and ni.value > 0 else None)
        add("ps", mcap / rev.value if rev and rev.value > 0 else None)
        add("ev_sales", (mcap + nd.value) / rev.value if rev and nd and rev.value > 0 else None)
        add("ev_ebitda", (mcap + nd.value) / eb.value if eb and nd and eb.value > 0 else None)
        add("fcf_yield", fcf.value / mcap if fcf and mcap > 0 else None)
        oi, eq = f["operating_income"], f["equity"]
        ev = mcap + nd.value if nd else None
        add("pb", mcap / eq.value if eq and eq.value > 0 else None)
        add("p_fcf", mcap / fcf.value if fcf and fcf.value > 0 else None)
        add("ev_ebit", ev / oi.value if oi and ev is not None and oi.value > 0 else None)
        add("earnings_yield", oi.value / ev if oi and ev is not None and ev > 0 else None)

    out: dict[str, Any] = {}
    for mid, pts_ in series_out.items():
        stats, reason = window_stats(pts_, months, min_months, band)
        out[mid] = {"points": pts_, "stats": stats, "unavailable_reason": reason}
    return {
        "metrics": out,
        "splits": [{"month": d.isoformat(), "ratio": k} for d, k in splits],
        "method": "月末收盘价 × 当时封面股数（拆股换算）；基本面取期末日 ≤ 月末的最新 TTM / 财年，未考虑申报滞后",
    }


def window_stats(points: list[dict[str, Any]], months: int, min_months: int, band: tuple[float, float]
                 ) -> tuple[dict[str, Any] | None, str | None]:
    """最近 months 个月的点（points 按日期升序）→ (区间统计, 缺数据原因)。"""
    s = points[-months:]
    vals = [p["value"] for p in s]
    if len(vals) < min_months:
        return None, f"只有 {len(vals)} 个月有数据，少于 {min_months} 个月不计算区间"
    return {"months": len(vals), "from": s[0]["date"], "to": s[-1]["date"],
            "min": min(vals), "max": max(vals), "median": quantile(vals, 0.5),
            "low": quantile(vals, band[0]), "high": quantile(vals, band[1]), "band": list(band)}, None


def week52(series: MonthlySeries, months: int) -> dict[str, Any] | None:
    """最近 N 根月线的最高 / 最低价，按拆股系数换算到当前口径。"""
    bars = series.bars[-months:]
    splits = detect_splits(series.bars)
    highs = [b.high / split_factor_after(splits, b.day) for b in bars if b.high]
    lows = [b.low / split_factor_after(splits, b.day) for b in bars if b.low]
    if not highs or not lows:
        return None
    return {"high": max(highs), "low": min(lows), "from": bars[0].day.isoformat(), "to": bars[-1].day.isoformat(),
            "months": len(bars), "method": f"最近 {len(bars)} 根月线的最高 / 最低价（月度数据近似 52 周区间）"}
