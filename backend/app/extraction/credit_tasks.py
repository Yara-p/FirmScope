"""阶段 7 的 LLM 抽取（用户 2026-12-06：按公司手动触发，省额度）。

1. extract_debt_terms：10-K 债务附注 + MD&A 流动性段落 → 每只债券的优先级 / 发行主体 / 担保、授信说明、
   公司自己披露的评级；前两层（XBRL、表格）都没有逐只清单时，才让 LLM 列出债券（数字标“待核对”）。
2. extract_covenants：上面的材料 + 10-K 附件里的信贷协议和契约（按关键词挑段落）→ 维持型 / 发生型契约、
   控制权变更回售、赎回条款、结构性次级。契约阈值是 LLM 从合同读出的数字，needs_review 恒为 True。

每条输出都要 citations，程序核对后换成完整出处（附件引用指向附件 URL）。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

from lxml import html as lxml_html
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.data_sources.sec import get_sec_client
from app.extraction.common import SYSTEM_PROMPT, Bundle, CitationStats, resolve_entry
from app.extraction.tasks import PROMPT_VERSIONS, TaskSpec, _arr, _cite_meta, _obj, _STR
from app.llm.service import TaskResult
from app.models import Bond, Company, Covenant, Filing, FilingSection, Rating
from app.pipeline.filing_text import ensure_sections, find_section, text_fragment

PROMPT_VERSIONS.update({"extract_debt_terms": "debtterms-v1", "extract_covenants": "covenants-v1"})

EXHIBIT_PARSER = "exhibit-1"
SENIORITY = ["secured", "senior_unsecured", "subordinated", "unknown"]
COVENANT_KINDS = ["maintenance", "incurrence", "change_of_control", "call", "structural_subordination", "security",
                  "other"]
COVENANT_METRICS = ["leverage", "secured_leverage", "interest_coverage", "other", "none"]

_NOTE_HEAD = re.compile(r"^(?:note\s+\d+\s*[–—:.\-]?\s*|\d{1,2}\.\s+)(.{2,80})$", re.I)
_DEBT_HEAD = re.compile(r"debt|borrowings|notes payable|credit facilit|financing arrangements|indebtedness", re.I)
_LIQ = re.compile(r"liquidity|credit facilit|revolving|credit rating|rated|moody|standard & poor|s&p|fitch|"
                  r"covenant|commercial paper|indebtedness|senior notes|maturit|refinanc", re.I)


def debt_note_range(section: FilingSection) -> tuple[int, int] | None:
    """Item 8 中债务附注（如 “9. Total Debt”、“Note 10 – Debt”）的段落范围。"""
    start = None
    for p in section.paragraphs:
        t = p["text"].strip()
        m = _NOTE_HEAD.match(t) if len(t) < 90 else None
        if start is None and m and _DEBT_HEAD.search(m.group(1)) and not re.search(r"securities|investments", t, re.I):
            start = p["n"]
        elif start is not None and m and p["n"] > start + 1:
            return start, p["n"] - 1
    if start is None:
        return None
    return start, min(start + 120, section.paragraphs[-1]["n"])


def _subset(section: FilingSection, keep: set[int]) -> FilingSection:
    """只含部分段落的临时副本（不入库），段落号保持原样，引用仍按原文段落号核对。"""
    return FilingSection(filing_id=section.filing_id, item_key=section.item_key, part=section.part, item=section.item,
                         title=section.title, paragraphs=[p for p in section.paragraphs if p["n"] in keep],
                         text_hash=section.text_hash, parser=section.parser)


def liquidity_paragraphs(item7: FilingSection, limit_chars: int = 30000) -> set[int]:
    keep: set[int] = set()
    size = 0
    for p in item7.paragraphs:
        if _LIQ.search(p["text"]):
            if size + len(p["text"]) > limit_chars:
                break
            keep.add(p["n"])
            size += len(p["text"])
    return keep


def base_bundle(session: Session, company: Company, filing: Filing) -> tuple[Bundle, bool]:
    """债务附注（材料 A）+ MD&A 流动性段落（材料 B）。返回 (bundle, 是否找到债务附注)。"""
    secs = ensure_sections(session, filing)
    bundle = Bundle(company)
    found = False
    item8 = find_section(secs, "8")
    if item8 is not None:
        rng = debt_note_range(item8)
        if rng is not None:
            bundle.add(filing, item8, rng, label=f"{filing.form} {filing.fiscal_year or ''} Item 8 债务附注".strip())
            found = True
    item7 = find_section(secs, "7")
    if item7 is not None:
        keep = liquidity_paragraphs(item7)
        if keep:
            bundle.add(filing, _subset(item7, keep), None,
                       label=f"{filing.form} {filing.fiscal_year or ''} Item 7 流动性与资本来源（节选）".strip())
    return bundle, found


# ---------------------------------------------------------------- 附件（信贷协议、契约）


@dataclass
class Exhibit:
    number: str
    description: str
    url: str


def list_exhibits(html: str) -> list[Exhibit]:
    """10-K 附件索引里带链接的行：(编号, 描述, SEC 链接)。"""
    doc = lxml_html.fromstring(html.encode("utf-8", "replace"))
    out: list[Exhibit] = []
    seen = set()
    for tr in doc.iter("tr"):
        links = [a.get("href", "") for a in tr.iter("a") if "sec.gov/Archives" in (a.get("href") or "")
                 or (a.get("href") or "").startswith("/Archives")]
        if not links:
            continue
        cells = [re.sub(r"\s+", " ", td.text_content()).strip() for td in tr.iter("td")]
        cells = [c for c in cells if c]
        if len(cells) < 2:
            continue
        number = cells[0]
        desc = max(cells[1:], key=len)
        url = links[0] if links[0].startswith("http") else "https://www.sec.gov" + links[0]
        if url in seen:
            continue
        seen.add(url)
        out.append(Exhibit(number, desc[:400], url))
    return out


def pick_exhibits(exhibits: list[Exhibit], max_indentures: int = 2) -> list[Exhibit]:
    """最新的信贷协议（附件索引里最后一份 Credit Agreement）+ 最近的几份基础契约（Indenture，非 Supplemental）。"""
    credit = [e for e in exhibits if re.search(r"credit agreement|credit facility|loan agreement", e.description, re.I)
              and not re.search(r"guarantee|security agreement|pledge", e.description[:60], re.I)]
    base = [e for e in exhibits if re.search(r"\bindenture\b", e.description, re.I)
            and not re.search(r"supplemental|form of|officer", e.description, re.I)]
    picked = credit[-1:] + base[-max_indentures:]
    return picked


_COV_WORDS = re.compile(
    r"change of control|optional redemption|make-whole|redemption price|limitation on (liens|indebtedness|debt|"
    r"restricted payments|sale and leaseback)|restricted payments|consolidated leverage|leverage ratio|"
    r"interest coverage|fixed charge coverage|financial covenant|shall not permit|merger, consolidation|"
    r"consolidation, merger|events of default|guarantee|secured by|collateral|ranks? (equally|senior|junior)|"
    r"structurally subordinated|pari passu", re.I)


def exhibit_paragraphs(raw: bytes) -> list[dict[str, Any]]:
    text = raw.decode("utf-8", "replace")
    if "<html" in text[:2000].lower() or "<p" in text[:5000].lower() or "<div" in text[:5000].lower():
        text = re.sub(r"(?i)<\s*(br|/p|/div|/tr|/li|/h\d)\s*/?>", "\n\n", text)
        try:
            text = lxml_html.fromstring(text.encode("utf-8", "replace")).text_content()
        except Exception:  # noqa: BLE001
            text = re.sub(r"<[^>]+>", " ", text)
    blocks = [re.sub(r"\s+", " ", b.replace("\xa0", " ")).strip() for b in re.split(r"\n\s*\n", text)]
    blocks = [b for b in blocks if len(b) >= 25]
    return [{"n": i, "text": b, "bold": False} for i, b in enumerate(blocks, 1)]


def ensure_exhibit_section(session: Session, filing: Filing, ex: Exhibit) -> FilingSection:
    key = "ex:" + hashlib.sha1(ex.url.encode()).hexdigest()[:12]
    row = session.scalars(select(FilingSection).where(FilingSection.filing_id == filing.id,
                                                      FilingSection.item_key == key)).first()
    if row is not None:
        return row
    raw = get_sec_client().get_bytes(ex.url, cache_key=f"exhibits/{key[3:]}{'.txt' if ex.url.endswith('.txt') else '.htm'}",
                                     max_age_seconds=None)
    paras = exhibit_paragraphs(raw)
    title = f"EX-{ex.number} {ex.description}"[:300] + f" || {ex.url}"
    row = FilingSection(filing_id=filing.id, item_key=key, part=None, item="EX", title=title, paragraphs=paras,
                        text_hash=hashlib.sha256("\n".join(p["text"] for p in paras).encode()).hexdigest(),
                        parser=EXHIBIT_PARSER)
    session.add(row)
    session.commit()
    return row


def covenant_paragraphs(section: FilingSection, limit_chars: int = 25000) -> set[int]:
    keep: set[int] = set()
    size = 0
    paras = section.paragraphs
    for i, p in enumerate(paras):
        if _COV_WORDS.search(p["text"]):
            for q in paras[i:i + 2]:
                if q["n"] not in keep:
                    keep.add(q["n"])
                    size += len(q["text"])
            if size > limit_chars:
                break
    return keep


def exhibit_url(section: FilingSection) -> str | None:
    return section.title.split(" || ")[-1] if " || " in section.title else None


def fix_exhibit_citations(entry: dict[str, Any], bundle: Bundle) -> dict[str, Any]:
    """附件段落的引用：链接改成附件本身，标签写附件编号。"""
    by_key = {m.section.item_key: m.section for m in bundle.materials}
    for c in entry.get("citations", []):
        sec = by_key.get(c.get("item_key", ""))
        if sec is not None and sec.item == "EX":
            url = exhibit_url(sec)
            if url:
                p = next((x for x in sec.paragraphs if x["n"] == c["paragraph"]), None)
                c["url"] = url
                c["url_fragment"] = url + (text_fragment(p["text"]) if p else "")
                c["item_label"] = sec.title.split(" || ")[0][:80]
    return entry


# ---------------------------------------------------------------- 1. 债务条款


def _bond_list_text(bonds: list[Bond]) -> str:
    lines = []
    for i, b in enumerate(bonds, 1):
        issuer = f"（{b.issuer}）" if b.issuer else ""
        lines.append(f"{i}. {b.name}{issuer}")
    return "\n".join(lines)


def debt_terms_spec(session: Session, company: Company, filing: Filing, bonds: list[Bond]) -> TaskSpec | None:
    bundle, found = base_bundle(session, company, filing)
    if not bundle.materials:
        return None
    cite = {"citations": {"type": "array", "maxItems": 3, "items": _obj({"ref": _STR, "quote": _STR})}}
    bond_item = _obj({"index": {"type": "integer"}, "seniority": {"type": "string", "enum": SENIORITY},
                      "issuer": _STR, "guaranteed_by": _STR, **cite})
    extra_item = _obj({"name": _STR, "coupon_pct": {"type": ["number", "null"]},
                       "maturity_year": {"type": ["integer", "null"]},
                       "principal_usd": {"type": ["number", "null"]},
                       "seniority": {"type": "string", "enum": SENIORITY}, "issuer": _STR, **cite})
    rating_item = _obj({"agency": _STR, "rating": _STR, "outlook": _STR, "scope": _STR, **cite})
    schema = _obj({
        "bonds": _arr(bond_item),
        "extra_instruments": _arr(extra_item, 40),
        "revolver": _obj({"summary": _STR, **cite}),
        "ratings": _arr(rating_item, 8),
        "structure_note": _obj({"text": _STR, **cite}),
    })
    listed = _bond_list_text(bonds) if bonds else "（程序没能从 XBRL 或表格得到逐只清单）"
    prompt = f"""下面是 {company.name}（{company.ticker}）最新 10-K 的债务附注和 MD&A 流动性段落。

