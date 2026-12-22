"""公司指标 vs 行业基准（Damodaran、Census QFR），以及没有基准时的经验阈值回退（SPEC 原则 7）。

Damodaran 和 QFR 只发布行业汇总值，没有公司分布，所以这里不计算百分位，
只判断“高于 / 接近 / 低于行业”，带宽在 config/thresholds.yaml 的 industry_compare，可按行业覆盖。
全部是确定性计算，不调用 LLM。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.metrics import load_metric_defs
from app.config import load_yaml_config
from app.data_sources.benchmarks import benchmarks_config, qfr_industry_for_sic
from app.models import BenchmarkDataset, Company, IndustryMember, IndustryStat, MetricValue

GOOD, NEUTRAL, BAD = "good", "neutral", "bad"
STATUS_LABELS = {GOOD: "优势", NEUTRAL: "中性", BAD: "劣势"}
SOURCE_LABELS = {"damodaran": "Damodaran", "qfr": "Census QFR"}


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# ---------------------------------------------------------------- 数据集与行业


def latest_period(session: Session, source: str) -> str | None:
    return session.scalar(select(func.max(BenchmarkDataset.period)).where(BenchmarkDataset.source == source))


def datasets(session: Session, source: str, period: str | None) -> dict[str, BenchmarkDataset]:
    if period is None:
        return {}
    return {d.file_name: d for d in session.scalars(select(BenchmarkDataset).where(
        BenchmarkDataset.source == source, BenchmarkDataset.period == period))}


def dataset_info(ds: BenchmarkDataset) -> dict[str, Any]:
    cfg = benchmarks_config()[ds.source]
    stale_days = int(cfg.get("stale_after_days", 400))
    age = (date.today() - ds.published_on).days if ds.published_on else None
    return {
        "source": ds.source, "source_label": SOURCE_LABELS[ds.source], "file_name": ds.file_name,
        "title": ds.title, "period": ds.period,
        "published_on": ds.published_on.isoformat() if ds.published_on else None,
        "url": ds.url, "page": cfg.get("page"),
        "stale": age is not None and age > stale_days,
    }


def members_dataset_id(session: Session) -> int | None:
    period = latest_period(session, "damodaran")
    ds = datasets(session, "damodaran", period).get(benchmarks_config()["damodaran"]["members_file"])
    return ds.id if ds else None


def damodaran_industry_of(session: Session, ticker: str | None) -> IndustryMember | None:
    """按股票代码在 Damodaran 名单里找行业（美国公司；同一 ticker 多个交易所时取第一条）。"""
    ds_id = members_dataset_id(session)
    if ds_id is None or not ticker:
        return None
    return session.scalars(select(IndustryMember).where(
        IndustryMember.dataset_id == ds_id, IndustryMember.ticker == ticker.upper()
    ).order_by(IndustryMember.id)).first()


def industry_names(session: Session) -> list[str]:
    """Damodaran 行业名（来自行业数据集，不含 Total Market 汇总行）。"""
    period = latest_period(session, "damodaran")
    if period is None:
        return []
    names = session.scalars(select(IndustryStat.industry).where(
        IndustryStat.source == "damodaran", IndustryStat.period == period).distinct())
    return sorted(n for n in names if not n.lower().startswith("total market"))


def industry_by_slug(session: Session, slug: str) -> str | None:
    for n in industry_names(session):
        if slugify(n) == slug:
            return n
    return None


def dominant_sic(session: Session, industry: str) -> str | None:
    """行业成员最常见的 SIC（用于对照到 QFR 行业）。"""
    ds_id = members_dataset_id(session)
    if ds_id is None:
        return None
    row = session.execute(select(IndustryMember.sic, func.count()).where(
        IndustryMember.dataset_id == ds_id, IndustryMember.industry == industry, IndustryMember.sic.is_not(None)
    ).group_by(IndustryMember.sic).order_by(func.count().desc()).limit(1)).first()
    return row[0] if row else None


@dataclass(frozen=True)
class Stat:
    value: float | None
    unit: str
    label: str
    period: str
    dataset: BenchmarkDataset


def load_stats(session: Session, source: str, industry: str | None) -> dict[str, Stat]:
    """某个行业在最新一期数据里的全部汇总值。QFR 的原始科目按季度存，这里只取最新季度。"""
    if not industry:
        return {}
    period = latest_period(session, source)
    if period is None:
        return {}
    ds_by_id = {d.id: d for d in datasets(session, source, period).values()}
    out: dict[str, Stat] = {}
    rows = session.scalars(select(IndustryStat).where(
        IndustryStat.source == source, IndustryStat.industry == industry,
        IndustryStat.dataset_id.in_(ds_by_id), IndustryStat.period == period))
    for r in rows:
        out[r.stat_key] = Stat(r.value, r.unit, r.label, r.period, ds_by_id[r.dataset_id])
    return out


# ---------------------------------------------------------------- 公司值


def company_value(session: Session, company: Company, metric_id: str) -> dict[str, Any] | None:
    """与行业比较时用的公司值：最新 TTM（若比最新财年新），否则最新财年。"""
    rows = list(session.scalars(select(MetricValue).where(
        MetricValue.company_id == company.id, MetricValue.metric_id == metric_id,
        MetricValue.period_type.in_(("FY", "TTM")), MetricValue.value.is_not(None))))
    if not rows:
        return None
    fy = max((r for r in rows if r.period_type == "FY"), key=lambda r: r.period_end, default=None)
    ttm = max((r for r in rows if r.period_type == "TTM"), key=lambda r: r.period_end, default=None)
    r = ttm if ttm is not None and (fy is None or ttm.period_end > fy.period_end) else fy
    assert r is not None
    label = f"FY{r.fiscal_year}" if r.period_type == "FY" else f"TTM 截至 {r.period_end.isoformat()}"
    return {"value": r.value, "period_type": r.period_type, "period_end": r.period_end.isoformat(), "label": label}


# ---------------------------------------------------------------- 判断


def thresholds_for(industry: str | None) -> dict[str, Any]:
    cfg = load_yaml_config("thresholds")
    merged = {**cfg["defaults"], "industry_compare": dict(cfg["industry_compare"])}
    over = (cfg.get("industry_overrides") or {}).get(industry or "", {}) or {}
    for k, v in over.items():
        if k == "industry_compare":
            merged["industry_compare"].update(v)
        else:
            merged[k] = v
    return merged


def compare_to_benchmark(value: float, bench: float, unit: str, direction: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """与行业值比较。比率用百分点差；倍数 / 天数用相对差（行业值 ≤ 0 时无法比较）。"""
    if unit == "ratio":
        diff = value - bench
        band = float(cfg["ratio_band"])
        rule = f"相差 ≤ {band * 100:g} 个百分点算接近"
        within = abs(diff) <= band
        diff_out = {"value": diff, "kind": "pp"}
    else:
        if bench <= 0:
            return {"status": None, "status_label": "无法比较", "rule": "行业值 ≤ 0，相对差无意义", "diff": None,
                    "explain": None}
        diff = value / bench - 1
        band = float(cfg["relative_band"])
        rule = f"相差 ≤ {band * 100:g}% 算接近"
        within = abs(diff) <= band
        diff_out = {"value": diff, "kind": "pct"}
    if direction == "neutral":
        status = NEUTRAL
    elif within:
        status = NEUTRAL
    else:
        better = diff > 0 if direction == "higher_better" else diff < 0
        status = GOOD if better else BAD
    word = "高" if diff > 0 else "低"
    amount = f"{abs(diff) * 100:.1f} 个百分点" if unit == "ratio" else f"{abs(diff) * 100:.0f}%"
    return {"status": status, "status_label": STATUS_LABELS[status], "rule": rule, "diff": diff_out,
            "explain": f"比行业{word} {amount}"}


def threshold_fallback(metric_id: str, value: float, th: dict[str, Any]) -> dict[str, Any] | None:
    """没有行业基准时，用 thresholds.yaml defaults 的经验阈值（学习笔记）。没有对应阈值的指标返回 None。"""
    if metric_id == "roe":
        good, weak = th["roe_good_min"], th["roe_weak_max"]
        status = GOOD if value > good else BAD if value < weak else NEUTRAL
        return {"status": status, "rule": f"经验阈值：> {good:.0%} 好，< {weak:.0%} 弱"}
    if metric_id == "current_ratio":
        lo, hi = th["current_ratio_healthy"]
        warn = th["current_ratio_warn_below"]
        status = BAD if value < warn else GOOD if lo <= value <= hi else NEUTRAL
        return {"status": status, "rule": f"经验阈值：< {warn:g} 警示，{lo:g}–{hi:g} 健康"}
    if metric_id == "debt_to_assets":
        warn = th["debt_to_assets_warn"]
        return {"status": BAD if value > warn else NEUTRAL, "rule": f"经验阈值：> {warn:.0%} 偏高"}
    return None


@dataclass(frozen=True)
class IndustryContext:
    damodaran: str | None
    damodaran_reason: str | None
    qfr: str | None
    qfr_reason: str | None
    stats: dict[str, dict[str, Stat]]

    def as_dict(self) -> dict[str, Any]:
        return {
            "damodaran": self.damodaran, "damodaran_slug": slugify(self.damodaran) if self.damodaran else None,
            "damodaran_reason": self.damodaran_reason, "qfr": self.qfr, "qfr_reason": self.qfr_reason,
        }


def context_for_company(session: Session, company: Company) -> IndustryContext:
    member = damodaran_industry_of(session, company.ticker)
    d_reason = None
    if latest_period(session, "damodaran") is None:
        d_reason = "未导入 Damodaran 数据"
    elif member is None:
        d_reason = f"Damodaran 名单里没有 {company.ticker}"
    return context_for_industry(session, member.industry if member else None, company.sic, d_reason=d_reason)


def qfr_for_damodaran(session: Session, industry: str) -> tuple[str | None, str | None]:
    """Damodaran 行业 → QFR 行业（整个行业统一一个，行业页和公司页一致；用户 2026-12-06）。

    先看 config/benchmarks.yaml qfr.damodaran_overrides，否则用行业成员最常见的 SIC 查对照表。
    返回（QFR 行业, 用来对照的 SIC）。
    """
    over = (benchmarks_config()["qfr"].get("damodaran_overrides") or {})
    if industry in over:
        return over[industry], None
    sic = dominant_sic(session, industry)
    return qfr_industry_for_sic(sic), sic


def context_for_industry(session: Session, damodaran: str | None, sic: str | None, *,
                         d_reason: str | None = None) -> IndustryContext:
    """有 Damodaran 行业时，QFR 行业按 Damodaran 行业统一确定；没有时才用公司自己的 SIC。"""
    if damodaran:
        qfr, used_sic = qfr_for_damodaran(session, damodaran)
        sic = used_sic or sic
    else:
        qfr = qfr_industry_for_sic(sic)
    q_reason = None
    if latest_period(session, "qfr") is None:
        q_reason = "未导入 QFR 数据"
    elif qfr is None:
        q_reason = f"QFR 不覆盖该行业（SIC {sic or '未知'}）"
    stats = {"damodaran": load_stats(session, "damodaran", damodaran), "qfr": load_stats(session, "qfr", qfr)}
    if qfr and not stats["qfr"]:
        q_reason, qfr = f"QFR 数据里没有“{qfr}”", None
    return IndustryContext(damodaran, d_reason, qfr, q_reason, stats)


def metric_unit(metric_id: str) -> str | None:
    return load_metric_defs().get(metric_id, {}).get("unit")


def benchmark_refs(ctx: IndustryContext, metric_id: str) -> list[dict[str, Any]]:
    mapping = benchmarks_config()["metric_benchmarks"].get(metric_id, {})
    refs = []
    for source in ("damodaran", "qfr"):
        m = mapping.get(source)
        industry = getattr(ctx, source)
        if not m:
            continue
        st = ctx.stats[source].get(m["stat"])
        if industry is None:
            refs.append({"source": source, "source_label": SOURCE_LABELS[source], "industry": None, "value": None,
                         "unavailable_reason": getattr(ctx, f"{source}_reason"), "note": m["note"]})
            continue
        value = st.value if st else None
        if value is not None and st is not None and st.unit == "USD_millions" and metric_unit(metric_id) == "USD":
            value *= 1_000_000  # 行业表是百万美元，公司值是美元
        refs.append({
            "source": source, "source_label": SOURCE_LABELS[source], "industry": industry,
            "value": value,
            "unavailable_reason": None if st and st.value is not None else "该数据集没有这个值",
            "label": st.label if st else None, "period": st.period if st else None,
            "dataset": dataset_info(st.dataset) if st else None, "note": m["note"],
        })
    return refs


def assess(session: Session, company: Company, ctx: IndustryContext, metric_id: str,
           cv: dict[str, Any] | None = None) -> dict[str, Any]:
    """一个指标的行业比较结果：公司值、各基准、判断（优先 priority 里第一个有值的基准，否则经验阈值）。"""
    d = load_metric_defs()[metric_id]
    cv = cv if cv is not None else company_value(session, company, metric_id)
    refs = benchmark_refs(ctx, metric_id)
    th = thresholds_for(ctx.damodaran)
    out: dict[str, Any] = {"metric_id": metric_id, "company_value": cv, "refs": refs,
                           "status": None, "status_label": None, "basis": None, "rule": None, "diff": None,
                           "explain": None,
                           "unavailable_reason": None}
    if cv is None:
        out["unavailable_reason"] = "公司暂无该指标数据"
        return out
    by_source = {r["source"]: r for r in refs if r.get("value") is not None}
    for source in th["industry_compare"]["priority"]:
        r = by_source.get(source)
        if r is None:
            continue
        res = compare_to_benchmark(cv["value"], r["value"], d["unit"], d["direction"], th["industry_compare"])
        if res["status"] is None:
            continue
        out.update(res, basis=source, rule=f"对比 {SOURCE_LABELS[source]}：{res['rule']}",
                   explain=f"{res['explain']}（{SOURCE_LABELS[source]}）")
        return out
    fb = threshold_fallback(metric_id, cv["value"], th)
    if fb is not None:
        out.update(status=fb["status"], status_label=STATUS_LABELS[fb["status"]], basis="threshold", rule=fb["rule"],
                   explain=fb["rule"])
        return out
    out["unavailable_reason"] = "暂无可比的行业基准" if not refs else "行业基准缺这个值"
    return out
