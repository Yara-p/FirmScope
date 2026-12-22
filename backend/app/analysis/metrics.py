"""指标计算：全部是确定性代码（SPEC 原则 3）。

每个指标对每个期间要么给出数值和完整的输入出处，要么给出“暂无数据”的原因，绝不填默认值。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.pipeline.standardize import Period, Standardized, StdValue, load_concepts

METRICS_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "metrics.yaml"
DAYS_PER_YEAR = 365


@lru_cache
def load_metric_defs(path: Path = METRICS_PATH) -> dict[str, dict[str, Any]]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class Unavailable(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Slot:
    """一个计算期间：FY（某财年）、TTM（截至某季末）、Q（某单季）。"""

    period_type: str
    fiscal_year: int
    fiscal_period: str          # FY 或 Q1..Q4

    def shifted(self, years: int) -> Slot:
        return Slot(self.period_type, self.fiscal_year - years, self.fiscal_period)

    def label(self) -> str:
        if self.period_type == "FY":
            return f"FY{self.fiscal_year}"
        if self.period_type == "TTM":
            return f"截至 FY{self.fiscal_year} {self.fiscal_period} 的 TTM"
        return f"FY{self.fiscal_year} {self.fiscal_period}"


@dataclass
class MetricResult:
    metric_id: str
    slot: Slot
    period_start: date | None
    period_end: date
    calendar_period: str
    value: float | None
    unavailable_reason: str | None
    inputs: dict[str, Any] | None
    unit: str
    share_basis: str | None
    formula_version: str


class Calculator:
    def __init__(self, std: Standardized):
        self.std = std
        self.concepts = load_concepts()
        self._index: dict[tuple[str, str, int, str], StdValue] = {}
        for cid, series in std.values.items():
            for p, v in series.items():
                fp = p.fiscal_period
                ptype = "FY" if p.period_type == "I" and fp == "FY" else p.period_type
                self._index[(cid, ptype, p.fiscal_year, fp)] = v

    # ---- 取数 ----

    def _name(self, cid: str) -> str:
        """界面上的科目 / 指标名一律用英文（name_en）。"""
        c = self.concepts.get(cid)
        if c:
            return c.name_en
        return load_metric_defs().get(cid, {}).get("name_en", cid)

    def flow(self, cid: str, slot: Slot) -> StdValue:
        v = self._index.get((cid, slot.period_type, slot.fiscal_year, slot.fiscal_period))
        if v is None:
            raise Unavailable(f"缺少 {self._name(cid)}（{slot.label()}）")
        return v

    def balance(self, cid: str, slot: Slot) -> StdValue:
        """期末余额：FY → 财年末；TTM / Q → 该季末。"""
        if slot.period_type == "FY":
            key = (cid, "FY", slot.fiscal_year, "FY")
        else:
            fp = "FY" if slot.fiscal_period == "Q4" else slot.fiscal_period
            key = (cid, "FY" if fp == "FY" else "I", slot.fiscal_year, fp)
        v = self._index.get(key)
        if v is None:
            raise Unavailable(f"缺少 {self._name(cid)} 期末余额（{slot.label()}）")
        return v

    def has(self, fn: Callable[[], Any]) -> bool:
        try:
            fn()
            return True
        except Unavailable:
            return False


def _rec(**items: StdValue | tuple[float, dict[str, Any]]) -> dict[str, Any]:
    out = {}
    for k, v in items.items():
        if isinstance(v, StdValue):
            out[k] = {"value": v.value, "period_end": v.period.end.isoformat(), **v.inputs()}
        else:
            out[k] = {"value": v[0], **v[1]}
    return out


Result = tuple[float, dict[str, Any]]


def _div(n: float, d: float, what: str) -> float:
    if d == 0:
        raise Unavailable(f"{what} 为 0，无法计算")
    return n / d


# ---------------------------------------------------------------- 派生科目

def item(calc: Calculator, cid: str, slot: Slot) -> Result:
    """报表科目（含派生科目），返回 (值, 出处)。"""
    if cid in DERIVED:
        return DERIVED[cid](calc, slot)
    v = calc.flow(cid, slot) if calc.concepts[cid].kind == "duration" else calc.balance(cid, slot)
    return v.value, v.inputs() | {"period_end": v.period.end.isoformat()}


def _gross_profit(calc: Calculator, slot: Slot) -> Result:
    try:
        v = calc.flow("gross_profit", slot)
        return v.value, v.inputs()
    except Unavailable:
        rev, cost = calc.flow("revenue", slot), calc.flow("cost_of_revenue", slot)
        return rev.value - cost.value, {"derived": "Revenue − Cost of Revenue", **_rec(revenue=rev, cost_of_revenue=cost)}


def _fcf(calc: Calculator, slot: Slot) -> Result:
    ocf, capex = calc.flow("operating_cash_flow", slot), calc.flow("capex", slot)
    return ocf.value - capex.value, _rec(operating_cash_flow=ocf, capex=capex)


def _ebitda(calc: Calculator, slot: Slot) -> Result:
    oi, da = calc.flow("operating_income", slot), calc.flow("depreciation_amortization", slot)
    return oi.value + da.value, _rec(operating_income=oi, depreciation_amortization=da)


def _total_debt(calc: Calculator, slot: Slot) -> Result:
    parts = ("long_term_debt_noncurrent", "long_term_debt_current", "short_term_borrowings")
    found, missing = {}, []
    for p in parts:
        try:
            found[p] = calc.balance(p, slot)
        except Unavailable:
            missing.append(p)
    if not found:
        raise Unavailable(f"未披露任何 Debt 科目（{slot.label()}）")
    inputs = _rec(**found)
    if missing:
        inputs["not_reported_treated_as_zero"] = missing
    return sum(v.value for v in found.values()), inputs


def _net_debt(calc: Calculator, slot: Slot) -> Result:
    debt, debt_in = _total_debt(calc, slot)
    cash = calc.balance("cash_and_short_term_investments", slot)
    return debt - cash.value, {"total_debt": {"value": debt, **debt_in}, **_rec(cash_and_short_term_investments=cash)}


DERIVED: dict[str, Callable[[Calculator, Slot], Result]] = {
    "gross_profit": _gross_profit,
    "free_cash_flow": _fcf,
    "ebitda": _ebitda,
    "total_debt": _total_debt,
    "net_debt": _net_debt,
}


# ---------------------------------------------------------------- 比率

def _growth(cid: str, years: int = 1) -> Callable[[Calculator, Slot], Result]:
    def f(calc: Calculator, slot: Slot) -> Result:
        cur, cur_in = item(calc, cid, slot)
        prev, prev_in = item(calc, cid, slot.shifted(years))
        if prev <= 0:
            raise Unavailable(f"{years} 年前同期 {calc._name(cid)} ≤ 0，增速无意义")
        if years == 1:
            value = cur / prev - 1
        else:
            if cur <= 0:
                raise Unavailable("本期值 ≤ 0，无法计算复合增速")
            value = (cur / prev) ** (1 / years) - 1
        out = {"current": {"value": cur, **cur_in}, "base": {"value": prev, **prev_in}}
        if cur_in.get("tags") and prev_in.get("tags") and cur_in["tags"] != prev_in["tags"]:
            out["note"] = "两期使用的 XBRL 标签不同（可能因会计准则变化重述），增速可能跨口径"
        return value, out
    return f


def _balance_growth(cid: str) -> Callable[[Calculator, Slot], Result]:
    def f(calc: Calculator, slot: Slot) -> Result:
        cur, prev = calc.balance(cid, slot), calc.balance(cid, slot.shifted(1))
        if prev.value <= 0:
            raise Unavailable(f"上年同期 {calc._name(cid)} ≤ 0，增速无意义")
        return cur.value / prev.value - 1, _rec(current=cur, base=prev)
    return f


def _ratio(num: str, den: str, *, den_positive: bool = False) -> Callable[[Calculator, Slot], Result]:
    def f(calc: Calculator, slot: Slot) -> Result:
        n, n_in = item(calc, num, slot)
        d, d_in = item(calc, den, slot)
        if den_positive and d <= 0:
            raise Unavailable(f"{calc._name(den)} ≤ 0，比率无意义")
        return _div(n, d, calc._name(den)), {num: {"value": n, **n_in}, den: {"value": d, **d_in}}
    return f


def _avg_balance(calc: Calculator, cid: str, slot: Slot) -> tuple[float, dict[str, Any]]:
    end, begin = calc.balance(cid, slot), calc.balance(cid, slot.shifted(1))
    return (end.value + begin.value) / 2, _rec(end=end, begin=begin)


def _avg_derived(calc: Calculator, cid: str, slot: Slot) -> tuple[float, dict[str, Any]]:
    end, end_in = item(calc, cid, slot)
    begin, begin_in = item(calc, cid, slot.shifted(1))
    return (end + begin) / 2, {"end": {"value": end, **end_in}, "begin": {"value": begin, **begin_in}}


def _roe(calc: Calculator, slot: Slot) -> Result:
    ni = calc.flow("net_income", slot)
    eq, eq_in = _avg_balance(calc, "equity", slot)
    if eq <= 0:
        raise Unavailable("Average Shareholders' Equity ≤ 0（例如大量回购），ROE 失真，请看 ROIC")
    return ni.value / eq, {**_rec(net_income=ni), "avg_equity": {"value": eq, **eq_in}}


def _roic(calc: Calculator, slot: Slot) -> Result:
    oi = calc.flow("operating_income", slot)
    tax, pretax = calc.flow("income_tax", slot), calc.flow("pretax_income", slot)
    if pretax.value <= 0:
        raise Unavailable("Pretax Income ≤ 0，Effective Tax Rate 无意义")
    rate = tax.value / pretax.value
    if not 0 <= rate <= 0.5:
        raise Unavailable(f"Effective Tax Rate {rate:.1%} 不在 0–50% 之间（可能有一次性税务项目），暂不计算")
    eq_end, eq_begin = calc.balance("equity", slot), calc.balance("equity", slot.shifted(1))
    nd_end, nd_end_in = _net_debt(calc, slot)
    nd_begin, nd_begin_in = _net_debt(calc, slot.shifted(1))
    ic = (eq_end.value + nd_end + eq_begin.value + nd_begin) / 2
    if ic <= 0:
        raise Unavailable("Average Invested Capital ≤ 0（净现金远大于 Equity 与 Debt 之和），ROIC 无意义")
    nopat = oi.value * (1 - rate)
    return nopat / ic, {
        **_rec(operating_income=oi, income_tax=tax, pretax_income=pretax, equity_end=eq_end, equity_begin=eq_begin),
        "effective_tax_rate": rate, "nopat": nopat, "avg_invested_capital": ic,
        "net_debt_end": {"value": nd_end, **nd_end_in}, "net_debt_begin": {"value": nd_begin, **nd_begin_in},
    }


def _asset_turnover(calc: Calculator, slot: Slot) -> Result:
    rev = calc.flow("revenue", slot)
    assets, a_in = _avg_balance(calc, "total_assets", slot)
    return _div(rev.value, assets, "Average Total Assets"), {**_rec(revenue=rev), "avg_total_assets": {"value": assets, **a_in}}


def _equity_multiplier(calc: Calculator, slot: Slot) -> Result:
    assets, a_in = _avg_balance(calc, "total_assets", slot)
    eq, eq_in = _avg_balance(calc, "equity", slot)
    if eq <= 0:
        raise Unavailable("Average Shareholders' Equity ≤ 0，Equity Multiplier 无意义")
    return assets / eq, {"avg_total_assets": {"value": assets, **a_in}, "avg_equity": {"value": eq, **eq_in}}


def _days(balance_cid: str, flow_cid: str) -> Callable[[Calculator, Slot], Result]:
    def f(calc: Calculator, slot: Slot) -> Result:
        bal, b_in = _avg_balance(calc, balance_cid, slot)
        flow = calc.flow(flow_cid, slot)
        if flow.value <= 0:
            raise Unavailable(f"{calc._name(flow_cid)} ≤ 0，周转天数（DSO / DIO / DPO）无意义")
        return bal / flow.value * DAYS_PER_YEAR, {f"avg_{balance_cid}": {"value": bal, **b_in}, **_rec(**{flow_cid: flow})}
    return f


def _net_debt_to_ebitda(calc: Calculator, slot: Slot) -> Result:
    nd, nd_in = _net_debt(calc, slot)
    eb, eb_in = _ebitda(calc, slot)
    if eb <= 0:
        raise Unavailable("EBITDA ≤ 0，比率无意义")
    return nd / eb, {"net_debt": {"value": nd, **nd_in}, "ebitda": {"value": eb, **eb_in}}


def _interest_coverage(calc: Calculator, slot: Slot) -> Result:
    oi = calc.flow("operating_income", slot)
    try:
        ie = calc.flow("interest_expense", slot)
    except Unavailable as e:
        raise Unavailable(f"未披露 Interest Expense（{slot.label()}），可能没有有息负债") from e
    if ie.value <= 0:
        raise Unavailable("Interest Expense ≤ 0，Interest Coverage 无意义")
    return oi.value / ie.value, _rec(operating_income=oi, interest_expense=ie)


def _ebitda_to_interest(calc: Calculator, slot: Slot) -> Result:
    eb, eb_in = _ebitda(calc, slot)
    try:
        ie = calc.flow("interest_expense", slot)
    except Unavailable as e:
        raise Unavailable(f"未披露 Interest Expense（{slot.label()}），可能没有有息负债") from e
    if ie.value <= 0:
        raise Unavailable("Interest Expense ≤ 0，EBITDA / Interest 无意义")
    return eb / ie.value, {"ebitda": {"value": eb, **eb_in}, **_rec(interest_expense=ie)}


def _fcf_to_debt(calc: Calculator, slot: Slot) -> Result:
    fcf, fcf_in = _fcf(calc, slot)
    td, td_in = _total_debt(calc, slot)
    if td <= 0:
        raise Unavailable("Total Debt = 0，FCF / Total Debt 无意义")
    return fcf / td, {"free_cash_flow": {"value": fcf, **fcf_in}, "total_debt": {"value": td, **td_in}}


def _end_ratio(num: str, den: str) -> Callable[[Calculator, Slot], Result]:
    def f(calc: Calculator, slot: Slot) -> Result:
        n, d = calc.balance(num, slot), calc.balance(den, slot)
        return _div(n.value, d.value, calc._name(den)), _rec(**{num: n, den: d})
    return f


def _shares_change(calc: Calculator, slot: Slot) -> Result:
    cur, prev = calc.flow("diluted_shares", slot), calc.flow("diluted_shares", slot.shifted(1))
    return _div(cur.value, prev.value, "上年 Diluted Shares") - 1, _rec(current=cur, base=prev)


def _ocf_to_ni(calc: Calculator, slot: Slot) -> Result:
    ocf, ni = calc.flow("operating_cash_flow", slot), calc.flow("net_income", slot)
    if ni.value <= 0:
        raise Unavailable("Net Income ≤ 0，比率无意义")
    return ocf.value / ni.value, _rec(operating_cash_flow=ocf, net_income=ni)


def _effective_tax_rate(calc: Calculator, slot: Slot) -> Result:
    tax, pretax = calc.flow("income_tax", slot), calc.flow("pretax_income", slot)
    if pretax.value <= 0:
        raise Unavailable("Pretax Income ≤ 0，Effective Tax Rate 无意义")
    return tax.value / pretax.value, _rec(income_tax=tax, pretax_income=pretax)


def _payout_ratio(calc: Calculator, slot: Slot) -> Result:
    ni = calc.flow("net_income", slot)
    try:
        div = calc.flow("dividends_paid", slot)
    except Unavailable as e:
        raise Unavailable(f"未披露 Dividends Paid（{slot.label()}），可能不分红") from e
    if ni.value <= 0:
        raise Unavailable("Net Income ≤ 0，Payout Ratio 无意义")
    return div.value / ni.value, _rec(dividends_paid=div, net_income=ni)


def _debt_to_ebitda(calc: Calculator, slot: Slot) -> Result:
    debt, debt_in = _total_debt(calc, slot)
    eb, eb_in = _ebitda(calc, slot)
    if eb <= 0:
        raise Unavailable("EBITDA ≤ 0，比率无意义")
    return debt / eb, {"total_debt": {"value": debt, **debt_in}, "ebitda": {"value": eb, **eb_in}}


def _shareholder_return_coverage(calc: Calculator, slot: Slot) -> Result:
    fcf, fcf_in = _fcf(calc, slot)
    parts: dict[str, Any] = {}
    total = 0.0
    for cid in ("dividends_paid", "share_repurchases"):
        try:
            v = calc.flow(cid, slot)
        except Unavailable:
            parts[cid] = {"value": None, "note": f"未披露 {calc._name(cid)}，按 0 计"}
            continue
        total += v.value
        parts[cid] = {"value": v.value, "period_end": v.period.end.isoformat(), **v.inputs()}
    if total <= 0:
        raise Unavailable("Dividends Paid + Share Repurchases 为 0，比率无意义")
    return fcf / total, {"free_cash_flow": {"value": fcf, **fcf_in}, **parts}


RATIOS: dict[str, Callable[[Calculator, Slot], Result]] = {
    "shareholder_return_coverage": _shareholder_return_coverage,
    "capex_to_revenue": _ratio("capex", "revenue", den_positive=True),
    "rd_to_revenue": _ratio("research_and_development", "revenue", den_positive=True),
    "effective_tax_rate": _effective_tax_rate,
    "payout_ratio": _payout_ratio,
    "debt_to_ebitda": _debt_to_ebitda,
    "revenue_yoy": _growth("revenue"),
    "gross_profit_yoy": _growth("gross_profit"),
    "operating_income_yoy": _growth("operating_income"),
    "revenue_cagr_3y": _growth("revenue", years=3),
    "revenue_cagr_5y": _growth("revenue", years=5),
    "eps_cagr_3y": _growth("eps_diluted", years=3),
    "gross_margin": _ratio("gross_profit", "revenue", den_positive=True),
    "operating_margin": _ratio("operating_income", "revenue", den_positive=True),
    "net_margin": _ratio("net_income", "revenue", den_positive=True),
    "roe": _roe,
    "roic": _roic,
    "asset_turnover": _asset_turnover,
    "equity_multiplier": _equity_multiplier,
    "ocf_to_net_income": _ocf_to_ni,
    "fcf_margin": _ratio("free_cash_flow", "revenue", den_positive=True),
    "dso": _days("accounts_receivable", "revenue"),
    "dio": _days("inventory", "cost_of_revenue"),
    "dpo": _days("accounts_payable", "cost_of_revenue"),
    "net_debt_to_ebitda": _net_debt_to_ebitda,
    "current_ratio": _end_ratio("current_assets", "current_liabilities"),
    "interest_coverage": _interest_coverage,
    "ebitda_to_interest": _ebitda_to_interest,
    "fcf_to_debt": _fcf_to_debt,
    "debt_to_assets": _end_ratio("total_liabilities", "total_assets"),
    "goodwill_to_assets": _end_ratio("goodwill", "total_assets"),
    "diluted_shares_change": _shares_change,
    "sbc_to_revenue": _ratio("sbc", "revenue", den_positive=True),
    "accounts_receivable_yoy": _balance_growth("accounts_receivable"),
    "inventory_yoy": _balance_growth("inventory"),
}


# ---------------------------------------------------------------- 批量计算

def _slots(std: Standardized) -> dict[str, list[tuple[Slot, Period]]]:
    out: dict[str, list[tuple[Slot, Period]]] = {"FY": [], "Q": [], "TTM": []}
    for y in std.calendar:
        p = std.fy_period(y.label)
        if p:
            out["FY"].append((Slot("FY", y.label, "FY"), p))
        for k in (1, 2, 3, 4):
            q = std.quarter_period(y.label, k)
            if q:
                out["Q"].append((Slot("Q", y.label, f"Q{k}"), q))
                out["TTM"].append((Slot("TTM", y.label, f"Q{k}"), Period("TTM", y.label, f"Q{k}", None, q.end)))
    return out


def compute_all(std: Standardized, *, unsupported_reason: str | None = None) -> list[MetricResult]:
    calc = Calculator(std)
    defs = load_metric_defs()
    slots = _slots(std)
    results: list[MetricResult] = []
    for mid, d in defs.items():
        fn = RATIOS.get(mid)
        if fn is None:
            fn = (lambda m: (lambda c, s: item(c, m, s)))(mid)
        for ptype in d["periods"]:
            for slot, period in slots.get(ptype, []):
                value, reason, inputs = None, None, None
                if unsupported_reason and d["category"] != "line_item":
                    reason = unsupported_reason
                else:
                    try:
                        value, inputs = fn(calc, slot)
                    except Unavailable as e:
                        reason = e.reason
                results.append(MetricResult(
                    metric_id=mid, slot=slot, period_start=period.start, period_end=period.end,
                    calendar_period=period.calendar_period, value=value, unavailable_reason=reason,
                    inputs=inputs, unit=d["unit"], share_basis=d.get("share_basis"),
                    formula_version=str(d["formula_version"]),
                ))
    return results
