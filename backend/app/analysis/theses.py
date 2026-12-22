"""我的投资逻辑（SPEC 8.5 第 6 项）：条件 = 指标 + 运算符 + 阈值，只用规则判断（用户 2026-12-06）。

- 财报指标（metrics.yaml 里有 FY / TTM 期间的）：取最新 TTM（比最新财年新时）或最新财年；
  每个新期间（新 10-Q / 10-K 入库后）追加一条 thesis_checks，形成历史。
- 股价类指标（P/E 等）：按请求实时计算，不存历史。
- 状态：不满足 = 不成立；满足但离阈值不到 watch_band（相对阈值）或最近 adverse_periods 期连续往不利方向变化 = 需关注；
  否则 = 成立；缺数据 = 暂无数据（写明原因）。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.benchmarks import company_value
from app.analysis.metrics import load_metric_defs
from app.analysis.strategies import OPS
from app.config import load_yaml_config
from app.models import Company, Thesis, ThesisCheck

STATUS_LABELS = {"pass": "成立", "fail": "不成立", "watch": "需关注", "na": "暂无数据"}


def theses_config() -> dict[str, Any]:
    return load_yaml_config("valuation")["theses"]


def is_price_metric(metric_id: str) -> bool:
    return not load_metric_defs()[metric_id]["periods"]


def thesis_metric_options() -> list[dict[str, Any]]:
    """可用于投资逻辑 / 策略规则的指标（排除报表科目金额）。"""
    out = []
    for mid, d in load_metric_defs().items():
        if d["category"] in ("line_item", "red_flag_input"):
            continue
        out.append({"metric_id": mid, "name_en": d["name_en"], "unit": d["unit"], "group": d.get("group"),
                    "price_based": not d["periods"]})
    return out


def validate(metric_id: str, op: str, threshold: Any, text: str) -> None:
    if metric_id not in load_metric_defs():
        raise ValueError(f"未知指标 {metric_id}")
    if op not in OPS:
        raise ValueError(f"未知运算符 {op}")
    if not isinstance(threshold, (int, float)):
        raise ValueError("阈值必须是数字")
    if not text.strip():
        raise ValueError("逻辑描述不能为空")


def status_for(value: float, op: str, threshold: float, history: list[float], cfg: dict[str, Any]) -> tuple[str, str]:
    """history = 之前各期的值（旧 → 新），不含本期。"""
    if not OPS[op](value, threshold):
        return "fail", "条件不满足"
    band = float(cfg["watch_band"])
    gap = abs(value - threshold) / abs(threshold) if threshold != 0 else abs(value - threshold)
    if gap < band:
        return "watch", f"满足，但离阈值不到 {band * 100:g}%"
    n = int(cfg["adverse_periods"])
    seq = [*history[-n:], value]
    if len(seq) == n + 1:
        higher_ok = op in (">=", ">")
        steps = [b - a for a, b in zip(seq, seq[1:], strict=False)]
        if all((s < 0) if higher_ok else (s > 0) for s in steps):
            return "watch", f"满足，但连续 {n} 期往不利方向变化"
    return "pass", "条件满足"


def _history(session: Session, thesis: Thesis, before: date | None = None) -> list[ThesisCheck]:
    q = select(ThesisCheck).where(ThesisCheck.thesis_id == thesis.id)
    if before is not None:
        q = q.where(ThesisCheck.period_end < before)
    return list(session.scalars(q.order_by(ThesisCheck.period_end)))


def record_checks(session: Session, company: Company) -> int:
    """为该公司的财报类投资逻辑追加最新期间的检验结果（已有同期记录则更新）。返回写入条数。"""
    cfg = theses_config()
    n = 0
    for t in session.scalars(select(Thesis).where(Thesis.company_id == company.id)):
        if t.metric_id not in load_metric_defs() or is_price_metric(t.metric_id):
            continue
        cv = company_value(session, company, t.metric_id)
        if cv is None:
            continue
        end = date.fromisoformat(cv["period_end"])
        prev = [c.value for c in _history(session, t, before=end) if c.value is not None]
        status, reason = status_for(cv["value"], t.op, t.threshold, prev, cfg)
        row = session.scalars(select(ThesisCheck).where(ThesisCheck.thesis_id == t.id,
                                                        ThesisCheck.period_end == end)).first()
        if row is None:
            row = ThesisCheck(thesis_id=t.id, period_end=end)
            session.add(row)
        row.period_label, row.value, row.status, row.reason = cv["label"], cv["value"], status, reason
        n += 1
    session.commit()
    return n


def evaluate(session: Session, company: Company, price_values: dict[str, dict[str, Any] | None]) -> list[dict[str, Any]]:
    """当前状态 + 历史。price_values：股价类指标的当前值（valuation_page 传入）。"""
    record_checks(session, company)
    cfg = theses_config()
    defs = load_metric_defs()
    out = []
    for t in session.scalars(select(Thesis).where(Thesis.company_id == company.id).order_by(Thesis.id)):
        d = defs.get(t.metric_id)
        item: dict[str, Any] = {"id": t.id, "text": t.text, "metric_id": t.metric_id, "op": t.op,
                                "threshold": t.threshold, "name_en": d["name_en"] if d else t.metric_id,
                                "unit": d["unit"] if d else None, "price_based": bool(d and not d["periods"]),
                                "value": None, "period_label": None, "status": "na", "reason": None, "history": []}
        if d is None:
            item["reason"] = "指标已不存在"
        elif not d["periods"]:
            v = price_values.get(t.metric_id)
            if v is None or v.get("value") is None:
                item["reason"] = (v or {}).get("unavailable_reason") or f"暂无 {d['name_en']}"
            else:
                status, reason = status_for(v["value"], t.op, t.threshold, [], cfg)
                item |= {"value": v["value"], "period_label": v.get("label"), "status": status, "reason": reason}
        else:
            hist = _history(session, t)
            item["history"] = [{"period_end": c.period_end.isoformat(), "period_label": c.period_label,
                                "value": c.value, "status": c.status} for c in hist]
            if hist:
                last = hist[-1]
                item |= {"value": last.value, "period_label": last.period_label, "status": last.status,
                         "reason": last.reason}
            else:
                item["reason"] = f"暂无 {d['name_en']} 数据（XBRL 没有或尚未计算）"
        item["status_label"] = STATUS_LABELS[item["status"]]
        out.append(item)
    return out


BACKFILL_PERIODS = 8


def backfill(session: Session, company: Company, thesis: Thesis, periods: int = BACKFILL_PERIODS) -> None:
    """新建 / 修改条件后，用已入库的最近 N 个期间（TTM 优先，否则财年）补齐检验历史。"""
    from app.analysis.valuation_history import _metric_points

    if is_price_metric(thesis.metric_id):
        return
    cfg = theses_config()
    pts = _metric_points(session, company, thesis.metric_id)[-periods:]
    prev: list[float] = []
    for p in pts:
        status, reason = status_for(p.value, thesis.op, thesis.threshold, prev, cfg)
        session.add(ThesisCheck(thesis_id=thesis.id, period_end=p.end, period_label=p.label, value=p.value,
                                status=status, reason=reason))
        prev.append(p.value)
    session.commit()


def delete(session: Session, thesis: Thesis) -> None:
    for c in _history(session, thesis):
        session.delete(c)
    session.flush()   # 先删检验记录，避免和外键级联删除重复
    session.delete(thesis)
    session.commit()


def create(session: Session, company: Company, text: str, metric_id: str, op: str, threshold: float) -> Thesis:
    validate(metric_id, op, threshold, text)
    t = Thesis(company_id=company.id, text=text.strip(), metric_id=metric_id, op=op, threshold=float(threshold))
    session.add(t)
    session.commit()
    backfill(session, company, t)
    return t


def update(session: Session, thesis: Thesis, text: str, metric_id: str, op: str, threshold: float) -> None:
    validate(metric_id, op, threshold, text)
    changed = (thesis.metric_id, thesis.op, thesis.threshold) != (metric_id, op, float(threshold))
    thesis.text, thesis.metric_id, thesis.op, thesis.threshold = text.strip(), metric_id, op, float(threshold)
    if changed:   # 条件变了，旧的检验历史不再适用，按新条件重算
        for c in _history(session, thesis):
            session.delete(c)
    session.commit()
    if changed:
        company = session.get(Company, thesis.company_id)
        assert company is not None
        backfill(session, company, thesis)
