"""风险因素：按标题切分条目，并与上一份申报逐条匹配（确定性规则，SPEC 原则 3）。

- 条目标题 = 粗体（整段粗体或段首粗体句）且以句号结尾的句子；不带句号的粗体是条目内的小标题。
- 分组标题 = 不以句号结尾、含 "risk" 的短段（全大写或粗体），例如 "STRATEGIC AND COMPETITIVE RISKS"。
- 匹配：标题相似度 + 正文相似度（rapidfuzz）。
  continued：标题几乎相同且正文几乎相同 → 延续，不调用 LLM；
  modified：能对上但有改动 → 交给 LLM 判断措辞加重 / 减轻 / 中性；
  new：对不上；removed：上一份有、这一份没有（10-Q 只列更新条目时不判断删除）。
阈值在 config/thresholds.yaml 的 risk_matching 下。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

from rapidfuzz import fuzz

from app.config import load_yaml_config


@dataclass
class RiskBlock:
    seq: int
    heading: str
    category: str | None
    para_start: int
    para_end: int
    text: str

    @property
    def text_hash(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


def _heading_of(p: dict[str, Any]) -> str | None:
    cand = p.get("bold_lead") or (p["text"] if p.get("bold") else None)
    if not cand:
        return None
    cand = cand.strip()
    if len(cand) >= 25 and cand.endswith((".", ".”", ".\"")):
        return cand
    return None


def _is_category(p: dict[str, Any]) -> bool:
    t = p["text"].strip()
    if len(t) > 100 or t.endswith("."):
        return False
    return "risk" in t.lower() and (t.isupper() or p.get("bold"))


def split_risks(paragraphs: list[dict[str, Any]]) -> list[RiskBlock]:
    blocks: list[RiskBlock] = []
    category: str | None = None
    cur: dict[str, Any] | None = None

    def close(end: int) -> None:
        if cur is not None:
            body = [p["text"] for p in paragraphs if cur["start"] <= p["n"] <= end]
            blocks.append(RiskBlock(len(blocks) + 1, cur["heading"], cur["category"], cur["start"], end,
                                    "\n".join(body)))

    last_n = 0
    for p in paragraphs:
        if _is_category(p):
            close(last_n)
            cur = None
            category = p["text"].strip()
        else:
            h = _heading_of(p)
            if h:
                close(last_n)
                cur = {"heading": h, "category": category, "start": p["n"]}
        last_n = p["n"]
    close(last_n)
    return blocks


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().replace("’", "'")).strip()


def thresholds() -> dict[str, float]:
    return load_yaml_config("thresholds")["risk_matching"]


@dataclass
class Match:
    status: str                    # continued / modified / new / removed
    new: RiskBlock | None
    old: RiskBlock | None
    heading_similarity: float | None = None
    text_similarity: float | None = None
    method: str = "rule"           # rule = 文字相似度；embedding = 第二轮语义配对
    semantic_similarity: float | None = None


def embed_text(b: RiskBlock) -> str:
    return f"{b.heading}\n{b.text[:1500]}"


def semantic_pairs(new: list[RiskBlock], old: list[RiskBlock], embedder, th: dict[str, float]
                   ) -> list[tuple[RiskBlock, RiskBlock, float]]:
    """第二轮：文字相似度没配上的条目按语义配对。
    条件（阈值见 thresholds.yaml）：余弦相似度 ≥ embedding_same_topic，且互为对方的最佳候选。
    旧条目被拆成两条时，两条新条目都会很接近它：较近的一条配成“有改动”，另一条维持“新增”。"""
    if not new or not old:
        return []
    vecs = embedder([embed_text(b) for b in new + old])
    if vecs is None:
        return []
    from app.llm.embeddings import cosine
    sim = [[cosine(vecs[i], vecs[len(new) + j]) for j in range(len(old))] for i in range(len(new))]
    out = []
    for i, a in enumerate(new):
        j = max(range(len(old)), key=lambda j: sim[i][j])
        if sim[i][j] >= th["embedding_same_topic"] and max(range(len(new)), key=lambda k: sim[k][j]) == i:
            out.append((a, old[j], sim[i][j]))
    return out


def match_risks(new: list[RiskBlock], old: list[RiskBlock], *, full_list: bool = True,
                th: dict[str, float] | None = None, embedder=None) -> list[Match]:
    """一对一贪心匹配。full_list = False（10-Q 只列更新条目）时不输出 removed。
    embedder 不为 None 时，对剩下的条目再做一轮语义配对（标为 modified，交给 LLM 判断措辞变化）。"""
    th = th or thresholds()
    scores = []
    for a in new:
        for b in old:
            hs = fuzz.ratio(_norm(a.heading), _norm(b.heading))
            ts = fuzz.token_set_ratio(_norm(a.text), _norm(b.text)) if hs >= th["heading_candidate"] else None
            if hs >= th["heading_candidate"] or (ts or 0) >= th["text_candidate"]:
                scores.append((hs + (ts or 0) / 2, hs, ts, a, b))
            elif hs >= th["heading_loose"]:
                ts = fuzz.token_set_ratio(_norm(a.text), _norm(b.text))
                if ts >= th["text_candidate"]:
                    scores.append((hs + ts / 2, hs, ts, a, b))
    scores.sort(key=lambda x: -x[0])
    used_new: set[int] = set()
    used_old: set[int] = set()
    out: list[Match] = []
    for _, hs, ts, a, b in scores:
        if a.seq in used_new or b.seq in used_old:
            continue
        used_new.add(a.seq)
        used_old.add(b.seq)
        if ts is None:
            ts = fuzz.token_set_ratio(_norm(a.text), _norm(b.text))
        exact_text = fuzz.ratio(_norm(a.text), _norm(b.text))
        status = "continued" if hs >= th["heading_same"] and exact_text >= th["text_same"] else "modified"
        out.append(Match(status, a, b, hs / 100, exact_text / 100))
    if embedder is not None:
        left_new = [a for a in new if a.seq not in used_new]
        left_old = [b for b in old if b.seq not in used_old]
        for a, b, cos in semantic_pairs(left_new, left_old, embedder, th):
            used_new.add(a.seq)
            used_old.add(b.seq)
            out.append(Match("modified", a, b, fuzz.ratio(_norm(a.heading), _norm(b.heading)) / 100,
                             fuzz.ratio(_norm(a.text), _norm(b.text)) / 100, "embedding", cos))
    for a in new:
        if a.seq not in used_new:
            out.append(Match("new", a, None))
    if full_list:
        for b in old:
            if b.seq not in used_old:
                out.append(Match("removed", None, b))
    out.sort(key=lambda m: (m.new.seq if m.new else 10_000 + m.old.seq))
    return out


def is_full_list(items_10q: list[RiskBlock], items_10k: list[RiskBlock]) -> bool:
    """10-Q 的 Item 1A 是完整重列（MSFT）还是只列更新条目（AAPL）。"""
    return bool(items_10k) and len(items_10q) >= 0.7 * len(items_10k)
