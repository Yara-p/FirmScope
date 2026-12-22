"""阶段 7 的确定性计算：债券数学、隐含评级、回收率瀑布、股债对比、信用红旗。全部是规则，不调用 LLM。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

# ---------------------------------------------------------------- 债券数学（按久期近似，SPEC 8.6 第 1 点）


def years_between(a: date, b: date) -> float:
    return (b - a).days / 365.25


def bond_price(y: float, coupon: float, years: float, freq: int = 2) -> float:
    """每 100 面值的价格（年化收益率 y，按 freq 次付息；剩余期限不足一期时按一期算）。"""
    n = max(1, round(years * freq))
    c = coupon * 100 / freq
    r = y / freq
    if abs(r) < 1e-12:
        return c * n + 100
    return c * (1 - (1 + r) ** -n) / r + 100 * (1 + r) ** -n


def ytm(price: float, coupon: float, years: float, freq: int = 2) -> float | None:
    """二分法求到期收益率；价格不合理时返回 None。"""
    if price <= 0 or years <= 0:
        return None
    lo, hi = -0.5, 1.5
    plo, phi = bond_price(lo, coupon, years, freq), bond_price(hi, coupon, years, freq)
    if not (phi <= price <= plo):
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if bond_price(mid, coupon, years, freq) > price:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def modified_duration(y: float, coupon: float, years: float, freq: int = 2) -> float:
    n = max(1, round(years * freq))
    c = coupon * 100 / freq
    r = y / freq
    p = bond_price(y, coupon, years, freq)
    mac = sum((k / freq) * c / (1 + r) ** k for k in range(1, n + 1)) + (n / freq) * 100 / (1 + r) ** n
    return (mac / p) / (1 + r)


def shock_change(duration: float, dy: float) -> float:
    """价格变化百分比（久期近似）：ΔP / P ≈ −D_mod × Δy。"""
    return -duration * dy


# ---------------------------------------------------------------- 评级


SP_SCALE = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B+", "B", "B-",
            "CCC+", "CCC", "CCC-", "CC", "C", "D"]
MOODY_TO_SP = {"Aaa": "AAA", "Aa1": "AA+", "Aa2": "AA", "Aa3": "AA-", "A1": "A+", "A2": "A", "A3": "A-",
               "Baa1": "BBB+", "Baa2": "BBB", "Baa3": "BBB-", "Ba1": "BB+", "Ba2": "BB", "Ba3": "BB-", "B1": "B+",
               "B2": "B", "B3": "B-", "Caa1": "CCC+", "Caa2": "CCC", "Caa3": "CCC-", "Caa": "CCC", "Ca": "CC",
               "Ca2": "CC", "C": "C", "C2": "C", "D2": "D"}


def to_sp(rating: str) -> str | None:
    """评级统一到 S&P 刻度（Moody's 的 Baa2 → BBB）。认不出返回 None。"""
    r = rating.strip()
    if "/" in r:
        r = r.split("/")[-1].strip()
    if r in MOODY_TO_SP:
        return MOODY_TO_SP[r]
    r = r.upper().replace(" ", "")
    return r if r in SP_SCALE else None


def bucket(sp: str) -> str:
    """评级档（FRED 利差序列用）：去掉 +/-；CC 及以下并入 CCC。"""
    b = sp.rstrip("+-")
    return "CCC" if b in ("CC", "C", "D") else b


def notch_diff(a: str, b: str) -> int:
    """a 比 b 高几个子级（正数 = a 更好）。"""
    return SP_SCALE.index(b) - SP_SCALE.index(a)


# ---------------------------------------------------------------- 回收率瀑布（SPEC 8.6 第 6 点）

CLASS_ORDER = ["secured", "senior_unsecured", "subordinated"]
CLASS_LABELS = {"secured": "Secured", "senior_unsecured": "Senior Unsecured", "subordinated": "Subordinated",
                "equity": "Equity"}


