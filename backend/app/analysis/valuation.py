"""估值与风险指标（需要股价）：Market Cap、P/E、P/S、EV/EBITDA、Dividend Yield、Volatility。

- 股价：Alpha Vantage 月度复权序列（app/data_sources/alphavantage.py），最新一条的 close 当作最新收盘价。
- 股数：最新申报封面的 dei:EntityCommonStockSharesOutstanding（股数口径 = outstanding，写在返回值里）。
- 财务数：metric_values 里的最新 TTM（比最新财年新时）或最新财年，与行业对比用的口径相同。
全部是确定性计算，不调用 LLM；不写入 metric_values（股价每天变，按请求实时算，原始响应有缓存）。
"""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.benchmarks import company_value
from app.data_sources import alphavantage as av
from app.data_sources.base import DataUnavailable
from app.data_sources.sec import filing_url
from app.models import Company, XbrlFact

VALUATION_METRICS = ["market_cap", "pe", "ps", "ev_ebitda", "dividend_yield", "volatility"]
VOL_MONTHS = 60
VOL_MIN_MONTHS = 24


def price_provider() -> av.AlphaVantageProvider:
    """测试里 monkeypatch 这个函数，避免联网。"""
    return av.alphavantage


def shares_outstanding(session: Session, company: Company) -> dict[str, Any] | None:
    """最新一份申报封面上的流通股数（多类股公司若只报分类数，这里取不到，返回 None）。"""
    f = session.scalars(select(XbrlFact).where(
        XbrlFact.company_id == company.id, XbrlFact.taxonomy == "dei",
        XbrlFact.tag == "EntityCommonStockSharesOutstanding",
    ).order_by(XbrlFact.period_end.desc(), XbrlFact.filed.desc())).first()
    if f is None:
        return None
    return {"value": f.value, "as_of": f.period_end.isoformat(), "accession_number": f.accession_number,
            "form": f.form, "filed": f.filed.isoformat() if f.filed else None,
            "url": filing_url(company.cik, f.accession_number), "tag": "dei:EntityCommonStockSharesOutstanding"}


def _volatility(series: av.MonthlySeries) -> tuple[float | None, dict[str, Any]]:
    # 去掉当月（未完结）那一条，只用完整月份
    bars = series.bars[:-1] if len(series.bars) > 1 else []
    bars = bars[-(VOL_MONTHS + 1):]
    rets = [b.adjusted_close / a.adjusted_close - 1 for a, b in zip(bars, bars[1:], strict=False)
            if a.adjusted_close > 0]
    info = {"months": len(rets), "from": bars[0].day.isoformat() if bars else None,
            "to": bars[-1].day.isoformat() if bars else None}
    if len(rets) < VOL_MIN_MONTHS:
        return None, {**info, "reason": f"月度数据只有 {len(rets)} 个月，少于 {VOL_MIN_MONTHS} 个月不计算"}
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(12), info


def _result(value: float | None, label: str, inputs: dict[str, Any], reason: str | None,
            period_end: str | None) -> dict[str, Any]:
    return {"value": value, "label": label, "inputs": inputs, "unavailable_reason": None if value is not None else reason,
            "period_type": "PRICE", "period_end": period_end}


def compute_valuation(session: Session, company: Company) -> dict[str, Any]:
    """返回 {price, shares, metrics: {metric_id: {value, label, inputs, unavailable_reason, ...}}}。"""
    out: dict[str, Any] = {"price": None, "shares": None, "metrics": {}, "unavailable_reason": None}
    try:
        series = price_provider().monthly(company.ticker)
    except DataUnavailable as e:
        out["unavailable_reason"] = e.reason
        out["metrics"] = {m: _result(None, "", {}, e.reason, None) for m in VALUATION_METRICS}
        return out
    last = series.latest
    price = {"close": last.close, "day": last.day.isoformat(), "source": av.SOURCE_LABEL, "url": series.url,
             "fetched_at": series.fetched_at.isoformat(timespec="seconds"), "stale": series.stale}
    out["price"] = price
    day = last.day.isoformat()
    metrics: dict[str, Any] = {}

    vol, vol_in = _volatility(series)
    metrics["volatility"] = _result(vol, f"{vol_in['from']} – {vol_in['to']} 月度", {"price_source": price, **vol_in},
                                    vol_in.get("reason"), vol_in["to"])

    shares = shares_outstanding(session, company)
    out["shares"] = shares
    if shares is None:
        reason = "封面没有 dei:EntityCommonStockSharesOutstanding（多类股公司可能只按类别申报），无法算市值"
        for m in ("market_cap", "pe", "ps", "ev_ebitda", "dividend_yield"):
            metrics[m] = _result(None, "", {}, reason, None)
        out["metrics"] = metrics
        return out

    mcap = last.close * shares["value"]
    base_in = {"price": price, "shares_outstanding": shares}
    metrics["market_cap"] = _result(mcap, f"股价 {day}", {**base_in, "market_cap": mcap}, None, day)

    def fundamental(mid: str) -> dict[str, Any] | None:
        return company_value(session, company, mid)

    def multiple(mid: str, num: float, den_id: str, *, positive: bool, add_net_debt: bool = False,
                 invert: bool = False) -> None:
        f = fundamental(den_id)
        if f is None:
            metrics[mid] = _result(None, "", base_in, f"缺少 {load_metric_defs_name(den_id)} 的最新 TTM / 财年数据", day)
            return
        n = num
        inputs: dict[str, Any] = {**base_in, "market_cap": mcap, den_id: f}
        if add_net_debt:
            nd = fundamental("net_debt")
            if nd is None:
                metrics[mid] = _result(None, "", inputs, "缺少 Net Debt 数据，无法算 EV", day)
                return
            n = mcap + nd["value"]
            inputs |= {"net_debt": nd, "enterprise_value": n}
        if positive and f["value"] <= 0:
            metrics[mid] = _result(None, "", inputs, f"{load_metric_defs_name(den_id)} ≤ 0，倍数无意义", day)
            return
        value = f["value"] / n if invert else n / f["value"]
        metrics[mid] = _result(value, f"股价 {day} · {f['label']}", inputs, None, day)

    multiple("pe", mcap, "net_income", positive=True)
    multiple("ps", mcap, "revenue", positive=True)
    multiple("ev_ebitda", mcap, "ebitda", positive=True, add_net_debt=True)
    div = fundamental("dividends_paid")
    if div is None:
        metrics["dividend_yield"] = _result(None, "", base_in, "未披露 Dividends Paid，可能不分红", day)
    else:
        multiple("dividend_yield", mcap, "dividends_paid", positive=False, invert=True)
    out["metrics"] = metrics
    return out


def valuation_value(v: dict[str, Any]) -> dict[str, Any] | None:
    """转成行业比较用的公司值格式（与 benchmarks.company_value 相同的键）。"""
    if v.get("value") is None:
        return None
    return {"value": v["value"], "period_type": "PRICE", "period_end": v["period_end"], "label": v["label"]}


def load_metric_defs_name(metric_id: str) -> str:
    from app.analysis.metrics import load_metric_defs
    return load_metric_defs().get(metric_id, {}).get("name_en", metric_id)
