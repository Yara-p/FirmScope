"""文本类红旗（SPEC 第 10 节）：更换审计师、going concern（“管理层指引连续未达成”已随言行对照删除，用户 2026-12-08）。

两条都是确定性检查（10-K 封面 XBRL 的 dei:AuditorName、SEC submissions 中 8-K 的 Item 4.01、
Item 7 / 8 中 "substantial doubt" + "going concern" 关键词）。
没跑过阶段 3 抽取时返回“暂无数据”和原因。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.red_flags import ALERT, OK, UNAVAILABLE, FlagResult
from app.config import load_yaml_config
from app.models import Company, Filing, FilingCheck

NOT_EXTRACTED = "暂无数据：尚未抽取申报文本（在公司信息页点「AI 抽取」）"


def _ten_k_checks(session: Session, company: Company) -> list[tuple[Filing, FilingCheck]]:
    rows = session.execute(
        select(Filing, FilingCheck).join(FilingCheck, FilingCheck.filing_id == Filing.id)
        .where(Filing.company_id == company.id, Filing.form == "10-K").order_by(Filing.filing_date.desc())
    ).all()
    return [(f, c) for f, c in rows]


def _norm_auditor(name: str) -> str:
    return " ".join(name.upper().replace(",", " ").replace(".", " ").replace("&", " AND ").split())


def auditor_change(session: Session, company: Company, fy: int | None) -> FlagResult:
    years = int(load_yaml_config("thresholds")["red_flags"].get("auditor_change_lookback_years", 3))
    name = "更换审计师"
    rule = (f"近 {years} 年内有 8-K Item 4.01（Changes in Registrant's Certifying Accountant）"
            f"或各年 10-K 封面 XBRL 的 AuditorName 不同 → 警示")
    checks = _ten_k_checks(session, company)
    if not checks:
        return FlagResult("auditor_change", name, rule, UNAVAILABLE, NOT_EXTRACTED.format(ticker=company.ticker), fy,
                          source="text_extraction")
    latest_f, latest_c = checks[0]
    auditors = [(f, c.auditor_name) for f, c in checks[:years] if c.auditor_name]
    citations: list[dict[str, Any]] = []
    for f, c in checks[:years]:
        citations.append({"accession": f.accession_number, "form": f.form, "filing_date": f.filing_date.isoformat(),
                          "fiscal_year": f.fiscal_year, "item_label": "封面 XBRL dei:AuditorName",
                          "url": f.url, "value": c.auditor_name})
    eight_k = latest_c.auditor_8k
    for e in eight_k or []:
        citations.append({"accession": e["accession"], "form": e["form"], "filing_date": e["filing_date"],
                          "item_label": "8-K Item 4.01", "url": e["url"]})
    distinct = {_norm_auditor(a) for _, a in auditors}
    parts = "；".join(f"FY{f.fiscal_year} {a}" for f, a in auditors) or "10-K 封面 XBRL 未申报 AuditorName"
    if eight_k:
        return FlagResult("auditor_change", name, rule, ALERT,
                          f"近 {years} 年有 {len(eight_k)} 份 8-K 含 Item 4.01；{parts}", fy, source="text_extraction",
                          citations=citations)
    if len(distinct) > 1:
        return FlagResult("auditor_change", name, rule, ALERT, f"各年审计师不同：{parts}", fy,
                          source="text_extraction", citations=citations)
    if eight_k is None:
        note = "（SEC submissions 未取得，8-K 未检查）"
    else:
        note = f"；近 {years} 年无 8-K Item 4.01"
    if not auditors:
        return FlagResult("auditor_change", name, rule, UNAVAILABLE, f"无法判断：{parts}{note}", fy,
                          source="text_extraction", citations=citations)
    return FlagResult("auditor_change", name, rule, OK, f"审计师未变：{parts}{note}", fy, source="text_extraction",
                      citations=citations)


def going_concern(session: Session, company: Company, fy: int | None) -> FlagResult:
    name = "持续经营（going concern）提示"
    rule = "最新 10-K 的 Item 7 / Item 8 中同一段同时出现 \"substantial doubt\" 和 \"going concern\" → 警示"
    checks = _ten_k_checks(session, company)
    if not checks:
        return FlagResult("going_concern", name, rule, UNAVAILABLE, NOT_EXTRACTED.format(ticker=company.ticker), fy,
                          source="text_extraction")
    f, c = checks[0]
    hits = c.going_concern or []
    if hits:
        return FlagResult("going_concern", name, rule, ALERT,
                          f"FY{f.fiscal_year} 10-K 有 {len(hits)} 段提到对持续经营能力的重大疑虑", fy,
                          source="text_extraction", citations=hits)
    return FlagResult("going_concern", name, rule, OK,
                      f"FY{f.fiscal_year} 10-K 的 Item 7 / 8 中未出现 going concern 疑虑表述（关键词检查）", fy,
                      source="text_extraction",
                      citations=[{"accession": f.accession_number, "form": f.form,
                                  "filing_date": f.filing_date.isoformat(), "fiscal_year": f.fiscal_year,
                                  "item_label": "Item 7 / Item 8", "url": f.url}])


def evaluate_text(session: Session, company: Company, fy: int | None) -> list[FlagResult]:
    return [auditor_change(session, company, fy), going_concern(session, company, fy)]