@dataclass
class Waterfall:
    enterprise_value: float
    distributable: float
    claims: dict[str, float]
    recovered: dict[str, float]
    equity_residual: float

    def recovery(self, cls: str) -> float | None:
        c = self.claims.get(cls, 0)
        return self.recovered.get(cls, 0) / c if c > 0 else None

    def as_dict(self) -> dict[str, Any]:
        return {"enterprise_value": self.enterprise_value, "distributable": self.distributable,
                "classes": [{"class": k, "label": CLASS_LABELS[k], "claim": self.claims.get(k, 0),
                             "recovered": self.recovered.get(k, 0), "recovery": self.recovery(k)}
                            for k in CLASS_ORDER if self.claims.get(k, 0) > 0],
                "equity_residual": self.equity_residual}


def waterfall(ev: float, claims: dict[str, float], admin_share: float) -> Waterfall:
    dist = max(0.0, ev * (1 - admin_share))
    left = dist
    recovered: dict[str, float] = {}
    for k in CLASS_ORDER:
        c = claims.get(k, 0.0)
        take = min(c, left)
        recovered[k] = take
        left -= take
    return Waterfall(ev, dist, claims, recovered, left)


# ---------------------------------------------------------------- 加权指标


def weighted_coupon(bonds: list[dict[str, Any]]) -> tuple[float | None, float]:
    """加权平均票息（区间取中点）；返回 (值, 参与计算的本金占比)。"""
    num = den = 0.0
    total = sum(b["principal"] or 0 for b in bonds)
    for b in bonds:
        if b["coupon"] is None or not b["principal"]:
            continue
        c = b["coupon"] if b["coupon_max"] is None else (b["coupon"] + b["coupon_max"]) / 2
        num += c * b["principal"]
        den += b["principal"]
    return (num / den if den else None), (den / total if total else 0.0)


def weighted_maturity(bonds: list[dict[str, Any]], as_of: date) -> tuple[float | None, float]:
    num = den = 0.0
    total = sum(b["principal"] or 0 for b in bonds)
    for b in bonds:
        if not b["principal"]:
            continue
        yrs = maturity_years(b, as_of)
        if yrs is None:
            continue
        num += yrs * b["principal"]
        den += b["principal"]
    return (num / den if den else None), (den / total if total else 0.0)


def maturity_years(b: dict[str, Any], as_of: date) -> float | None:
    """剩余年限：有到期日用到期日；只有年份按年中（7/1）；年份区间取中点。"""
    if b.get("maturity_date"):
        d = b["maturity_date"] if isinstance(b["maturity_date"], date) else date.fromisoformat(b["maturity_date"])
        return max(0.0, years_between(as_of, d))
    y0, y1 = b.get("maturity_year"), b.get("maturity_year_max")
    if y0 is None:
        return None
    y = (y0 + y1) / 2 if y1 else y0
    return max(0.0, years_between(as_of, date(int(y), 7, 1)) + (y - int(y)))


# ---------------------------------------------------------------- 红旗（SPEC 8.6 扩展）


def rising_streak(values: list[float]) -> int:
    """最近连续上升的期数（values 按时间升序）。"""
    n = 0
    for a, b in zip(reversed(values[:-1]), reversed(values[1:])):
        if b > a:
            n += 1
        else:
            break
    return n


def negative_outlook(outlook: str | None) -> bool:
    return bool(outlook and re.search(r"negative|负面|developing", outlook, re.I))


def headroom(value: float, threshold: float, op: str) -> float | None:
    """契约余量：离阈值还有多远（占阈值的比例）。<= 型：(阈值 − 当前) / 阈值；>= 型：(当前 − 阈值) / 阈值。"""
    if threshold == 0:
        return None
    if op == "<=":
        return (threshold - value) / threshold
    if op == ">=":
        return (value - threshold) / threshold
    return None


def altman_z(wc: float, re_: float, ebit: float, mve: float, sales: float, ta: float, tl: float) -> float:
    """原始 Altman Z（上市制造业）：1.2 WC/TA + 1.4 RE/TA + 3.3 EBIT/TA + 0.6 MVE/TL + 1.0 Sales/TA。"""
    return 1.2 * wc / ta + 1.4 * re_ / ta + 3.3 * ebit / ta + 0.6 * mve / tl + 1.0 * sales / ta


def altman_zone(z: float) -> str:
    return "安全区" if z > 2.99 else ("灰色区" if z >= 1.81 else "困境区")
