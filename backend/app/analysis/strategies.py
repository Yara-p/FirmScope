"""投资策略框架（SPEC 8.5 第 2 项）：按规则给每个策略打 ✓ / ✗ / ~，得出符合 / 部分符合 / 不符合。

默认规则在 config/strategies.yaml；用户在界面上改过或新增的策略存 strategies 表（同 key 覆盖内置）。
全部是确定性计算，不调用 LLM。规则说明见 strategies.yaml 文件头。
"""

from __future__ import annotations

import operator
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.metrics import load_metric_defs
from app.config import load_yaml_config
from app.models import Strategy

OPS: dict[str, Callable[[float, float], bool]] = {">=": operator.ge, "<=": operator.le, ">": operator.gt,
                                                  "<": operator.lt}
COMPARES = ("value", "industry", "history")
PASS, PARTIAL, FAIL, NA = "pass", "partial", "fail", "na"
MARKS = {PASS: "✓", PARTIAL: "~", FAIL: "✗", NA: "—"}
VERDICT_LABELS = {"match": "符合", "partial": "部分符合", "mismatch": "不符合", "na": "暂无数据"}


def strategies_config() -> dict[str, Any]:
    return load_yaml_config("strategies")


# ---------------------------------------------------------------- 读写


def validate_criteria(criteria: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """校验并规范化规则；不合法抛 ValueError（API 转成 400）。"""
    defs = load_metric_defs()
    out = []
    if not criteria:
        raise ValueError("至少要有一条规则")
    for c in criteria:
        mid, op, cmp_ = c.get("metric"), c.get("op"), c.get("compare", "value")
        if mid not in defs:
            raise ValueError(f"未知指标 {mid}")
        if op not in OPS:
            raise ValueError(f"未知运算符 {op}")
        if cmp_ not in COMPARES:
            raise ValueError(f"未知比较方式 {cmp_}")
        th = c.get("threshold")
        if cmp_ != "industry":
            if not isinstance(th, (int, float)):
                raise ValueError(f"{defs[mid]['name_en']} 缺阈值")
            th = float(th)
        else:
            th = None
        item = {"metric": mid, "op": op, "compare": cmp_, "threshold": th, "note": str(c.get("note") or "")}
        for k in ("pass_means", "fail_means"):      # 规则含义（可选；内置策略都有）
            if c.get(k):
                item[k] = str(c[k])
        out.append(item)
    return out


def list_strategies(session: Session) -> list[dict[str, Any]]:
    cfg = strategies_config()["strategies"]
    rows = {r.key: r for r in session.scalars(select(Strategy))}
    out = []
    for i, (key, s) in enumerate(cfg.items()):
        r = rows.pop(key, None)
        base = {"key": key, "name": s["name"], "question": s["question"], "name_zh": s.get("name_zh"),
                "description": s.get("description"), "theory": s.get("theory"), "caveat": s.get("caveat"),
                "view_match": s.get("view_match"), "view_mismatch": s.get("view_mismatch"),
                "criteria": validate_criteria(s["criteria"]), "builtin": True, "customized": False, "position": i}
        if r is not None:
            base |= {"name": r.name, "question": r.question, "criteria": r.criteria, "customized": True}
        out.append(base)
    for r in sorted(rows.values(), key=lambda r: (r.position, r.id)):
        out.append({"key": r.key, "name": r.name, "question": r.question, "criteria": r.criteria,
                    "builtin": False, "customized": True, "position": r.position})
    return out


def save_strategy(session: Session, key: str | None, name: str, question: str,
                  criteria: list[dict[str, Any]]) -> str:
    crit = validate_criteria(criteria)
    name = name.strip()
    if not name:
        raise ValueError("策略名不能为空")
    builtin_keys = set(strategies_config()["strategies"])
    if key is None:
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "custom"
        key, n = f"custom-{base}", 1
        while key in builtin_keys or session.scalar(select(Strategy.id).where(Strategy.key == key)):
            n += 1
            key = f"custom-{base}-{n}"
    row = session.scalars(select(Strategy).where(Strategy.key == key)).first()
    if row is None:
        if key not in builtin_keys and not key.startswith("custom-"):
            raise ValueError(f"未知策略 {key}")
        pos = len(builtin_keys) + len(list(session.scalars(select(Strategy.id))))
        row = Strategy(key=key, builtin=key in builtin_keys, position=pos, name=name, question=question,
                       criteria=crit)
        session.add(row)
    else:
        row.name, row.question, row.criteria = name, question, crit
    session.commit()
    return key


def delete_strategy(session: Session, key: str) -> bool:
    """内置策略：恢复默认；自定义策略：删除。"""
    row = session.scalars(select(Strategy).where(Strategy.key == key)).first()
    if row is None:
        return False
    session.delete(row)
    session.commit()
    return True


# ---------------------------------------------------------------- 判断


@dataclass
class MetricLookup:
    """策略 / 投资逻辑判断时的取数接口（valuation_page 里构造）。"""

    value: Callable[[str], dict[str, Any] | None]          # {value, label}
    industry: Callable[[str], dict[str, Any] | None]       # {value, source_label, industry}
    history_pct: Callable[[str], dict[str, Any] | None]    # {value: 分位 0–1, months}


def _fmt(v: float, unit: str) -> str:
    if unit == "ratio":
        return f"{v * 100:.1f}%"
    if unit == "x":
        return f"{v:.2f}x"
    if unit == "days":
        return f"{v:.0f} 天"
    return f"{v:,.0f}"


def judge(x: float, op: str, t: float, near: float) -> str:
    if OPS[op](x, t):
        return PASS
    gap = abs(x - t) / abs(t) if t != 0 else abs(x - t)
    return PARTIAL if gap <= near else FAIL


def evaluate_criterion(c: dict[str, Any], look: MetricLookup, near: float) -> dict[str, Any]:
    d = load_metric_defs()[c["metric"]]
    unit = d["unit"]
    out: dict[str, Any] = {**c, "name_en": d["name_en"], "unit": unit, "status": NA, "mark": MARKS[NA],
                           "value": None, "target": None, "text": None, "unavailable_reason": None}
    cur = look.value(c["metric"])
    if c["compare"] == "history":
        h = look.history_pct(c["metric"])
        if h is None:
            out["unavailable_reason"] = f"缺 {d['name_en']} 的 5 年历史"
            return out
        x, t = h["value"], c["threshold"]
        out |= {"value": x, "target": t, "status": judge(x, c["op"], t, near)}
        out["text"] = f"{d['name_en']} 5 年分位 {x * 100:.0f}%（要求 {c['op']} {t * 100:.0f}%）"
    elif c["compare"] == "industry":
        ind = look.industry(c["metric"])
        if cur is None:
            out["unavailable_reason"] = f"缺 {d['name_en']}"
            return out
        if ind is None:
            out["unavailable_reason"] = f"缺 {d['name_en']} 的行业值"
            return out
        x, t = cur["value"], ind["value"]
        out |= {"value": x, "target": t, "status": judge(x, c["op"], t, near), "industry": ind}
        out["text"] = f"{d['name_en']} {_fmt(x, unit)}，行业 {_fmt(t, unit)}"
    else:
        if cur is None:
            out["unavailable_reason"] = f"缺 {d['name_en']}"
            return out
        x, t = cur["value"], c["threshold"]
        out |= {"value": x, "target": t, "status": judge(x, c["op"], t, near)}
        out["text"] = f"{d['name_en']} {_fmt(x, unit)}（要求 {c['op']} {_fmt(t, unit)}）"
    out["mark"] = MARKS[out["status"]]
    out["period_label"] = cur["label"] if cur else None
    out["explain"] = criterion_explain(out)
    return out


def _gap(r: dict[str, Any]) -> str | None:
    """当前值离门槛 / 行业值有多远（白话）。"""
    x, t, unit = r.get("value"), r.get("target"), r["unit"]
    if x is None or t is None:
        return None
    if r["compare"] == "history":
        return f"当前处在自身 5 年第 {round(x * 100)} 百分位，门槛是第 {round(t * 100)} 百分位"
    ref = "行业平均" if r["compare"] == "industry" else "门槛"
    if unit == "ratio":
        d = (x - t) * 100
        return f"比{ref}{'高' if d >= 0 else '低'} {abs(d):.1f} 个百分点"
    if r["metric"] in ("net_debt_to_ebitda", "debt_to_ebitda") and x <= 0:
        return "为负：现金比负债还多"
    if t > 0 and x > 0:
        k = x / t
        if k >= 2:
            return f"是{ref}的 {k:.1f} 倍"
        if k <= 0.5:
            return f"只有{ref}的 {k * 100:.0f}%"
        return f"比{ref}{'高' if k >= 1 else '低'} {abs(k - 1) * 100:.0f}%"
    return f"{ref} {_fmt(t, unit)}"


def criterion_explain(r: dict[str, Any]) -> str | None:
    """这条规则的结论 + 离门槛多远 + 说明什么（白话），直接显示在每条规则下面。"""
    if r["status"] == NA:
        return None
    gap = _gap(r)
    gap_txt = f"（{gap}）" if gap else ""
    if r["status"] == PASS:
        return f"满足{gap_txt}。" + (r.get("pass_means") or "达到这个策略的要求") + "。"
    head = f"差一点{gap_txt}，在门槛 10% 以内。" if r["status"] == PARTIAL else f"不满足{gap_txt}。"
    return head + (r.get("fail_means") or "没有达到这个策略的要求") + "。"


def strategy_reasoning(s: dict[str, Any]) -> str:
    """策略结论的一句话理由：观点 + 关键原因（满足的 / 不满足的规则含义）。"""
    res = [r for r in s["results"] if r["status"] != NA]
    ok = [r.get("pass_means") or r["name_en"] for r in res if r["status"] == PASS]
    bad = [r.get("fail_means") or r["name_en"] for r in res if r["status"] == FAIL]
    near = [r.get("fail_means") or r["name_en"] for r in res if r["status"] == PARTIAL]
    v = s["verdict"]
    if v == "na":
        return "数据不足，无法判断"
    if v == "match":
        view = s.get("view_match") or f"符合{s['name']}"
        return f"{view}：" + "；".join(ok) + "。"
    if v == "mismatch":
        view = s.get("view_mismatch") or f"不符合{s['name']}"
        why = "；".join(bad + near)
        return f"{view}：{why}" + (f"。虽然{'；'.join(ok)}" if ok else "") + "。"
    parts = []
    if ok:
        parts.append("优点是" + "；".join(ok))
    if bad or near:
        parts.append("但" + "；".join(bad + near))
    return "部分符合：" + "，".join(parts) + "。"


def verdict(results: list[dict[str, Any]]) -> tuple[str, float, int]:
    scored = [r for r in results if r["status"] != NA]
    n = len(scored)
    score = sum(1.0 if r["status"] == PASS else 0.5 if r["status"] == PARTIAL else 0.0 for r in scored)
    if n < 2:
        return "na", score, n
    if score == n:
        return "match", score, n
    if score >= n / 2:
        return "partial", score, n
    return "mismatch", score, n


def summary_line(results: list[dict[str, Any]], v: str) -> str:
    scored = [r for r in results if r["status"] != NA]
    ok = sum(r["status"] == PASS for r in scored)
    if v == "na":
        return "数据不足"
    misses = [r["name_en"] for r in scored if r["status"] == FAIL]
    near = [r["name_en"] for r in scored if r["status"] == PARTIAL]
    parts = [f"{len(scored)} 条满足 {ok} 条"]
    if misses:
        parts.append("未满足：" + "、".join(misses))
    if near:
        parts.append("接近：" + "、".join(near))
    return "；".join(parts)


def evaluate_all(session: Session, look: MetricLookup) -> list[dict[str, Any]]:
    near = float(strategies_config().get("near_band", 0.1))
    out = []
    for s in list_strategies(session):
        res = [evaluate_criterion(c, look, near) for c in s["criteria"]]
        v, score, n = verdict(res)
        item = {**s, "results": res, "verdict": v, "verdict_label": VERDICT_LABELS[v], "score": score,
                "scored": n, "summary": summary_line(res, v)}
        item["reasoning"] = strategy_reasoning(item)
        out.append(item)
    return out