程序已从 XBRL / 债务表格得到这些债券（编号 → 名称（发行主体））：
{listed}

请按原文填写：
1. bonds：对上面每个编号，给出 seniority（secured = 有抵押担保 / senior secured；senior_unsecured；subordinated；
   原文没写清就 unknown）、issuer（发行主体法律实体名，原文没有就空字符串）、guaranteed_by（担保方，没有就空字符串），
   并给出依据。同一类债券可以引用同一段落。
2. extra_instruments：只有在上面没有清单时，才列出原文表格里的各只债券（名称、票息、到期年、本金美元数）；
   有清单时返回空列表。
3. revolver：一句话说明循环信贷 / 授信安排（额度、到期、是否有担保），不写数字也可以；原文没有就空字符串。
4. ratings：原文明确写出的信用评级（机构、评级、展望、适用对象）；原文没写就空列表，不要凭常识补。
5. structure_note：一句话说明债务在集团内由哪些主体发行、是否存在控股公司债务被子公司债务结构性次级的情况；
   原文没有就空字符串。

{bundle.render()}"""

    def apply(session: Session, result: TaskResult, stats: CitationStats) -> None:
        data = result.data
        meta = _cite_meta(stats, result)
        for e in data.get("bonds", []):
            i = e.get("index")
            if not isinstance(i, int) or not 1 <= i <= len(bonds):
                continue
            ent = fix_exhibit_citations(resolve_entry(e, bundle, stats), bundle)
            b = bonds[i - 1]
            b.seniority = e.get("seniority") or "unknown"
            if e.get("issuer") and not b.issuer:
                b.issuer = e["issuer"]
            b.details = {**b.details, "terms": {"guaranteed_by": e.get("guaranteed_by", ""),
                                                "citations": ent["citations"],
                                                "citation_missing": ent["citation_missing"], "llm": True}}
        session.execute(delete(Bond).where(Bond.company_id == company.id, Bond.source == "llm"))
        if not bonds:
            for k, e in enumerate(data.get("extra_instruments", [])):
                ent = fix_exhibit_citations(resolve_entry(e, bundle, stats), bundle)
                cp = e.get("coupon_pct")
                session.add(Bond(company_id=company.id, filing_id=filing.id, seq=1000 + k, key=f"llm:{k}",
                                 name=e.get("name", ""), coupon=cp / 100 if isinstance(cp, (int, float)) else None,
                                 maturity_year=e.get("maturity_year"), principal=e.get("principal_usd"),
                                 seniority=e.get("seniority") or "unknown", issuer=e.get("issuer") or None,
                                 source="llm", needs_review=True, rate_type=None,
                                 details={"citations": ent["citations"], "citation_missing": ent["citation_missing"],
                                          "as_of": filing.report_date.isoformat() if filing.report_date else None}))
        session.execute(delete(Rating).where(Rating.company_id == company.id, Rating.source == "llm"))
        for e in data.get("ratings", []):
            ent = fix_exhibit_citations(resolve_entry(e, bundle, stats), bundle)
            if ent["citation_missing"] or not e.get("rating"):
                continue          # 评级没有可核对的出处就不显示
            session.add(Rating(company_id=company.id, filing_id=filing.id, agency=e.get("agency") or "未说明",
                               rating=e["rating"][:16], outlook=(e.get("outlook") or None), scope=e.get("scope", ""),
                               as_of=filing.filing_date, source="llm", citations=ent["citations"]))
        notes = {}
        for k in ("revolver", "structure_note"):
            e = data.get(k) or {}
            text = e.get("summary") or e.get("text") or ""
            if text:
                ent = fix_exhibit_citations(resolve_entry(e, bundle, stats), bundle)
                notes[k] = {"text": text, "citations": ent["citations"], "citation_missing": ent["citation_missing"]}
        store_notes(session, company, filing, "debt_terms", {"notes": notes, "debt_note_found": found, **meta})

    return TaskSpec("extract_debt_terms", filing, bundle, prompt, schema, apply,
                    note=f"{len(bonds)} 只债券；债务附注{'已' if found else '未'}找到", system=SYSTEM_PROMPT)


# ---------------------------------------------------------------- 2. 条款与保护

COVENANT_SYSTEM = SYSTEM_PROMPT.replace(
    "4. 不写任何财务数字（金额、百分比、增速、倍数）。财务数字由程序从 XBRL 取得；你只描述方向、性质和原因。",
    "4. 不写公司的财务数字（金额、增速等）。唯一例外：契约条款里写明的阈值（如最高杠杆倍数、最低覆盖倍数）"
    "可以填进 threshold 字段，程序会标“待核对”并附原文。")


def covenants_spec(session: Session, company: Company, filing: Filing) -> TaskSpec | None:
    bundle, _ = base_bundle(session, company, filing)
    from app.pipeline.filing_text import fetch_html

    picked: list[str] = []
    try:
        exhibits = pick_exhibits(list_exhibits(fetch_html(filing)))
    except Exception:  # noqa: BLE001 — 附件索引解析失败时只用 10-K 正文
        exhibits = []
    for ex in exhibits:
        try:
            sec = ensure_exhibit_section(session, filing, ex)
        except Exception:  # noqa: BLE001
            continue
        keep = covenant_paragraphs(sec)
        if keep:
            bundle.add(filing, _subset(sec, keep), None, label=f"附件 EX-{ex.number}：{ex.description[:150]}（节选）")
            picked.append(f"EX-{ex.number}")
    if not bundle.materials:
        return None
    cite = {"citations": {"type": "array", "minItems": 1, "maxItems": 3,
                          "items": _obj({"ref": _STR, "quote": _STR})}}
    item = _obj({"kind": {"type": "string", "enum": COVENANT_KINDS}, "title": _STR, "summary": _STR,
                 "applies_to": _STR, "metric": {"type": "string", "enum": COVENANT_METRICS},
                 "threshold": {"type": ["number", "null"]}, "threshold_op": {"type": "string", "enum": ["<=", ">=", ""]},
                 **cite})
    schema = _obj({"covenants": _arr(item, 20)})
    prompt = f"""下面是 {company.name}（{company.ticker}）最新 10-K 的债务附注、MD&A 流动性段落，以及附件里的信贷协议 / 契约节选。

