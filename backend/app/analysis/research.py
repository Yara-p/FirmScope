"""公司信息 tab 的文本抽取部分（SPEC 8.3 第 1、2、3、6 点）：只读已入库结果，不调用 LLM。

业务板块的数字在这里由 XBRL 值计算（占比、同比、分部利润率），公式写在返回值里；LLM 只提供文字说明。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_sources.sec import filing_url
from app.llm.service import pause_state
from app.models import (
    Company,
    CompanyProfile,
    CompanySummary,
    ExtractionJob,
    Filing,
    MdnaItem,
    MetricValue,
    RiskComparison,
    RiskItem,
    Segment,
)

RISK_STATUS_LABELS = {
    "new": "新增", "intensified": "措辞加重", "softened": "措辞减轻", "neutral": "措辞调整",
    "modified": "有改动（待判断）", "continued": "延续", "removed": "删除",
}
AXIS_LABELS = {
    "us-gaap:StatementBusinessSegmentsAxis": "报告分部（Segment）",
    "srt:ProductOrServiceAxis": "产品 / 服务（Product or Service）",
    "srt:StatementGeographicalAxis": "地区（Geography）",
    "llm:segment_note": "分部附注（LLM 抽取，待核对）",
}


def _filing(f: Filing | None, company: Company) -> dict[str, Any] | None:
    if f is None:
        return None
    return {"accession": f.accession_number, "form": f.form, "filing_date": f.filing_date.isoformat(),
            "report_date": f.report_date.isoformat() if f.report_date else None, "fiscal_year": f.fiscal_year,
            "fiscal_period": f.fiscal_period, "url": f.url or filing_url(company.cik, f.accession_number)}


def _latest_10k(session: Session, company: Company) -> Filing | None:
    return session.execute(select(Filing).where(Filing.company_id == company.id, Filing.form == "10-K")
                           .order_by(Filing.filing_date.desc()).limit(1)).scalar_one_or_none()


def _not_extracted(company: Company) -> str:
    return "暂无数据：尚未用 AI 整理（点页面上方的「AI 抽取」）"


# ---------------------------------------------------------------- 业务板块

def _series(seg: Segment, key: str) -> list[tuple[str, dict[str, Any]]]:
    return sorted((seg.values.get(key) or {}).items())


def _segments(session: Session, company: Company, filing: Filing) -> dict[str, Any]:
    rows = session.execute(select(Segment).where(Segment.filing_id == filing.id).order_by(Segment.seq)).scalars().all()
    if not rows:
        return {"unavailable_reason": _not_extracted(company)}
    out: dict[str, Any] = {"filing": _filing(filing, company)}
    for role in ("primary", "product", "geography"):
        segs = [s for s in rows if s.role == role]
        if not segs:
            continue
        period_end = filing.report_date.isoformat() if filing.report_date else None
        cur_total = sum((s.values.get("revenue") or {}).get(period_end, {}).get("value") or 0 for s in segs)
        complete = all(s.values.get("complete_partition", True) for s in segs)
        items = []
        for s in segs:
            rev = _series(s, "revenue")
            oi = dict(_series(s, "operating_income"))
            cur = (s.values.get("revenue") or {}).get(period_end)
            prev = rev[-2][1] if len(rev) >= 2 and rev[-1][0] == period_end else None
            item: dict[str, Any] = {
                "name": s.name, "member": s.member, "source": s.source,
                "revenue": cur, "revenue_prev": prev,
                "share": ({"value": cur["value"] / cur_total, "formula": "该项 Revenue / 各项合计（= 合并 Revenue）"}
                          if cur and cur_total and complete else
                          {"value": None, "unavailable_reason": "成员加总不等于合并 Revenue，占比不计算"}),
                "yoy": ({"value": cur["value"] / prev["value"] - 1, "formula": "本期 / 上年 − 1"}
                        if cur and prev and prev["value"] > 0 else
                        {"value": None, "unavailable_reason": "缺少上年同口径数据"}),
                "history": [{"period_end": k, "value": v["value"]} for k, v in rev],
                "description": s.description if s.source == "sec_xbrl" else None,
            }
            cur_oi = oi.get(period_end)
            if cur_oi and cur:
                item["operating_income"] = cur_oi
                item["margin"] = {"value": cur_oi["value"] / cur["value"] if cur["value"] else None,
                                  "formula": "分部 Operating Income / 分部 Revenue"}
            else:
                item["margin"] = {"value": None,
                                  "unavailable_reason": "XBRL 未按该维度披露 Operating Income" if role != "primary"
                                  or s.axis != "us-gaap:StatementBusinessSegmentsAxis"
                                  else "XBRL 缺少该分部的 Operating Income"}
            if s.source == "llm":
                item["needs_review"] = True
                item["llm_values"] = s.values
            items.append(item)
        out[role] = {"axis": segs[0].axis, "axis_label": AXIS_LABELS.get(segs[0].axis, segs[0].axis),
                     "period_end": period_end, "complete": complete, "items": items,
                     "source": segs[0].source}
    return out


# ---------------------------------------------------------------- 风险因素

def _risk_entry(item: RiskItem | None, comp: RiskComparison | None, filing_of: dict[int, Filing],
                company: Company) -> dict[str, Any]:
    status = comp.status if comp else "new"
    summary = (item.summary if item is not None else None) or {}
    change = comp.change if comp is not None else None
    if item is None and comp is not None and comp.status == "removed":
        summary = change or {}
    src = item if item is not None else None
    return {
        "status": status, "status_label": RISK_STATUS_LABELS.get(status, status),
        "method": comp.method if comp else "rule",
        "heading": src.heading if src else None,
        "category": summary.get("category"),
        "filing_category": src.category if src else None,
        "title": summary.get("title"),
        "importance": summary.get("importance"),
        "summary": summary.get("text"),
        "summary_citations": summary.get("citations", []),
        "change": change.get("text") if change and status != "removed" else None,
        "change_citations": change.get("citations", []) if change and status != "removed" else [],
        "citation_missing": bool(summary.get("citation_missing")) if summary else None,
        "paragraphs": [src.para_start, src.para_end] if src else None,
        "similarity": {"heading": comp.heading_similarity, "text": comp.text_similarity} if comp else None,
        "filing": _filing(filing_of.get(src.filing_id), company) if src else None,
        "item_id": comp.risk_item_id if comp else (item.id if item is not None else None),
        "prior_item_id": comp.prior_risk_item_id if comp else None,
    }


def _comparison(session: Session, company: Company, filing: Filing, only_changes: bool) -> dict[str, Any] | None:
    comps = session.execute(select(RiskComparison).where(RiskComparison.filing_id == filing.id)).scalars().all()
    if not comps:
        return None
    prior = session.get(Filing, comps[0].prior_filing_id)
    ids = {c.risk_item_id for c in comps} | {c.prior_risk_item_id for c in comps}
    items = {r.id: r for r in session.execute(select(RiskItem).where(RiskItem.id.in_(ids))).scalars()}
    filing_of = {filing.id: filing, prior.id: prior}
    entries = []
    for c in comps:
        it = items.get(c.risk_item_id) if c.risk_item_id else None
        if c.status == "removed":
            old = items.get(c.prior_risk_item_id)
            e = _risk_entry(None, c, filing_of, company)
            e["heading"] = old.heading if old else None
            e["filing_category"] = old.category if old else None
            e["filing"] = _filing(prior, company)
            e["paragraphs"] = [old.para_start, old.para_end] if old else None
            e["summary_citations"] = (c.change or {}).get("citations", [])
            e["category"] = (c.change or {}).get("category") or (
                (old.summary or {}).get("category") if old and old.summary else None)
            entries.append((10_000 + (old.seq if old else 0), e))
            continue
        if only_changes and c.status == "continued":
            continue
        e = _risk_entry(it, c, filing_of, company)
        old = items.get(c.prior_risk_item_id) if c.prior_risk_item_id else None
        if e["summary"] is None and old is not None and old.summary:
            # 10-Q 中与 10-K 匹配上的条目不再单独概括：沿用 10-K 条目的概要，引用仍指向 10-K 原文
            e["summary"] = old.summary.get("text")
            e["title"] = old.summary.get("title")
            e["importance"] = old.summary.get("importance")
            e["summary_citations"] = old.summary.get("citations", [])
            e["category"] = e["category"] or old.summary.get("category")
            e["citation_missing"] = bool(old.summary.get("citation_missing"))
            e["summary_from"] = _filing(prior, company)
        entries.append((it.seq if it else 0, e))
    entries.sort(key=lambda x: x[0])
    counts: dict[str, int] = {}
    for c in comps:
        counts[c.status] = counts.get(c.status, 0) + 1
    return {"filing": _filing(filing, company), "prior_filing": _filing(prior, company),
            "counts": {RISK_STATUS_LABELS.get(k, k): v for k, v in counts.items()},
            "items": [e for _, e in entries]}


def _risks(session: Session, company: Company, filing: Filing) -> dict[str, Any]:
    rows = session.execute(select(RiskItem).where(RiskItem.filing_id == filing.id).order_by(RiskItem.seq)
                           ).scalars().all()
    if not rows:
        return {"unavailable_reason": _not_extracted(company)}
    annual = _comparison(session, company, filing, only_changes=False)
    if annual is None:
        annual = {"filing": _filing(filing, company), "prior_filing": None, "counts": {},
                  "items": [_risk_entry(r, None, {filing.id: filing}, company) for r in rows],
                  "note": "没有上一份 10-K 可对比"}
    q = session.execute(select(Filing).where(Filing.company_id == company.id, Filing.form == "10-Q",
                                             Filing.filing_date > filing.filing_date)
                        .order_by(Filing.filing_date.desc()).limit(1)).scalar_one_or_none()
    quarterly = _comparison(session, company, q, only_changes=True) if q is not None else None
    return {"annual": annual, "quarterly": quarterly, "merged": merge_risks(annual, quarterly),
            "quarterly_note": None if q is not None else "最新 10-K 之后还没有 10-Q"}


def merge_risks(annual: dict[str, Any], quarterly: dict[str, Any] | None) -> list[dict[str, Any]]:
    """用户 2026-12-03：风险因素与变化合并成一个列表。
    每条 = 最新 10-K 的条目（含较上年的变化）；之后 10-Q 对同一条目的变化挂在 quarter 上；
    10-Q 里新出现的条目单独加入（quarter.status = new）。"""
    out = [dict(e) for e in annual["items"]]
    by_id = {e["item_id"]: e for e in out if e.get("item_id") and e["status"] != "removed"}
    if quarterly is None:
        return out
    qf = quarterly["filing"]
    for q in quarterly["items"]:
        info = {"status": q["status"], "status_label": q["status_label"], "change": q["change"], "filing": qf}
        target = by_id.get(q.get("prior_item_id")) if q.get("prior_item_id") else None
        if target is not None:
            target["quarter"] = info
        elif q["status"] == "new":
            out.append({**q, "status": "continued", "status_label": "", "change": None, "quarter": info})
    return out


# ---------------------------------------------------------------- 未来战略

def _strategy(session: Session, company: Company, filing: Filing) -> dict[str, Any]:
    items = session.execute(select(MdnaItem).where(MdnaItem.filing_id == filing.id).order_by(MdnaItem.seq)
                            ).scalars().all()
    if not items:
        return {"unavailable_reason": _not_extracted(company)}

    def pack(kind: str) -> list[dict[str, Any]]:
        return [{"seq": i.seq, **i.data} for i in items if i.kind == kind]

    return {"filing": _filing(filing, company), "priorities": pack("priority"), "outlook": pack("outlook")}


# ---------------------------------------------------------------- 财务小结 / 综合总结

def _summary_texts(data: dict[str, Any]) -> list[str]:
    out = [data.get("headline") or "", data.get("verdict_reason") or ""]
    for k in ("points", "strengths", "concerns", "watch"):
        out += [x.get("text") or "" for x in data.get(k) or []] + [x.get("title") or "" for x in data.get(k) or []]
    for g in (data.get("groups") or {}).values():
        out += [g.get("conclusion") or "", *(g.get("reasons") or [])]
    for f in (data.get("red_flags") or {}).values():
        out += [f.get("reasoning") or "", f.get("impact") or ""]
    return out


def summary_values(session: Session, company: Company, fy: int, keys: set[tuple[str, str | None]]) -> dict[str, Any]:
    """占位符 → XBRL 指标值。{id} = 该财年值；{id:yoy} = 较上年变化；{id:FY2024} = 指定财年值。数字只来自 metric_values。
    估值类（股价口径）指标只有当前值，取公司信息接口同一口径的计算结果（最新股价 + 最新财务数据）。"""
    from app.analysis.company_info import VALUATION_CARDS, _change, build_company_info
    from app.analysis.metrics import load_metric_defs

    price_cards: dict[str, Any] = {}
    if {k for k, _ in keys} & set(VALUATION_CARDS):
        price_cards = {c["metric_id"]: c for c in build_company_info(session, company).get("cards") or []
                       if c.get("period_type") == "PRICE"}

    defs = load_metric_defs()
    ids = {k for k, _ in keys}
    rows = {(r.metric_id, r.fiscal_year): r for r in session.execute(select(MetricValue).where(
        MetricValue.company_id == company.id, MetricValue.period_type == "FY",
        MetricValue.metric_id.in_(ids))).scalars()}
    out: dict[str, Any] = {}
    for mid, mod in keys:
        d = defs.get(mid)
        if d is None:
            continue
        key = mid if mod is None else f"{mid}:{mod}"
        base = {"metric_id": mid, "name_en": d["name_en"], "unit": d["unit"]}
        if mid in price_cards:
            cur = price_cards[mid].get("current") or {}
            out[key] = {**base, "kind": "value", "fiscal_year": None, "label": cur.get("label"),
                        "value": cur.get("value"), "unavailable_reason": cur.get("unavailable_reason")}
            continue
        if mod == "yoy":
            cur, prev = rows.get((mid, fy)), rows.get((mid, fy - 1))
            out[key] = {**base, "kind": "change", "fiscal_year": fy, "base_fiscal_year": fy - 1,
                        "change": _change(cur.value if cur else None, prev.value if prev else None, d["unit"])}
        else:
            y = fy if mod is None else int(mod[2:])
            r = rows.get((mid, y))
            out[key] = {**base, "kind": "value", "fiscal_year": y, "value": r.value if r else None,
                        "unavailable_reason": (r.unavailable_reason if r else f"未计算（FY{y}）")}
    return out


def _summaries(session: Session, company: Company, filing: Filing) -> dict[str, Any]:
    from app.extraction.summaries import placeholders

    rows = {r.kind: r for r in session.execute(select(CompanySummary).where(
        CompanySummary.filing_id == filing.id)).scalars()}
    out: dict[str, Any] = {}
    for kind in ("financial", "overall"):
        r = rows.get(kind)
        if r is None:
            out[kind] = {"unavailable_reason": _not_extracted(company)}
            continue
        data = {k: v for k, v in r.data.items() if k != "rejected"}
        fy = data.get("fiscal_year") or filing.fiscal_year
        data["values"] = summary_values(session, company, fy, placeholders(_summary_texts(data)))
        data["filing"] = _filing(filing, company)
        out[kind] = data
    return out


# ---------------------------------------------------------------- 汇总

def build_research(session: Session, company: Company) -> dict[str, Any]:
    filing = _latest_10k(session, company)
    jobs = session.execute(select(ExtractionJob).where(ExtractionJob.company_id == company.id)).scalars().all()
    status = {
        "jobs": [{"task": j.task, "filing_id": j.filing_id, "status": j.status, "error": j.error} for j in jobs],
        "pause": pause_state(session),
        "command": f"python -m app.pipeline.extract {company.ticker}",
    }
    if filing is None:
        reason = "暂无数据：没有 10-K"
        return {"status": status, "profile": {"unavailable_reason": reason}, "segments": {"unavailable_reason": reason},
                "risks": {"unavailable_reason": reason}, "strategy": {"unavailable_reason": reason},
                "summaries": {"financial": {"unavailable_reason": reason}, "overall": {"unavailable_reason": reason}}}
    prof = session.execute(select(CompanyProfile).where(CompanyProfile.filing_id == filing.id)).scalar_one_or_none()
    profile = ({**prof.data, "filing": _filing(filing, company)} if prof is not None
               else {"unavailable_reason": _not_extracted(company)})
    return {"status": status, "profile": profile, "segments": _segments(session, company, filing),
            "risks": _risks(session, company, filing), "strategy": _strategy(session, company, filing),
            "summaries": _summaries(session, company, filing)}
