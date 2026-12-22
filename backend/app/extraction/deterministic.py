"""抽取管道里不调用 LLM 的步骤：XBRL 分部数字、审计师 / going concern 检查、风险条目切分与匹配。"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.risk_factors import Match, RiskBlock, is_full_list, match_risks, split_risks
from app.config import load_yaml_config
from app.data_sources.sec import SecEdgarProvider
from app.models import (
    Company,
    Filing,
    FilingCheck,
    FilingSection,
    RiskComparison,
    RiskItem,
    Segment,
)
from app.pipeline.filing_text import find_section, make_citation
from app.pipeline import xbrl_segments as xs


# ---------------------------------------------------------------- 分部

def store_segments(session: Session, company: Company, filing: Filing) -> list[Segment]:
    """把该 10-K XBRL 实例中的分部 / 产品 / 地区收入写入 segments（已有则直接返回）。"""
    rows = session.execute(select(Segment).where(Segment.filing_id == filing.id)).scalars().all()
    if rows:
        return list(rows)
    inst_bytes, label_sources = xs.fetch_xbrl_files(company.cik, filing.accession_number)
    if inst_bytes is None or filing.report_date is None:
        return []
    inst = xs.parse_instance(inst_bytes)
    labels: dict[str, str] = {}
    for b in label_sources:
        labels.update(xs.parse_labels(b))
    out = []
    for role, b in xs.choose(inst, filing.report_date):
        for i, m in enumerate(b.members):
            def series(d: dict[date, xs.Fact]) -> dict[str, Any]:
                return {f.end.isoformat(): {"value": f.value, "period_start": f.start.isoformat(),
                                            "period_end": f.end.isoformat(), "concept": f.concept,
                                            "context": f.context} for f in d.values() if xs._annual(f)}
            values = {"revenue": series(b.revenue.get(m, {})),
                      "operating_income": series(b.operating_income.get(m, {})),
                      "complete_partition": b.complete}
            seg = Segment(company_id=company.id, filing_id=filing.id, axis=b.axis, role=role, member=m,
                          name=xs.member_label(m, labels), seq=i, values=values, source="sec_xbrl")
            session.add(seg)
            out.append(seg)
    session.commit()
    return out


# ---------------------------------------------------------------- 审计师 / going concern

_GC = re.compile(r"going concern", re.I)
_SD = re.compile(r"substantial doubt", re.I)
_NONE = re.compile(r"^(none|not applicable)\.?$", re.I)


def lookback_years() -> int:
    return int(load_yaml_config("thresholds")["red_flags"].get("auditor_change_lookback_years", 3))


def filing_check(session: Session, company: Company, filing: Filing, sections: dict[str, FilingSection],
                 submissions: dict[str, Any] | None) -> FilingCheck:
    row = session.execute(select(FilingCheck).where(FilingCheck.filing_id == filing.id)).scalar_one_or_none()
    if row is not None:
        return row
    row = FilingCheck(filing_id=filing.id)
    # 审计师（dei，来自 XBRL 实例）
    inst_bytes, _ = xs.fetch_xbrl_files(company.cik, filing.accession_number)
    if inst_bytes is not None:
        dei = xs.parse_instance(inst_bytes).dei
        row.auditor_name = dei.get("AuditorName")
        row.auditor_firm_id = dei.get("AuditorFirmId")
        row.auditor_location = dei.get("AuditorLocation")
    # Item 9
    item9 = find_section(sections, "9")
    if item9 is not None:
        texts = [p["text"] for p in item9.paragraphs]
        row.item9 = {"none": len(texts) <= 2 and any(_NONE.match(t.strip()) for t in texts) or not texts,
                     "citations": [make_citation(filing, company, item9, p["n"]) for p in item9.paragraphs[:3]]}
    # going concern：只看 Item 7 和 Item 8（风险因素里的假设性表述不算）
    hits = []
    for item in ("7", "8"):
        sec = find_section(sections, item)
        if sec is None:
            continue
        for p in sec.paragraphs:
            if _GC.search(p["text"]) and _SD.search(p["text"]):
                hits.append(make_citation(filing, company, sec, p["n"]))
    row.going_concern = hits
    # 8-K Item 4.01（Changes in Registrant's Certifying Accountant）
    if submissions is not None:
        since = filing.filing_date - timedelta(days=365 * lookback_years())
        recent = submissions.get("filings", {}).get("recent", {})
        found = []
        for i, form in enumerate(recent.get("form", [])):
            if not form.startswith("8-K"):
                continue
            fd = date.fromisoformat(recent["filingDate"][i])
            items = str(recent.get("items", [""] * (i + 1))[i] or "")
            if since <= fd <= filing.filing_date and "4.01" in items.split(","):
                acc = recent["accessionNumber"][i]
                found.append({"accession": acc, "filing_date": fd.isoformat(), "form": form, "items": items,
                              "url": f"https://www.sec.gov/Archives/edgar/data/{int(company.cik)}/"
                                     f"{acc.replace('-', '')}/{recent['primaryDocument'][i]}"})
        row.auditor_8k = found
    session.add(row)
    session.commit()
    return row


def company_submissions(company: Company) -> dict[str, Any] | None:
    try:
        return SecEdgarProvider().submissions(company.cik)
    except Exception:  # noqa: BLE001 — 拿不到时 8-K 检查记为 None（界面显示原因），不影响其他步骤
        return None


# ---------------------------------------------------------------- 风险条目

def store_risk_items(session: Session, company: Company, filing: Filing, section: FilingSection
                     ) -> tuple[list[RiskBlock], dict[int, RiskItem]]:
    blocks = split_risks(section.paragraphs)
    rows = {r.seq: r for r in session.execute(select(RiskItem).where(RiskItem.filing_id == filing.id)).scalars()}
    if not rows:
        for b in blocks:
            r = RiskItem(company_id=company.id, filing_id=filing.id, item_key=section.item_key, seq=b.seq,
                         heading=b.heading, category=b.category, para_start=b.para_start, para_end=b.para_end,
                         text_hash=b.text_hash)
            session.add(r)
            rows[b.seq] = r
        session.commit()
    return blocks, rows


def store_comparison(session: Session, company: Company, filing: Filing, prior: Filing, new_blocks: list[RiskBlock],
                     old_blocks: list[RiskBlock], new_rows: dict[int, RiskItem], old_rows: dict[int, RiskItem],
                     full_list: bool | None = None) -> tuple[list[Match], dict[tuple, RiskComparison]]:
    if full_list is None:
        full_list = True if filing.form.startswith("10-K") else is_full_list(new_blocks, old_blocks)
    matches = match_risks(new_blocks, old_blocks, full_list=full_list, embedder=risk_embedder(session))
    existing = session.execute(select(RiskComparison).where(RiskComparison.filing_id == filing.id,
                                                            RiskComparison.prior_filing_id == prior.id)).scalars().all()
    by_key: dict[tuple, RiskComparison] = {}
    id_to_seq_new = {r.id: s for s, r in new_rows.items()}
    id_to_seq_old = {r.id: s for s, r in old_rows.items()}
    wanted = {(m.new.seq if m.new else None, m.old.seq if m.old else None) for m in matches}
    if existing:
        for c in existing:
            by_key[(id_to_seq_new.get(c.risk_item_id), id_to_seq_old.get(c.prior_risk_item_id))] = c
        if set(by_key) == wanted:
            return matches, by_key
        # 匹配结果变了（例如启用了语义配对或改了阈值）：按新结果重建
        for c in existing:
            session.delete(c)
        session.flush()
        by_key = {}
    for m in matches:
        c = RiskComparison(company_id=company.id, filing_id=filing.id, prior_filing_id=prior.id,
                           risk_item_id=new_rows[m.new.seq].id if m.new else None,
                           prior_risk_item_id=old_rows[m.old.seq].id if m.old else None,
                           status=m.status, heading_similarity=m.heading_similarity,
                           text_similarity=m.text_similarity, method=m.method,
                           semantic_similarity=m.semantic_similarity)
        session.add(c)
        by_key[(m.new.seq if m.new else None, m.old.seq if m.old else None)] = c
    session.commit()
    return matches, by_key


def risk_embedder(session: Session):
    """风险条目第二轮语义配对用的 embedding。Ollama 不可用时返回 None 向量，match_risks 只用文字相似度，不中断流水线。"""
    from app.llm.embeddings import EmbeddingUnavailable, cached_embedder, settings
    if not settings().get("model"):
        return None
    embed = cached_embedder(session)

    def safe(texts):
        try:
            return embed(texts)
        except EmbeddingUnavailable as e:
            print(f"  （本地 embedding 不可用，风险条目只按文字相似度匹配：{e}）")
            return None
    return safe
