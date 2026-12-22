"""申报原文下载、Item 切分、段落编号（SPEC 6.2：只发送需要的 Item）。

- 原文用现有 SEC 客户端下载（限速、本地缓存），不让 edgartools 自己联网。
- Item 切分用 edgartools 的 HTMLParser（section.text()）。它的 markdown() 在部分申报上会截断，所以不用。
- 段落 = text() 中以空行分隔的块；去掉页眉页脚、页码；单独一行的“•”并入下一段。
- 粗体：从 HTML 中找出“整块都是粗体”的块，段落文本与之相同即为粗体（风险因素标题靠它识别）。
- 段落号从 1 开始，写入 filing_sections，是所有引用里的“段落位置”。
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from importlib.metadata import version
from typing import Any
from urllib.parse import quote

from lxml import html as lxml_html
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_sources.sec import filing_url, get_sec_client
from app.models import Company, Filing, FilingSection

# 各任务需要的 Item（10-K 用 Item 号；10-Q 用 part + Item）
TEN_K_ITEMS = ("1", "1A", "7", "8", "9")
TEN_Q_ITEMS = (("II", "1A"), ("I", "2"))

_WS = re.compile(r"\s+")
_NOISE = [
    re.compile(r"^(part\s+[ivx]+)$", re.I),
    re.compile(r"^item\s+\d+[a-c]?\.?$", re.I),
    re.compile(r"^(page\s+)?\d{1,3}$", re.I),
    re.compile(r"^table of contents$", re.I),
    re.compile(r"\|\s*\d{4}\s+form\s+10-[kq]\s*\|\s*\d+$", re.I),     # "Apple Inc. | 2026 Form 10-K | 5"
]
_BULLETS = {"•", "●", "◦", "▪", "-", "–", "·"}


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).replace(" ", " ")
    return _WS.sub(" ", t).strip()


def parser_version() -> str:
    return f"edgartools {version('edgartools')}"


@dataclass
class Section:
    key: str
    part: str | None
    item: str
    title: str
    paragraphs: list[dict[str, Any]] = field(default_factory=list)

    @property
    def text_hash(self) -> str:
        return hashlib.sha256("\n\n".join(p["text"] for p in self.paragraphs).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- 解析

_BLOCK_TAGS = {"p", "div", "td", "li", "h1", "h2", "h3", "h4", "h5", "h6"}
_BOLD_STYLE = re.compile(r"font-weight\s*:\s*(bold|[6-9]00)", re.I)


def _is_bold_el(el: Any) -> bool:
    if not isinstance(el.tag, str):
        return False
    return el.tag.lower() in ("b", "strong") or bool(_BOLD_STYLE.search(el.get("style") or ""))


def _pieces(el: Any, bold: bool) -> list[tuple[str, bool]]:
    """按文档顺序列出 el 内的文字片段及是否粗体。"""
    b = bold or _is_bold_el(el)
    out = [(el.text or "", b)]
    for c in el:
        if isinstance(c.tag, str):
            out += _pieces(c, b)
        out.append((c.tail or "", b))
    return out


@dataclass
class BoldInfo:
    full: set[str] = field(default_factory=set)          # 整块（≥ 90% 字符）粗体的块
    leads: dict[str, str] = field(default_factory=dict)  # 块文本 → 开头的粗体句（标题写在段首的情况）


def bold_blocks(html: str) -> BoldInfo:
    root = lxml_html.fromstring(html.encode("utf-8"))
    info = BoldInfo()
    for el in root.iter():
        if not isinstance(el.tag, str) or el.tag.lower() not in _BLOCK_TAGS:
            continue
        # 只看叶子块（没有块级子元素），避免整页 div 被当成一块
        if any(isinstance(c.tag, str) and c.tag.lower() in _BLOCK_TAGS for c in el.iterdescendants()):
            continue
        pieces = _pieces(el, False)
        total = norm("".join(t for t, _ in pieces))
        if len(total) < 3:
            continue
        bold_len = len(norm("".join(t for t, b in pieces if b)))
        if bold_len >= 0.9 * len(total):
            info.full.add(total)
            continue
        lead = []
        for t, b in pieces:
            if not t.strip():
                lead.append(t)
                continue
            if not b:
                break
            lead.append(t)
        lead_text = norm("".join(lead))
        if len(lead_text) >= 20:
            info.leads[total] = lead_text
    return info


def _is_noise(t: str) -> bool:
    return any(p.search(t) for p in _NOISE)


def split_paragraphs(text: str, bold: BoldInfo) -> list[dict[str, Any]]:
    raw = [norm(b) for b in re.split(r"\n\s*\n", text)]
    paras: list[str] = []
    pending_bullet = False
    for b in raw:
        if not b or _is_noise(b):
            continue
        if b in _BULLETS:
            pending_bullet = True
            continue
        if pending_bullet:
            b = "• " + b
            pending_bullet = False
        paras.append(b)
    out = []
    for i, t in enumerate(paras, 1):
        p: dict[str, Any] = {"n": i, "text": t, "bold": t in bold.full}
        lead = bold.leads.get(t)
        if lead and t.startswith(lead):
            p["bold_lead"] = lead
        out.append(p)
    return out


def parse_sections(html: str, form: str) -> list[Section]:
    from edgar.documents import HTMLParser, ParserConfig

    base_form = "10-K" if form.startswith("10-K") else "10-Q"
    doc = HTMLParser(ParserConfig(form=base_form)).parse(html)
    bold = bold_blocks(html)
    out = []
    for key, sec in doc.sections.items():
        if not sec.item:
            continue
        paras = split_paragraphs(sec.text(), bold)
        title = paras[0]["text"] if paras else sec.title
        # 第一段是 Item 标题本身，去掉后重新编号
        if paras and re.match(r"^item\s+\d+[a-c]?\b", paras[0]["text"], re.I):
            paras = [{**p, "n": i} for i, p in enumerate(paras[1:], 1)]
        out.append(Section(key=key, part=sec.part, item=sec.item.upper(), title=title, paragraphs=paras))
    return out


def wanted(form: str, s: Section) -> bool:
    if form.startswith("10-K"):
        return s.item in TEN_K_ITEMS
    return (s.part, s.item) in TEN_Q_ITEMS


# ---------------------------------------------------------------- 下载与入库

def fetch_html(filing: Filing) -> str:
    if not filing.url:
        raise ValueError(f"{filing.accession_number} 没有原始申报链接")
    data = get_sec_client().get_bytes(filing.url, cache_key=f"filings/{filing.accession_number}.htm",
                                      max_age_seconds=None)
    return data.decode("utf-8", "replace")


def ensure_sections(session: Session, filing: Filing) -> dict[str, FilingSection]:
    """申报的所需 Item 已切分入库则直接返回；否则下载、切分、入库（每份申报只处理一次）。"""
    rows = session.execute(select(FilingSection).where(FilingSection.filing_id == filing.id)).scalars().all()
    if rows:
        return {r.item_key: r for r in rows}
    html = fetch_html(filing)
    sections = [s for s in parse_sections(html, filing.form) if wanted(filing.form, s)]
    pv = parser_version()
    for s in sections:
        session.add(FilingSection(filing_id=filing.id, item_key=s.key, part=s.part, item=s.item, title=s.title,
                                  paragraphs=s.paragraphs, text_hash=s.text_hash, parser=pv))
    session.commit()
    rows = session.execute(select(FilingSection).where(FilingSection.filing_id == filing.id)).scalars().all()
    return {r.item_key: r for r in rows}


def find_section(sections: dict[str, FilingSection], item: str, part: str | None = None) -> FilingSection | None:
    for s in sections.values():
        if s.item == item and (part is None or s.part == part):
            return s
    return None


# ---------------------------------------------------------------- 引用

def item_label(form: str, section: FilingSection) -> str:
    if form.startswith("10-Q") and section.part:
        return f"Part {section.part} Item {section.item}"
    return f"Item {section.item}"


def text_fragment(paragraph_text: str, words: int = 8) -> str:
    """Chrome / Edge 的文本片段链接（#:~:text=），打开 SEC 原文时跳到该段。"""
    w = paragraph_text.lstrip("• ").split()[:words]
    return "#:~:text=" + quote(" ".join(w), safe="")


def make_citation(filing: Filing, company: Company, section: FilingSection, n: int) -> dict[str, Any]:
    paras = {p["n"]: p for p in section.paragraphs}
    p = paras.get(n)
    if p is None:
        raise KeyError(f"{filing.accession_number} {section.item_key} 没有第 {n} 段")
    url = filing.url or filing_url(company.cik, filing.accession_number)
    return {
        "accession": filing.accession_number,
        "form": filing.form,
        "filing_date": filing.filing_date.isoformat(),
        "fiscal_year": filing.fiscal_year,
        "item_key": section.item_key,
        "item_label": item_label(filing.form, section),
        "paragraph": n,
        "url": url,
        "url_fragment": url + text_fragment(p["text"]),
        "quote": p["text"][:400],   # 只存库供核对，界面不显示原文
    }


def numbered(section: FilingSection, para_range: tuple[int, int] | None = None) -> str:
    """发给 LLM 的原文：每段前加 [P段落号]。"""
    lo, hi = para_range or (1, 10**9)
    return "\n\n".join(f"[P{p['n']}] {p['text']}" for p in section.paragraphs if lo <= p["n"] <= hi)
