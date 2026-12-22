"""阶段 8：数据复核（SPEC 5.4；用户 2026-12-08 批准）。全部是确定性规则，不调用 LLM（原则 1、3）。

1. 交叉核对：界面显示的 XBRL 数值（metric_values）与 FMP 同一期间比较（FMP 只用于复核，不作为最终值）。
   相差超过容差时，先换口径重算（重述前数值、基本 / 稀释、含不含 NCI、Total Debt 是否含租赁、Capex 是否含无形资产、
   毛利是否自算）。换口径能对上 → “口径不同”并写明原因；都对不上 → “需要核对”，列出可能原因。
   期间按期末日期对齐（±match_days 天），所以财年标签不同（如 FMP 把 6 月财年记为不同年份）不影响比较；TTM 不比较。
2. 股价：Alpha Vantage 月度序列里的实际收盘价，与 FMP 同一交易日的未复权收盘价比较。
3. 内部勾稽：资产负债表恒等式、四季合计 = 全年、毛利 = 营收 − 营业成本、EPS × 稀释股数 ≈ 净利润、
   分部营收合计 = 合并营收、债券清单 / 到期表本金 vs XBRL 总债务。
4. 新鲜度（每次打开页面现算，不入库）：股价、国债收益率、Damodaran、QFR 的数据日期。

结果整体替换写入 source_checks；run_key = 复核时最新申报的 accession number（每份新申报只复核一次）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import load_yaml_config
from app.data_sources.base import DataUnavailable
from app.data_sources.fmp import FmpNotCovered, FmpProvider
from app.data_sources.fmp import fmp as default_fmp
from app.models import BenchmarkDataset, Bond, Company, Filing, MetricValue, Segment, SourceCheck
from app.pipeline.load import load_facts, load_report_dates
from app.pipeline.standardize import Period, Standardized, StdValue, standardize

STATUS_LABEL = {"ok": "一致", "basis": "口径不同", "mismatch": "需要核对", "not_covered": "不覆盖",
                "unavailable": "暂无"}
SOURCE_LABEL = {"sec_xbrl": "SEC XBRL", "fmp": "FMP", "alphavantage": "Alpha Vantage"}


def fmp_provider() -> FmpProvider:
    """测试里 monkeypatch，避免联网。"""
    return default_fmp


def cfg() -> dict[str, Any]:
    th = load_yaml_config("thresholds")
    out = dict(th.get("source_checks") or {})
    out.setdefault("tolerance", (th.get("red_flags") or {}).get("source_check_tolerance", 0.02))
    out["freshness"] = th.get("freshness") or {}
    return out


# ---------------------------------------------------------------- 对照表

@dataclass(frozen=True)
class FmpField:
    statement: str
    field: str
    sign: float = 1.0
    kind: str = "flow"          # flow | instant | per_share | shares


FMP_FIELDS: dict[str, FmpField] = {
    "revenue": FmpField("income-statement", "revenue"),
    "gross_profit": FmpField("income-statement", "grossProfit"),
    "operating_income": FmpField("income-statement", "operatingIncome"),
    "net_income": FmpField("income-statement", "netIncome"),
    "eps_diluted": FmpField("income-statement", "epsDiluted", kind="per_share"),
    "diluted_shares": FmpField("income-statement", "weightedAverageShsOutDil", kind="shares"),
    "operating_cash_flow": FmpField("cash-flow-statement", "operatingCashFlow"),
    "capex": FmpField("cash-flow-statement", "capitalExpenditure", sign=-1.0),
    "free_cash_flow": FmpField("cash-flow-statement", "freeCashFlow"),
    "total_assets": FmpField("balance-sheet-statement", "totalAssets", kind="instant"),
    "total_liabilities": FmpField("balance-sheet-statement", "totalLiabilities", kind="instant"),
    "equity": FmpField("balance-sheet-statement", "totalStockholdersEquity", kind="instant"),
    "total_debt": FmpField("balance-sheet-statement", "totalDebt", kind="instant"),
    "ebitda": FmpField("income-statement", "ebitda"),
    "net_debt": FmpField("balance-sheet-statement", "netDebt", kind="instant"),
    "research_and_development": FmpField("income-statement", "researchAndDevelopmentExpenses"),
    "interest_expense": FmpField("income-statement", "interestExpense"),
    "dividends_paid": FmpField("cash-flow-statement", "commonDividendsPaid", sign=-1.0),
    "share_repurchases": FmpField("cash-flow-statement", "commonStockRepurchased", sign=-1.0),
    "current_assets": FmpField("balance-sheet-statement", "totalCurrentAssets", kind="instant"),
    "current_liabilities": FmpField("balance-sheet-statement", "totalCurrentLiabilities", kind="instant"),
    "cash_and_short_term_investments": FmpField("balance-sheet-statement", "cashAndShortTermInvestments",
                                                kind="instant"),
}
# 不进 metric_values、只在标准化结果里的科目（指标的输入）：从 Standardized 取 SEC 值
CONCEPT_FIELDS: dict[str, FmpField] = {
    "cost_of_revenue": FmpField("income-statement", "costOfRevenue"),
    "pretax_income": FmpField("income-statement", "incomeBeforeTax"),
    "income_tax": FmpField("income-statement", "incomeTaxExpense"),
    "depreciation_amortization": FmpField("cash-flow-statement", "depreciationAndAmortization"),
    "sbc": FmpField("cash-flow-statement", "stockBasedCompensation"),
    "accounts_receivable": FmpField("balance-sheet-statement", "accountsReceivables", kind="instant"),
    "inventory": FmpField("balance-sheet-statement", "inventory", kind="instant"),
    "accounts_payable": FmpField("balance-sheet-statement", "accountPayables", kind="instant"),
}
ALL_FIELDS: dict[str, FmpField] = {**FMP_FIELDS, **CONCEPT_FIELDS}
CHECKED_METRICS = tuple(FMP_FIELDS)

QUARTER_SUM_CONCEPTS = ("revenue", "operating_income", "net_income")


@dataclass
class Check:
    check_type: str
    check_id: str
    status: str
    primary_source: str = "sec_xbrl"
    primary_value: float | None = None
    compare_source: str | None = None
    compare_value: float | None = None
    diff: float | None = None
    diff_kind: str | None = None
    tolerance: float | None = None
    period_type: str | None = None
    fiscal_year: int | None = None
    fiscal_period: str | None = None
    period_end: date | None = None
    unit: str | None = None
    reason: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def _rel(base: float, other: float) -> float | None:
    if base == 0:
        return None if other != 0 else 0.0
    return other / base - 1


def _close(a: float | None, b: float | None, tol: float, *, absolute: bool = False) -> bool:
    if a is None or b is None:
        return False
    if absolute:
        return abs(a - b) <= tol + 1e-9
    r = _rel(a, b)
    return r is not None and abs(r) <= tol + 1e-12


def fmt_amount(v: float | None, unit: str | None) -> str:
    if v is None:
        return "—"
    if unit == "USD":
        return f"${v / 1e6:,.0f}M"
    if unit == "shares":
        return f"{v / 1e6:,.0f}M 股"
    if unit == "USD/shares":
        return f"${v:,.2f}"
    return f"{v:,.4g}"


# ---------------------------------------------------------------- 标准化结果的取值

def _std_period(std: Standardized, kind: str, fy: int | None, fp: str | None, period_type: str) -> Period | None:
    if fy is None:
        return None
    if kind == "instant":
        return std.instant_period(fy, fp or "FY")
    if period_type == "FY":
        return std.fy_period(fy)
    if fp and fp.startswith("Q"):
        return std.quarter_period(fy, int(fp[1]))
    return None


def _sv(std: Standardized, concept: str, p: Period | None) -> StdValue | None:
    return std.get(concept, p) if p is not None else None


def _v(std: Standardized, concept: str, p: Period | None) -> float | None:
    s = _sv(std, concept, p)
    return s.value if s is not None else None


# ---------------------------------------------------------------- 1. 交叉核对（XBRL vs FMP）

def _match(rows: list[dict[str, Any]], end: date, days: int) -> dict[str, Any] | None:
    best = None
    for r in rows:
        try:
            d = date.fromisoformat(str(r.get("date"))[:10])
        except ValueError:
            continue
        gap = abs((d - end).days)
        if gap <= days and (best is None or gap < best[0]):
            best = (gap, r)
    return best[1] if best else None


def _num(r: dict[str, Any] | None, key: str) -> float | None:
    if r is None:
        return None
    v = r.get(key)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _alternatives(mid: str, row: Any, std: Standardized, p: Period | None,
                  fr: dict[str, dict[str, Any] | None], ours: float, theirs: float) -> list[tuple[str, float | None, float | None]]:
    """换口径的候选：(原因, 我方换口径后的值, FMP 换口径后的值)。任一组相差在容差内即判“口径不同”。"""
    inc, bal, cf = fr.get("income-statement"), fr.get("balance-sheet-statement"), fr.get("cash-flow-statement")
    unit = row.unit
    out: list[tuple[str, float | None, float | None]] = []
    inputs = row.inputs or {}
    for pv in inputs.get("prior_values") or []:
        out.append((f"FMP 用的是重述前数值 {fmt_amount(pv, unit)}；SEC 最新申报已重述为 {fmt_amount(ours, unit)}",
                    pv, theirs))
    if mid == "eps_diluted":
        out.append(("FMP 的数值与基本 EPS（EarningsPerShareBasic）一致", _v(std, "eps_basic", p), theirs))
    elif mid == "diluted_shares":
        out.append(("FMP 的数值与基本加权股数一致", _v(std, "basic_shares", p), theirs))
    if mid in ("eps_diluted", "diluted_shares") and ours and theirs:
        # 拆股：SEC 旧申报是拆股前口径，FMP 按拆股追溯调整。比值接近整数拆股倍数即判口径不同
        ratio = theirs / ours if mid == "diluted_shares" else ours / theirs
        k = round(ratio)
        if 2 <= k <= 50:
            adj = ours * k if mid == "diluted_shares" else ours / k
            out.append((f"FMP 按拆股追溯调整（约 {k}:1）；SEC 该期申报为拆股前数值", adj, theirs))
    elif mid == "net_income":
        out.append(("FMP 含少数股东损益（ProfitLoss）", _v(std, "profit_loss", p), theirs))
    elif mid == "equity":
        out.append(("FMP 含少数股东权益（NCI）", _v(std, "equity_incl_nci", p), theirs))
    elif mid == "total_liabilities":
        mi = _v(std, "minority_interest", p)
        out.append(("FMP 把少数股东权益计入负债", ours + mi if mi else None, theirs))
    elif mid == "total_debt":
        lease = _num(bal, "capitalLeaseObligations")
        st, lt = _num(bal, "shortTermDebt"), _num(bal, "longTermDebt")
        if lease:
            out.append((f"FMP Total Debt 含租赁负债 {fmt_amount(lease, 'USD')}；SEC 口径不含租赁",
                        ours, theirs - lease))
        if st is not None and lt is not None:
            out.append(("FMP Total Debt 含租赁负债；短期 + 长期借款合计一致", ours, st + lt))
    elif mid == "capex":
        intang = _v(std, "intangibles_purchases", p)
        if intang:
            out.append((f"FMP Capex 含购买无形资产 {fmt_amount(intang, 'USD')}", ours + intang, theirs))
        ppe = _num(cf, "investmentsInPropertyPlantAndEquipment")
        if ppe is not None:
            out.append(("FMP 的 PP&E 投资一致（Capex 字段口径更宽）", ours, -ppe))
    elif mid == "free_cash_flow":
        intang = _v(std, "intangibles_purchases", p)
        if intang:
            out.append(("FMP 的 Capex 含购买无形资产", ours - intang, theirs))
    elif mid == "gross_profit":
        rev, cogs = _v(std, "revenue", p), _v(std, "cost_of_revenue", p)
        if rev is not None and cogs is not None:
            out.append(("FMP 用 Revenue − Cost of Revenue 计算", rev - cogs, theirs))
        frev, fcogs = _num(inc, "revenue"), _num(inc, "costOfRevenue")
        if frev is not None and fcogs is not None:
            out.append(("FMP 自算毛利（Revenue − Cost of Revenue）口径与公司申报不同", ours, frev - fcogs))
    elif mid == "ebitda":
        oi, da = _num(inc, "operatingIncome"), _num(inc, "depreciationAndAmortization")
        if oi is not None and da is not None:
            out.append(("FMP EBITDA 用 EBIT（含营业外收益）+ D&A；本 App 用 Operating Income + D&A", ours, oi + da))
    elif mid == "net_debt":
        st, lt, cash = _num(bal, "shortTermDebt"), _num(bal, "longTermDebt"), _num(bal, "cashAndShortTermInvestments")
        if st is not None and lt is not None and cash is not None:
            out.append(("FMP Net Debt 含租赁负债、只扣现金；按借款 − 现金及短期投资计算一致", ours, st + lt - cash))
    elif mid == "accounts_receivable":
        nr = _num(bal, "netReceivables")
        if nr is not None:
            out.append(("FMP 的 Net Receivables（含其他应收）一致", ours, nr))
    elif mid == "dividends_paid":
        nd = _num(cf, "netDividendsPaid")
        if nd is not None:
            out.append(("FMP 的总股利（含优先股）一致", ours, -nd))
    return out


def _possible_reasons(mid: str, row: Any) -> list[str]:
    inputs = row.inputs or {}
    out = []
    if inputs.get("restated"):
        out.append("SEC 数值经过重述")
    method = inputs.get("method")
    if method in ("fy_minus_q123", "fy_minus_9m"):
        out.append("SEC 的 Q4 由全年减前三季推算")
    elif method in ("ytd_diff", "ytd_minus_quarters"):
        out.append("SEC 单季由累计值差分得出")
    elif method == "sum_of_tags":
        tags = "、".join(t.split(":")[-1] for t in inputs.get("tags") or [])
        out.append(f"SEC 值由附注标签相加（{tags}），公司报表行可能用了自定义标签、口径更宽")
    if mid == "ebitda":
        out.append("D&A 口径不同（见 Depreciation & Amortization 的核对）")
    if mid == "revenue":
        out.append("营收标签不同（如总额 / 净额、是否含消费税）")
    if mid in ("operating_income", "net_income"):
        out.append("FMP 可能做了分类调整（如其他收入 / 一次性项目）")
    if mid == "total_liabilities" and not inputs.get("tags"):
        out.append("公司未直接申报 Total Liabilities")
    out.append("FMP 数据可能有误，请对照 SEC 原始申报")
    return out


def cross_source_checks(session: Session, company: Company, std: Standardized, provider: FmpProvider,
                        c: dict[str, Any], *, force: bool = False) -> list[Check]:
    ticker = (company.ticker or "").upper()
    data: dict[tuple[str, str], list[dict[str, Any]]] = {}
    urls: dict[str, str] = {}
    try:
        for st in ("income-statement", "balance-sheet-statement", "cash-flow-statement"):
            for period in ("annual", "quarter"):
                resp = provider.statement(st, ticker, period, force=force)
                data[(st, period)] = resp.rows
                urls[f"{st}:{period}"] = resp.url
    except FmpNotCovered as e:
        return [Check("cross_source", "_coverage", "not_covered", compare_source="fmp", reason=e.reason)]
    except DataUnavailable as e:
        return [Check("cross_source", "_coverage", "unavailable", compare_source="fmp", reason=e.reason)]

    tol, eps_tol, days = float(c["tolerance"]), float(c.get("eps_abs_tolerance", 0.01)), int(c.get("match_days", 7))
    ours_all = _our_values(session, company, std)
    out: list[Check] = []
    for mid, ff in ALL_FIELDS.items():
        for period in ("annual", "quarter"):
            want = "FY" if period == "annual" else ("QI" if ff.kind == "instant" else "Q")
            fmp_rows = data[(ff.statement, period)]
            ours_rows = [r for r in ours_all.get(mid, []) if r.period_type == want]
            if not fmp_rows or not ours_rows:
                continue
            for fr_row in fmp_rows:
                try:
                    fend = date.fromisoformat(str(fr_row.get("date"))[:10])
                except ValueError:
                    continue
                cands = [r for r in ours_rows if abs((r.period_end - fend).days) <= days]
                if not cands:
                    continue
                r = min(cands, key=lambda x: abs((x.period_end - fend).days))
                ptype = "FY" if period == "annual" else "Q"
                if r.value is None and ptype == "Q":
                    continue   # 单季没有该值（如 EPS / 股数的 Q4 不能由全年减出），不算一次核对
                ck = Check("cross_source", mid, "unavailable", compare_source="fmp", period_type=ptype,
                           fiscal_year=r.fiscal_year, fiscal_period="FY" if ptype == "FY" else r.fiscal_period,
                           period_end=r.period_end, unit=r.unit,
                           details={"fmp_date": fr_row.get("date"), "fmp_fiscal_year": fr_row.get("fiscalYear"),
                                    "fmp_period": fr_row.get("period"), "fmp_field": ff.field,
                                    "fmp_url": urls.get(f"{ff.statement}:{period}"),
                                    "xbrl_inputs": r.inputs})
                theirs = _num(fr_row, ff.field)
                ck.primary_value, ck.compare_value = r.value, theirs * ff.sign if theirs is not None else None
                absolute = ff.kind == "per_share"
                ck.diff_kind, ck.tolerance = ("abs", eps_tol) if absolute else ("pct", tol)
                if r.value is None:
                    ck.reason = f"SEC 暂无：{r.unavailable_reason or '未计算'}"
                    out.append(ck)
                    continue
                if ck.compare_value is None:
                    if mid in CONCEPT_FIELDS:
                        continue   # 输入科目 FMP 没有对应字段：不记一条
                    ck.reason = f"FMP 没有 {ff.field}"
                    out.append(ck)
                    continue
                ck.diff = ck.compare_value - r.value if absolute else _rel(r.value, ck.compare_value)
                if _close(r.value, ck.compare_value, ck.tolerance, absolute=absolute):
                    ck.status = "ok"
                else:
                    fr = {st: _match(data[(st, period)], fend, days)
                          for st in ("income-statement", "balance-sheet-statement", "cash-flow-statement")}
                    p = _std_period(std, ff.kind, r.fiscal_year, r.fiscal_period,
                                    "FY" if ptype == "FY" else "Q")
                    hit = next((alt for alt in _alternatives(mid, r, std, p, fr, r.value, ck.compare_value)
                                if _close(alt[1], alt[2], ck.tolerance, absolute=absolute)), None)
                    if hit:
                        ck.status, ck.reason = "basis", hit[0]
                        ck.details["alternative"] = {"xbrl": hit[1], "fmp": hit[2]}
                    else:
                        ck.status = "mismatch"
                        ck.reason = "；".join(_possible_reasons(mid, r))
                out.append(ck)
    return out


@dataclass(frozen=True)
class _Ours:
    """一条 SEC 数值（来自 metric_values 或标准化结果），统一成同一种形状。
    period_type：FY（全年 / 财年末时点）| Q（单季）| QI（季末时点，不含财年末）"""
    metric_id: str
    period_type: str
    fiscal_year: int | None
    fiscal_period: str | None
    period_end: date
    value: float | None
    unit: str | None
    inputs: dict[str, Any] | None
    unavailable_reason: str | None = None


def _our_values(session: Session, company: Company, std: Standardized) -> dict[str, list[_Ours]]:
    out: dict[str, list[_Ours]] = {}
    for r in session.scalars(select(MetricValue).where(
            MetricValue.company_id == company.id, MetricValue.metric_id.in_(CHECKED_METRICS))):
        kind = FMP_FIELDS[r.metric_id].kind
        if r.period_type == "FY":
            pt = "FY"
        elif r.period_type == "Q" and kind != "instant":
            pt = "Q"
        elif r.period_type == "TTM" and kind == "instant" and r.fiscal_period in ("Q1", "Q2", "Q3"):
            pt = "QI"     # 时点科目的季度值用 TTM 行（同一期末的资产负债表数值）
        else:
            continue
        out.setdefault(r.metric_id, []).append(_Ours(r.metric_id, pt, r.fiscal_year, r.fiscal_period, r.period_end,
                                                     r.value, r.unit, r.inputs, r.unavailable_reason))
    from app.pipeline.standardize import load_concepts
    concepts = load_concepts()
    for cid in CONCEPT_FIELDS:
        for p, v in (std.values.get(cid) or {}).items():
            if p.period_type == "I":
                pt = "FY" if p.fiscal_period == "FY" else "QI"
            elif p.period_type in ("FY", "Q"):
                pt = p.period_type
            else:
                continue
            out.setdefault(cid, []).append(_Ours(cid, pt, p.fiscal_year, p.fiscal_period, p.end, v.value,
                                                 concepts[cid].unit if cid in concepts else "USD", v.inputs()))
    return out


# ---------------------------------------------------------------- 2. 股价（Alpha Vantage vs FMP）

def price_checks(company: Company, provider: FmpProvider, c: dict[str, Any], today: date,
                 *, force: bool = False) -> list[Check]:
    from app.analysis.valuation import price_provider

    ticker = (company.ticker or "").upper()
    try:
        series = price_provider().monthly(ticker)
    except DataUnavailable as e:
        return [Check("price", "close", "unavailable", primary_source="alphavantage", compare_source="fmp",
                      reason=f"Alpha Vantage 暂无：{e.reason}")]
    bars = series.bars[-2:]
    if not bars:
        return []
    try:
        resp = provider.daily_prices(ticker, bars[0].day - timedelta(days=7), max(today, bars[-1].day), force=force)
    except FmpNotCovered as e:
        return [Check("price", "close", "not_covered", primary_source="alphavantage", compare_source="fmp",
                      reason=e.reason)]
    except DataUnavailable as e:
        return [Check("price", "close", "unavailable", primary_source="alphavantage", compare_source="fmp",
                      reason=e.reason)]
    by_day = {str(r.get("date"))[:10]: r for r in resp.rows}
    tol = float(c.get("price_tolerance", c["tolerance"]))
    out = []
    for b in bars:
        r = by_day.get(b.day.isoformat())
        ck = Check("price", "close", "unavailable", primary_source="alphavantage", primary_value=b.close,
                   compare_source="fmp", period_type="D", period_end=b.day, unit="USD/shares", diff_kind="pct",
                   tolerance=tol, details={"av_url": series.url, "fmp_url": resp.url,
                                           "note": "比较实际收盘价（未复权）"})
        fv = _num(r, "close")
        if fv is None:
            ck.reason = f"FMP 没有 {b.day.isoformat()} 的收盘价"
        else:
            ck.compare_value, ck.diff = fv, _rel(b.close, fv)
            ck.status = "ok" if _close(b.close, fv, tol) else "mismatch"
            if ck.status == "mismatch":
                ck.reason = "拆股前后口径不同或数据源错误；请对照交易所收盘价"
        out.append(ck)
    return out


# ---------------------------------------------------------------- 3. 内部勾稽

def _fy_labels(std: Standardized, n: int) -> list[int]:
    return [y.label for y in std.calendar if not y.in_progress][-n:]


def _accs(*vals: StdValue | None) -> list[str]:
    out: list[str] = []
    for v in vals:
        for a in (v.accessions if v else ()):
            if a not in out:
                out.append(a)
    return out


def internal_checks(session: Session, company: Company, std: Standardized, c: dict[str, Any]) -> list[Check]:
    tol = float(c.get("internal_tolerance", 0.001))
    eps_tol = float(c.get("eps_abs_tolerance", 0.01))
    out: list[Check] = []
    labels = _fy_labels(std, int(c.get("fy_years", 5)))
    for fy in labels:
        pi, pf = std.instant_period(fy, "FY"), std.fy_period(fy)
        base = {"period_type": "FY", "fiscal_year": fy, "fiscal_period": "FY"}

        # 资产负债表恒等式：Assets = Liabilities + Equity（含 NCI）
        a, l_ = _sv(std, "total_assets", pi), _sv(std, "total_liabilities", pi)
        e_nci, e, mi = _sv(std, "equity_incl_nci", pi), _sv(std, "equity", pi), _sv(std, "minority_interest", pi)
        lae = _sv(std, "liabilities_and_equity", pi)
        if a is not None:
            ck = Check("internal", "balance_sheet", "unavailable", primary_value=a.value, period_end=a.period.end,
                       unit="USD", diff_kind="pct", tolerance=tol, **base)
            if l_ is not None and (e_nci is not None or e is not None):
                eq = e_nci.value if e_nci is not None else e.value + (mi.value if mi else 0.0)
                ck.compare_value = l_.value + eq
                ck.details = {"formula": "Assets = Liabilities + Equity（含 NCI）", "assets": a.value,
                              "liabilities": l_.value, "equity_incl_nci": eq,
                              "accessions": _accs(a, l_, e_nci or e, mi)}
                if e_nci is None and mi is None:
                    ck.details["note"] = "公司未申报 NCI，按 0 计"
            elif lae is not None:
                ck.compare_value = lae.value
                ck.details = {"formula": "Assets = Liabilities & Equity 合计（公司未申报 Total Liabilities）",
                              "assets": a.value, "liabilities_and_equity": lae.value, "accessions": _accs(a, lae)}
            else:
                ck.reason = "缺 Total Liabilities 和 Liabilities & Equity"
            if ck.compare_value is not None:
                ck.diff = _rel(a.value, ck.compare_value)
                ck.status = "ok" if _close(a.value, ck.compare_value, tol) else "mismatch"
                if ck.status == "mismatch":
                    ck.reason = "可能有未申报的权益分项（如可赎回少数股东权益、夹层权益）"
            out.append(ck)

        # 四季合计 = 全年
        for concept in QUARTER_SUM_CONCEPTS:
            fyv = _sv(std, concept, pf)
            qs = [_sv(std, concept, std.quarter_period(fy, k)) for k in (1, 2, 3, 4)]
            if fyv is None or any(q is None for q in qs):
                continue
            if qs[3].method == "fy_minus_q123":
                continue   # Q4 由全年减前三季得出，合计必然相等，不算一次核对
            total = sum(q.value for q in qs)
            ck = Check("internal", f"quarter_sum:{concept}", "ok", primary_value=fyv.value, compare_value=total,
                       period_end=fyv.period.end, unit="USD", diff_kind="pct", tolerance=tol,
                       diff=_rel(fyv.value, total), **base,
                       details={"formula": "Q1 + Q2 + Q3 + Q4 = FY", "quarters": [q.value for q in qs],
                                "methods": [q.method for q in qs], "accessions": _accs(fyv, *qs)})
            note = next((q.note for q in qs if q.note), None)
            if not _close(fyv.value, total, tol):
                ck.status, ck.reason = ("basis", note) if note else ("mismatch", "季度值来自不同申报，可能有未重述的季度")
            out.append(ck)

        # 毛利 = 营收 − 营业成本（只在公司直接申报 Gross Profit 时核对）
        gp, rev, cogs = _sv(std, "gross_profit", pf), _sv(std, "revenue", pf), _sv(std, "cost_of_revenue", pf)
        if gp is not None and rev is not None and cogs is not None and gp.method == "reported":
            calc = rev.value - cogs.value
            ck = Check("internal", "gross_profit_calc", "ok", primary_value=gp.value, compare_value=calc,
                       period_end=gp.period.end, unit="USD", diff_kind="pct", tolerance=tol, diff=_rel(gp.value, calc),
                       **base, details={"formula": "Gross Profit = Revenue − Cost of Revenue", "revenue": rev.value,
                                        "cost_of_revenue": cogs.value, "cost_tag": cogs.tags,
                                        "accessions": _accs(gp, rev, cogs)})
            if not _close(gp.value, calc, tol):
                ck.status = "mismatch"
                ck.reason = "营业成本标签可能不含全部成本（如折旧摊销单列）"
            out.append(ck)

        # EPS × 稀释股数 ≈ 净利润：比较 净利润 / 稀释股数 与申报的稀释 EPS（绝对容差）
        eps, ni, sh = _sv(std, "eps_diluted", pf), _sv(std, "net_income", pf), _sv(std, "diluted_shares", pf)
        if eps is not None and ni is not None and sh is not None and sh.value:
            implied = ni.value / sh.value
            ck = Check("internal", "eps_calc", "ok", primary_value=eps.value, compare_value=implied,
                       period_end=eps.period.end, unit="USD/shares", diff_kind="abs", tolerance=eps_tol,
                       diff=implied - eps.value, **base,
                       details={"formula": "Net Income / Diluted Shares ≈ Diluted EPS", "net_income": ni.value,
                                "diluted_shares": sh.value, "accessions": _accs(eps, ni, sh)})
            if not _close(eps.value, implied, eps_tol, absolute=True):
                common = _v(std, "net_income_to_common_diluted", pf)
                if common is not None and _close(eps.value, common / sh.value, eps_tol, absolute=True):
                    ck.status = "basis"
                    ck.reason = "按归属普通股股东净利润计算一致（优先股股利 / 两类股法）"
                    ck.details["net_income_to_common"] = common
                else:
                    ck.status = "mismatch"
                    ck.reason = "可能：优先股股利、两类股法、稀释分子加回可交换单位损益、非持续经营损益"
            out.append(ck)

    out += _segment_checks(session, company, std, c)
    out += _debt_checks(session, company, c)
    return out


def _latest_10k(session: Session, company: Company) -> Filing | None:
    return session.scalars(select(Filing).where(Filing.company_id == company.id, Filing.form.in_(("10-K", "10-K/A")))
                           .order_by(Filing.filing_date.desc()).limit(1)).first()


def _segment_checks(session: Session, company: Company, std: Standardized, c: dict[str, Any]) -> list[Check]:
    f = _latest_10k(session, company)
    if f is None:
        return []
    segs = list(session.scalars(select(Segment).where(Segment.filing_id == f.id, Segment.role == "primary")))
    if len(segs) < 2:
        return []
    ends = sorted({k for s in segs for k in ((s.values or {}).get("revenue") or {})}, reverse=True)
    if not ends:
        return []
    end = ends[0]
    vals = [((s.values or {}).get("revenue") or {}).get(end, {}).get("value") for s in segs]
    if any(v is None for v in vals):
        return []
    total = sum(vals)
    p = next((std.fy_period(y.label) for y in std.calendar if not y.in_progress and y.end.isoformat() == end), None)
    rev = _sv(std, "revenue", p)
    if rev is None:
        return []
    tol = float(c.get("segment_tolerance", 0.005))
    ck = Check("internal", "segment_sum", "ok", primary_value=rev.value, compare_value=total, period_type="FY",
               fiscal_year=p.fiscal_year, fiscal_period="FY", period_end=p.end, unit="USD", diff_kind="pct",
               tolerance=tol, diff=_rel(rev.value, total),
               details={"formula": "分部营收合计 = 合并营收", "segments": {s.name: v for s, v in zip(segs, vals)},
                        "segment_source": sorted({s.source for s in segs}), "accession": f.accession_number,
                        "accessions": _accs(rev)})
    if not _close(rev.value, total, tol):
        ck.status = "mismatch"
        ck.reason = "差额可能是 Corporate / 分部间抵消 / 未列示的其他分部"
    return [ck]


DISCOUNT_TAGS = ("DebtInstrumentUnamortizedDiscountPremiumAndDebtIssuanceCostsNet",
                 "DebtInstrumentUnamortizedDiscountPremiumNet", "DebtInstrumentUnamortizedDiscount")


def _instant_tag(session: Session, company: Company, tags: tuple[str, ...], end: date) -> tuple[str, float] | None:
    """原始 XBRL 时点值（最新申报）。只用于勾稽时解释差额。"""
    from app.models import XbrlFact

    for tag in tags:
        v = session.scalar(select(XbrlFact.value).where(
            XbrlFact.company_id == company.id, XbrlFact.tag == tag, XbrlFact.unit == "USD",
            XbrlFact.period_start.is_(None), XbrlFact.period_end == end).order_by(XbrlFact.filed.desc()).limit(1))
        if v is not None:
            return tag, float(v)
    return None


def _debt_checks(session: Session, company: Company, c: dict[str, Any]) -> list[Check]:
    f = _latest_10k(session, company)
    if f is None:
        return []
    bonds = [b for b in session.scalars(select(Bond).where(Bond.company_id == company.id, Bond.filing_id == f.id))
             if b.source not in ("none", "llm")]
    if not bonds:
        return []
    rec = (bonds[0].details or {}).get("reconciliation") or {}
    tol = float(c.get("debt_tolerance", 0.05))
    out = []
    lt = rec.get("list_total")
    as_of = (bonds[0].details or {}).get("as_of")
    end = date.fromisoformat(as_of) if as_of else f.report_date
    base = {"period_type": "FY", "fiscal_year": f.fiscal_year, "fiscal_period": "FY", "period_end": end,
            "unit": "USD", "diff_kind": "pct", "tolerance": tol}
    td = session.scalars(select(MetricValue).where(
        MetricValue.company_id == company.id, MetricValue.metric_id == "total_debt", MetricValue.period_type == "FY",
        MetricValue.period_end == end)).first()
    xt = td.value if td is not None else None
    if lt and xt:
        ck = Check("internal", "debt_list", "ok", primary_value=xt, compare_value=lt, diff=_rel(xt, lt), **base,
                   details={"formula": "债券清单本金合计（面值）≈ XBRL Total Debt（账面值）", "rows": len(bonds),
                            "list_source": bonds[0].source, "table_total": rec.get("table_total"),
                            "accession": f.accession_number})
        if not _close(xt, lt, tol):
            disc = _instant_tag(session, company, DISCOUNT_TAGS, end)
            if disc is not None and _close(xt, lt - disc[1], tol):
                ck.status = "basis"
                ck.reason = f"清单为面值；扣除未摊销折价及发行费用 {fmt_amount(disc[1], 'USD')} 后与账面总债务一致"
                ck.details["discount"] = {"tag": disc[0], "value": disc[1]}
            else:
                ck.status = "mismatch"
                parts = ["清单为面值、Total Debt 为账面值"]
                if disc is not None:
                    rest = lt - disc[1] - xt
                    parts.append(f"已申报未摊销折价及发行费用 {fmt_amount(disc[1], 'USD')}，"
                                 f"其余 {fmt_amount(rest, 'USD')} 未解释（可能是债务置换溢价、对冲公允价值调整等）")
                    ck.details["discount"] = {"tag": disc[0], "value": disc[1]}
                parts.append("或商业票据 / 融资租赁未在清单中")
                ck.reason = "；".join(parts)
        out.append(ck)
    mats = list(session.scalars(select(MetricValue).where(
        MetricValue.company_id == company.id, MetricValue.period_type == "FY",
        MetricValue.metric_id.like("debt_principal_maturing_%"), MetricValue.period_end == end)))
    mvals = [m.value for m in mats if m.value is not None]
    if lt and len(mvals) >= 2:
        msum = sum(mvals)
        ck = Check("internal", "debt_maturities", "ok", primary_value=lt, compare_value=msum, diff=_rel(lt, msum),
                   **base, details={"formula": "到期表本金合计（XBRL）≈ 债券清单本金合计",
                                    "maturities": {m.metric_id: m.value for m in mats},
                                    "accession": f.accession_number})
        if not _close(lt, msum, tol):
            ck.status = "mismatch"
            ck.reason = "到期表可能不含商业票据 / 融资租赁，或清单只列了部分债券"
        out.append(ck)
    return out


# ---------------------------------------------------------------- 运行与存储

def latest_accession(session: Session, company: Company) -> str | None:
    return session.scalar(select(Filing.accession_number).where(
        Filing.company_id == company.id, Filing.form.in_(("10-K", "10-Q", "10-K/A", "10-Q/A")))
        .order_by(Filing.filing_date.desc()).limit(1))


def run_source_checks(session: Session, company: Company, std: Standardized | None = None, *,
                      force_fetch: bool = False, today: date | None = None) -> list[SourceCheck]:
    """整体替换该公司的复核结果。std 为空时从 xbrl_facts 重新标准化。"""
    if std is None:
        std = standardize(load_facts(session, company.id), load_report_dates(session, company.id))
    c = cfg()
    provider = fmp_provider()
    today = today or date.today()
    checks: list[Check] = []
    from app.analysis.industry import unsupported_industry
    if unsupported_industry(company.sic) is None:
        checks += cross_source_checks(session, company, std, provider, c, force=force_fetch)
        checks += internal_checks(session, company, std, c)
    checks += price_checks(company, provider, c, today, force=force_fetch)
    run_key = latest_accession(session, company)
    now = datetime.now(UTC)
    session.execute(delete(SourceCheck).where(SourceCheck.company_id == company.id))
    rows = [SourceCheck(company_id=company.id, check_type=k.check_type, check_id=k.check_id,
                        period_type=k.period_type, fiscal_year=k.fiscal_year, fiscal_period=k.fiscal_period,
                        period_end=k.period_end, unit=k.unit, primary_source=k.primary_source,
                        primary_value=k.primary_value, compare_source=k.compare_source, compare_value=k.compare_value,
                        diff=k.diff, diff_kind=k.diff_kind, tolerance=k.tolerance, status=k.status, reason=k.reason,
                        details=_jsonable(k.details), run_key=run_key, checked_at=now) for k in checks]
    session.add_all(rows)
    session.commit()
    return rows


def ensure_checks(session: Session, company: Company) -> None:
    """最新申报还没复核过就跑一次（每份申报只跑一次；之前的公司在打开页面时补跑）。"""
    run_key = latest_accession(session, company)
    done = session.execute(select(SourceCheck.run_key).where(SourceCheck.company_id == company.id).limit(1)).first()
    if done is None or done[0] != run_key:
        run_source_checks(session, company)


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, date):
        return obj.isoformat()
    return obj


# ---------------------------------------------------------------- 4. 新鲜度（现算）

def trading_days_between(a: date, b: date) -> int:
    """a 之后到 b（含）的工作日数；不含交易所假日（近似）。"""
    if b <= a:
        return 0
    n, d = 0, a
    while d < b:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def _quarter_index(label: str) -> int | None:
    try:
        y, q = label.upper().split("Q")
        return int(y) * 4 + int(q) - 1
    except (ValueError, AttributeError):
        return None


def freshness(session: Session, company: Company, today: date | None = None) -> list[dict[str, Any]]:
    from app.analysis.dcf import rate_providers
    from app.analysis.valuation import price_provider

    today = today or date.today()
    fc = cfg()["freshness"]
    out: list[dict[str, Any]] = []

    def item(key: str, label: str, as_of: date | None, stale: bool | None, rule: str, *, url: str | None = None,
             reason: str | None = None, cache_stale: bool = False) -> None:
        status = "unavailable" if as_of is None else ("stale" if stale else "ok")
        out.append({"key": key, "label": label, "as_of": as_of.isoformat() if as_of else None, "status": status,
                    "status_label": {"ok": "最新", "stale": "过期", "unavailable": "暂无"}[status], "rule": rule,
                    "url": url, "reason": reason,
                    "note": "刷新失败，使用旧缓存" if cache_stale else None})

    # 股价
    n = int(fc.get("price_max_trading_days", 3))
    try:
        s = price_provider().monthly(company.ticker or "")
        d = s.last_refreshed or s.latest.day
        item("price", "Stock Price · Alpha Vantage", d, trading_days_between(d, today) > n,
             f"超过 {n} 个交易日算过期", url=s.url, cache_stale=s.stale)
    except DataUnavailable as e:
        item("price", "Stock Price · Alpha Vantage", None, None, f"超过 {n} 个交易日算过期", reason=e.reason)

    # 国债收益率
    n = int(fc.get("treasury_max_trading_days", 5))
    try:
        r = rate_providers()[0].ten_year(today)
        item("treasury", "10Y Treasury · U.S. Treasury", r.as_of, trading_days_between(r.as_of, today) > n,
             f"超过 {n} 个交易日算过期", url=r.url, cache_stale=r.stale)
    except DataUnavailable as e:
        item("treasury", "10Y Treasury · U.S. Treasury", None, None, f"超过 {n} 个交易日算过期", reason=e.reason)
    except Exception as e:  # noqa: BLE001 — 网络等其他错误也只显示原因
        item("treasury", "10Y Treasury · U.S. Treasury", None, None, f"超过 {n} 个交易日算过期",
             reason=f"读取失败：{type(e).__name__}")

    # Damodaran / QFR
    months = int(fc.get("damodaran_max_months", 13))
    lag = int(fc.get("qfr_max_lag_quarters", 2))
    last_done = (today.year * 4 + (today.month - 1) // 3) - 1   # 最近一个已结束的日历季度
    for ds in session.scalars(select(BenchmarkDataset).order_by(BenchmarkDataset.source, BenchmarkDataset.title)):
        if ds.source == "damodaran":
            d = ds.published_on
            stale = d is not None and (today.year - d.year) * 12 + (today.month - d.month) > months
            item(f"damodaran:{ds.file_name}", f"Damodaran · {ds.title}", d, stale,
                 f"发布超过 {months} 个月算过期", url=ds.url,
                 reason=None if d else "文件没有发布日期")
        elif ds.source == "qfr":
            qi = _quarter_index(ds.period)
            d = ds.published_on
            stale = qi is not None and last_done - qi >= lag
            item(f"qfr:{ds.file_name}", f"Census QFR · {ds.period}", d or (date(qi // 4, (qi % 4) * 3 + 3, 1)
                                                                       if qi is not None else None),
                 stale, f"落后最近已结束季度 ≥ {lag} 季算过期", url=ds.url)
    return out


# ---------------------------------------------------------------- 读取（页面用）

def _row_dict(r: SourceCheck, names: dict[str, str]) -> dict[str, Any]:
    pl = None
    if r.period_type == "FY" and r.fiscal_year:
        pl = f"FY{r.fiscal_year}"
    elif r.period_type == "Q" and r.fiscal_year:
        pl = f"FY{r.fiscal_year} {r.fiscal_period}"
    elif r.period_end:
        pl = r.period_end.isoformat()
    cid = r.check_id
    name = names.get(cid) or INTERNAL_NAMES.get(cid.split(":")[0], cid)
    if cid.startswith("quarter_sum:"):
        name = f"Quarters Sum · {names.get(cid.split(':')[1], cid.split(':')[1])}"
    return {"check_type": r.check_type, "check_id": cid, "name": name, "status": r.status,
            "status_label": STATUS_LABEL.get(r.status, r.status), "period_type": r.period_type,
            "fiscal_year": r.fiscal_year, "fiscal_period": r.fiscal_period,
            "period_end": r.period_end.isoformat() if r.period_end else None, "period_label": pl, "unit": r.unit,
            "primary_source": SOURCE_LABEL.get(r.primary_source, r.primary_source), "primary_value": r.primary_value,
            "compare_source": SOURCE_LABEL.get(r.compare_source or "", r.compare_source),
            "compare_value": r.compare_value, "diff": r.diff, "diff_kind": r.diff_kind, "tolerance": r.tolerance,
            "reason": r.reason, "details": r.details}


INTERNAL_NAMES = {
    "balance_sheet": "Assets = Liabilities + Equity",
    "gross_profit_calc": "Gross Profit = Revenue − COGS",
    "eps_calc": "Net Income / Diluted Shares ≈ EPS",
    "segment_sum": "Segments Sum = Revenue",
    "debt_list": "Bond List ≈ Total Debt",
    "debt_maturities": "Maturities ≈ Bond List",
    "close": "Close Price",
    "_coverage": "FMP Coverage",
}


def load_checks(session: Session, company: Company) -> list[SourceCheck]:
    return list(session.scalars(select(SourceCheck).where(SourceCheck.company_id == company.id)
                                .order_by(SourceCheck.check_type, SourceCheck.check_id, SourceCheck.period_end)))


WORST = ["mismatch", "basis", "ok"]


def card_check_index(rows: list[SourceCheck], names: dict[str, str]) -> dict[tuple[str, str, int | None], dict[str, Any]]:
    """(metric_id, period_type, fiscal_year) → 该期间的 XBRL vs FMP 结果（只取能比较的：ok / basis / mismatch）。"""
    out = {}
    for r in rows:
        if r.check_type == "cross_source" and r.status in WORST and r.period_type == "FY":
            out[(r.check_id, "FY", r.fiscal_year)] = _row_dict(r, names)
    return out


def coverage_note(rows: list[SourceCheck]) -> str | None:
    cov = next((r for r in rows if r.check_type == "cross_source" and r.check_id == "_coverage"), None)
    return cov.reason if cov else None


GROWTH_SUFFIXES = ("_yoy", "_change")


def _input_metrics(metric_id: str, inputs: dict[str, Any] | None) -> list[tuple[str, int]]:
    """比率 / 增速指标 inputs 的键 → (被复核的金额科目, 财年偏移)。
    avg_equity → equity；equity_end / equity_begin → equity 本年 / 上年；增速的 current / base → 去掉后缀的科目本年 / 上年。"""
    out: list[tuple[str, int]] = []
    for k, v in (inputs or {}).items():
        if not isinstance(v, dict):
            continue
        if k in ("current", "base"):
            base = next((metric_id[: -len(s)] for s in GROWTH_SUFFIXES if metric_id.endswith(s)), metric_id)
            out.append((base, 0 if k == "current" else -1))
        elif k.endswith("_begin"):
            out.append((k[: -len("_begin")], -1))
        elif k.endswith("_end"):
            out.append((k[: -len("_end")], 0))
        else:
            out.append((k[4:] if k.startswith("avg_") else k, 0))
    return list(dict.fromkeys(out))


def card_check(index: dict[tuple[str, str, int | None], dict[str, Any]], metric_id: str, fiscal_year: int | None,
               inputs: dict[str, Any] | None, coverage: str | None,
               names: dict[str, str] | None = None) -> dict[str, Any] | None:
    """指标卡的复核摘要。金额科目看自身；比率看所有输入都 ✓ 才 ✓，任一输入 ⚠ 即 ⚠，有输入没核对则不显示图标。"""
    if fiscal_year is None:
        return None
    if metric_id in FMP_FIELDS:
        it = index.get((metric_id, "FY", fiscal_year))
        if it is None:
            return {"status": None, "items": [], "note": coverage or "FMP 没有该期间（免费档只有最近 5 个财年）"}
        return {"status": it["status"], "items": [it], "note": None}
    keys = _input_metrics(metric_id, inputs)
    if not keys:
        return {"status": None, "items": [], "note": "该指标没有可与 FMP 比较的输入"}
    items, missing = [], []
    for k, off in keys:
        it = index.get((k, "FY", fiscal_year + off))
        (items.append(it) if it else missing.append(f"{(names or {}).get(k, k)}{'（上年）' if off else ''}"))
    if any(i["status"] == "mismatch" for i in items):
        status = "mismatch"
    elif missing:
        status = None
    else:
        status = "basis" if any(i["status"] == "basis" for i in items) else "ok"
    note = None
    if missing:
        note = coverage or ("未与 FMP 比较的输入：" + "、".join(missing))
    return {"status": status, "items": items, "note": note}


def build_checks_page(session: Session, company: Company, today: date | None = None) -> dict[str, Any]:
    from app.analysis.company_info import display_names

    names = display_names()
    rows = load_checks(session, company)
    groups: dict[str, list[dict[str, Any]]] = {"cross_source": [], "price": [], "internal": []}
    for r in rows:
        groups.setdefault(r.check_type, []).append(_row_dict(r, names))
    counts: dict[str, int] = {}
    for r in rows:
        if r.check_id != "_coverage":
            counts[r.status] = counts.get(r.status, 0) + 1
    fresh = freshness(session, company, today)
    checked_at = max((r.checked_at for r in rows), default=None)
    run_key = rows[0].run_key if rows else None
    run_filing = session.scalars(select(Filing).where(Filing.accession_number == run_key)).first() if run_key else None
    return {
        "ticker": company.ticker,
        "checked_at": checked_at.isoformat(timespec="seconds") if checked_at else None,
        "run_filing": {"form": run_filing.form, "filing_date": run_filing.filing_date.isoformat(),
                       "accession_number": run_filing.accession_number, "url": run_filing.url} if run_filing else None,
        "counts": counts, "stale_count": sum(f["status"] == "stale" for f in fresh),
        "coverage": coverage_note(rows),
        "cross_source": groups["cross_source"], "price": groups["price"], "internal": groups["internal"],
        "freshness": fresh,
        "rules": {"tolerance": cfg()["tolerance"], "eps_abs_tolerance": cfg().get("eps_abs_tolerance"),
                  "internal_tolerance": cfg().get("internal_tolerance")},
    }
