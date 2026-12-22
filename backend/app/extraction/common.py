"""抽取任务的公共部分：系统提示词、原文打包（段落编号）、引用格式与核对（SPEC 6.2、原则 2）。

发给 LLM 的原文按“段落代码”标注：[A12] = 第一个材料（如 Item 1）的第 12 段，[B240] = 第二个材料的第 240 段。
LLM 返回 citations: [{ref: "A12", quote: "逐字摘录"}]；程序核对 ref 存在、quote 确实出现在该段，
通过后换成完整出处（accession、Item、段落号、SEC 链接），quote 改用本地原文，LLM 写的摘录不入库。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

from app.models import Company, Filing, FilingSection
from app.pipeline.filing_text import item_label, make_citation

SYSTEM_PROMPT = """你是 FirmScope 的财报研究助手，为一位做中长线美股投资的个人投资者整理 SEC 申报（10-K / 10-Q）中的文字信息。

必须遵守：
1. 只依据用户消息里给出的原文段落，不使用外部知识，不推测原文没有说的事。
2. 原文每段以段落代码开头，如 [A12]。每条结论都要在 citations 里给出依据：ref 是段落代码，quote 是从该段逐字摘录的一句英文原文（5–30 个词，与原文完全一致，不改写、不翻译）。
3. 用中文写，保留英文专有名词和术语；财务指标和会计科目名一律用英文（如 Revenue、Operating Margin、Free Cash Flow、Capex）。
4. 不写任何财务数字（金额、百分比、增速、倍数）。财务数字由程序从 XBRL 取得；你只描述方向、性质和原因。
5. 原文没有的信息就返回空列表或空字符串，不要编造，不要用常识补全。
6. 语气客观，不给投资建议。"""

CITATIONS_SCHEMA: dict[str, Any] = {
    "type": "array",
    "minItems": 1,
    "maxItems": 4,
    "items": {
        "type": "object",
        "properties": {"ref": {"type": "string"}, "quote": {"type": "string"}},
        "required": ["ref", "quote"],
        "additionalProperties": False,
    },
}


def text_with_citations(extra: dict[str, Any] | None = None, required_extra: list[str] | None = None) -> dict[str, Any]:
    props = {"text": {"type": "string"}, "citations": CITATIONS_SCHEMA, **(extra or {})}
    return {"type": "object", "properties": props, "required": ["text", "citations", *(required_extra or [])],
            "additionalProperties": False}


@dataclass
class Material:
    code: str                        # 段落代码前缀，A / B / ...
    filing: Filing
    section: FilingSection
    para_range: tuple[int, int] | None = None
    label: str = ""                  # 给 LLM 看的材料说明


@dataclass
class Bundle:
    company: Company
    materials: list[Material] = field(default_factory=list)

    def add(self, filing: Filing, section: FilingSection, para_range: tuple[int, int] | None = None,
            label: str | None = None) -> Material:
        code = chr(ord("A") + len(self.materials))
        m = Material(code, filing, section, para_range,
                     label or f"{filing.form} {filing.fiscal_year or ''} {item_label(filing.form, section)}".strip())
        self.materials.append(m)
        return m

    def render(self) -> str:
        parts = []
        for m in self.materials:
            lo, hi = m.para_range or (1, 10**9)
            body = "\n\n".join(f"[{m.code}{p['n']}] {p['text']}" for p in m.section.paragraphs if lo <= p["n"] <= hi)
            parts.append(f"=== 材料 {m.code}：{m.label}（申报日 {m.filing.filing_date.isoformat()}，"
                         f"accession {m.filing.accession_number}）===\n{body}")
        return "\n\n".join(parts)

    def resolve(self, ref: str) -> tuple[Material, int] | None:
        m = re.fullmatch(r"\[?([A-Z])(\d+)\]?", ref.strip())
        if not m:
            return None
        mat = next((x for x in self.materials if x.code == m.group(1)), None)
        if mat is None:
            return None
        n = int(m.group(2))
        lo, hi = mat.para_range or (1, 10**9)
        if not lo <= n <= hi or not any(p["n"] == n for p in mat.section.paragraphs):
            return None
        return mat, n


def _canon(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("—", "-").replace("–", "-")
    return re.sub(r"\s+", " ", s).strip()


def quote_matches(quote: str, paragraph: str) -> bool:
    q, p = _canon(quote).strip(" .\"'"), _canon(paragraph)
    if len(q) < 8:
        return False
    if q in p:
        return True
    return fuzz.partial_ratio(q, p) >= 92


@dataclass
class CitationStats:
    total: int = 0
    verified: int = 0
    rejected: list[dict[str, Any]] = field(default_factory=list)


def verify_citations(raw: list[dict[str, Any]] | None, bundle: Bundle, stats: CitationStats) -> list[dict[str, Any]]:
    out = []
    seen = set()
    for c in raw or []:
        stats.total += 1
        hit = bundle.resolve(str(c.get("ref", "")))
        if hit is None:
            stats.rejected.append({"ref": c.get("ref"), "reason": "段落代码不存在"})
            continue
        mat, n = hit
        para = next(p["text"] for p in mat.section.paragraphs if p["n"] == n)
        if not quote_matches(str(c.get("quote", "")), para):
            stats.rejected.append({"ref": c.get("ref"), "reason": "摘录与原文不符"})
            continue
        key = (mat.filing.accession_number, mat.section.item_key, n)
        if key in seen:
            stats.verified += 1
            continue
        seen.add(key)
        stats.verified += 1
        out.append(make_citation(mat.filing, bundle.company, mat.section, n))
    return out


def resolve_entry(entry: dict[str, Any], bundle: Bundle, stats: CitationStats) -> dict[str, Any]:
    """把一条 LLM 输出的 citations 换成核对过的出处；全部无法核对时标 citation_missing。"""
    out = {k: v for k, v in entry.items() if k != "citations"}
    out["citations"] = verify_citations(entry.get("citations"), bundle, stats)
    out["citation_missing"] = not out["citations"]
    return out


def approx_tokens(text: str) -> int:
    """粗略估算（英文约 4 字符 / token），只用于 dry-run 提示，不入库。"""
    return len(text) // 4