请列出保护债权人的条款，每条一项：
- kind：maintenance（维持型财务契约：定期必须满足的比率，如最高杠杆、最低利息覆盖）；
  incurrence（发生型契约：只有在借新债、分红、回购、出售资产、设定抵押等行为发生时才检验）；
  change_of_control（控制权变更时持有人可按某价格回售）；call（发行人的赎回条款，如 make-whole、按面值赎回的时间）；
  structural_subordination（控股公司债务排在子公司债务之后）；security（抵押 / 担保安排）；other。
- title：短语（中文，保留英文术语）；summary：一两句话说明内容和对债权人的意义；applies_to：适用于哪些债务。
- metric / threshold / threshold_op：只有维持型或发生型财务比率才填（leverage = 总杠杆，secured_leverage = 有担保杠杆，
  interest_coverage = 利息覆盖），threshold 填合同写明的倍数，例如 “not exceed 6.00 to 1.00” → leverage, 6.0, "<="；
  其他条款 metric = none、threshold = null、threshold_op = ""。
- 原文没有的条款不要列；同类条款合并成一条。

{bundle.render()}"""

    def apply(session: Session, result: TaskResult, stats: CitationStats) -> None:
        session.execute(delete(Covenant).where(Covenant.company_id == company.id))
        for i, e in enumerate(result.data.get("covenants", [])):
            ent = fix_exhibit_citations(resolve_entry(e, bundle, stats), bundle)
            if ent["citation_missing"]:
                continue
            thr = e.get("threshold")
            metric = e.get("metric") if e.get("metric") not in ("none", "") else None
            session.add(Covenant(company_id=company.id, filing_id=filing.id, seq=i, kind=e.get("kind", "other"),
                                 title=e.get("title", ""), summary=e.get("summary", ""),
                                 applies_to=e.get("applies_to", ""), metric=metric,
                                 threshold=thr if isinstance(thr, (int, float)) and metric else None,
                                 threshold_op=e.get("threshold_op") or None, needs_review=True,
                                 citations=ent["citations"], llm_cache_id=result.cache.id))
        store_notes(session, company, filing, "covenants", {"exhibits": picked, **_cite_meta(stats, result)})

    return TaskSpec("extract_covenants", filing, bundle, prompt, schema, apply,
                    note=f"附件 {', '.join(picked) or '无'}", system=COVENANT_SYSTEM)


# ---------------------------------------------------------------- 结果元数据


def store_notes(session: Session, company: Company, filing: Filing, kind: str, data: dict[str, Any]) -> None:
    """抽取元数据（引用核对统计、用了哪些附件、授信说明等）存 company_summaries（kind = credit_*）。"""
    from app.models import CompanySummary

    k = f"credit_{kind}"[:16]
    session.execute(delete(CompanySummary).where(CompanySummary.company_id == company.id, CompanySummary.kind == k))
    session.add(CompanySummary(company_id=company.id, filing_id=filing.id, kind=k, data=data,
                               llm_cache_id=data.get("llm_cache_id")))


def load_notes(session: Session, company: Company, kind: str) -> dict[str, Any] | None:
    from app.models import CompanySummary

    row = session.scalars(select(CompanySummary).where(CompanySummary.company_id == company.id,
                                                       CompanySummary.kind == f"credit_{kind}"[:16])
                          .order_by(CompanySummary.created_at.desc())).first()
    return row.data if row else None
