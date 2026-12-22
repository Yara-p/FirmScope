"""业务板块的数字：从申报自己的 XBRL 实例（*_htm.xml）读维度数据（SPEC 5.3 第 6 点，XBRL 优先）。

companyfacts 不含维度，所以这里直接解析实例文件：只取单一维度、约一年期间的 Revenue / Operating Income 事实。
- 分部轴 us-gaap:StatementBusinessSegmentsAxis；产品轴 srt:ProductOrServiceAxis；地区轴 srt:StatementGeographicalAxis。
- 主展示（卡片）：分部轴有 ≥ 2 个非地区分部时用分部；否则用产品（用户 2026-12-03：不明确时 product 优先于 region）；
  都没有时用地区。另外两个轴（若能组成完整拆分）作为构成条。
- 一个轴上可能同时有明细和汇总成员（如 Apple 的 ProductMember = iPhone + Mac + iPad + Wearables），
  这里找出“加总等于合并 Revenue”的成员组合，取成员最多的那一组，避免重复计算。
- 标签：公司自定义成员的标签在 .xsd 内嵌或 *_lab.xml 中；标准成员没有公司标签时按名称拆词。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from itertools import combinations
from typing import Any

from lxml import etree

from app.data_sources.sec import get_sec_client

NS = {"x": "http://www.xbrl.org/2003/instance", "xbrldi": "http://xbrl.org/2006/xbrldi",
      "link": "http://www.xbrl.org/2003/linkbase", "xlink": "http://www.w3.org/1999/xlink"}

REVENUE_CONCEPTS = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                    "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"]
OPINC_CONCEPTS = ["OperatingIncomeLoss"]

SEGMENT_AXIS = "us-gaap:StatementBusinessSegmentsAxis"
PRODUCT_AXIS = "srt:ProductOrServiceAxis"
GEO_AXIS = "srt:StatementGeographicalAxis"

_GEO_WORDS = re.compile(r"americas|europe|asia|pacific|japan|china|greater ?china|emea|apac|latin|north ?america|"
                        r"united ?states|international|domestic|foreign|nonus|country:|region", re.I)
_AGG_WORDS = re.compile(r"corporate|elimination|reconcil|consolidat|intersegment|operatingsegments?member$|"
                        r"segmentreconcilingitems|allother", re.I)
_TOLERANCE = 0.005


@dataclass
class Fact:
    concept: str           # 本地名
    axis: str | None
    member: str | None
    start: date
    end: date
    value: float
    context: str


@dataclass
class Instance:
    facts: list[Fact] = field(default_factory=list)
    dei: dict[str, str] = field(default_factory=dict)


def _d(s: str) -> date:
    return date.fromisoformat(s.strip()[:10])


def parse_instance(data: bytes) -> Instance:
    root = etree.fromstring(data)
    ctx: dict[str, tuple[date | None, date | None, tuple[tuple[str, str], ...]]] = {}
    for c in root.findall("x:context", NS):
        dims = tuple((m.get("dimension"), (m.text or "").strip()) for m in c.iterfind(".//xbrldi:explicitMember", NS))
        typed = c.find(".//xbrldi:typedMember", NS)
        if typed is not None:
            dims = dims + (("typed", "typed"),)
        p = c.find("x:period", NS)
        s, e, i = p.find("x:startDate", NS), p.find("x:endDate", NS), p.find("x:instant", NS)
        if s is not None and e is not None:
            ctx[c.get("id")] = (_d(s.text), _d(e.text), dims)
        elif i is not None:
            ctx[c.get("id")] = (None, _d(i.text), dims)
    inst = Instance()
    wanted = set(REVENUE_CONCEPTS) | set(OPINC_CONCEPTS)
    for el in root:
        if not isinstance(el.tag, str):
            continue
        q = etree.QName(el)
        if q.namespace and "dei" in q.namespace.lower() and el.text:
            inst.dei.setdefault(q.localname, el.text.strip())
            continue
        if q.localname not in wanted or el.get("contextRef") not in ctx or el.text is None:
            continue
        if el.get("{http://www.w3.org/2001/XMLSchema-instance}nil") == "true":
            continue
        start, end, dims = ctx[el.get("contextRef")]
        if start is None or len(dims) > 1:
            continue
        axis, member = (dims[0] if dims else (None, None))
        try:
            value = float(el.text.strip())
        except ValueError:
            continue
        inst.facts.append(Fact(q.localname, axis, member, start, end, value, el.get("contextRef")))
    return inst


def parse_labels(data: bytes) -> dict[str, str]:
    """标签链接库 → {"prefix_LocalName": 标签}。优先 terseLabel（报表上实际显示的），其次标准 label。
    .xsd 内嵌和独立 _lab.xml 都适用。"""
    root = etree.fromstring(data)
    rank = {"terseLabel": 0, "label": 1}
    best: dict[str, tuple[int, str]] = {}
    for link in root.iter("{http://www.xbrl.org/2003/linkbase}labelLink"):
        locs = {l.get(f"{{{NS['xlink']}}}label"): l.get(f"{{{NS['xlink']}}}href", "").split("#")[-1]
                for l in link.iterfind("link:loc", NS)}
        labels: dict[str, list[tuple[int, str]]] = {}
        for lab in link.iterfind("link:label", NS):
            role = lab.get(f"{{{NS['xlink']}}}role", "").rsplit("/", 1)[-1]
            if role in rank and lab.text:
                labels.setdefault(lab.get(f"{{{NS['xlink']}}}label"), []).append((rank[role], lab.text.strip()))
        for arc in link.iterfind("link:labelArc", NS):
            frm, to = arc.get(f"{{{NS['xlink']}}}from"), arc.get(f"{{{NS['xlink']}}}to")
            if frm in locs and to in labels:
                for cand in labels[to]:
                    key = locs[frm]
                    if key not in best or cand[0] < best[key][0]:
                        best[key] = cand
    return {k: v[1] for k, v in best.items()}


def member_label(member: str, labels: dict[str, str]) -> str:
    key = member.replace(":", "_")
    if key in labels:
        lab = labels[key]
        return re.sub(r"\s*\[Member\]$", "", lab)
    local = member.split(":")[-1]
    if member.startswith("country:"):
        return local
    local = re.sub(r"Member$", "", local)
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", local).strip()


# ---------------------------------------------------------------- 选成员组合

def _annual(f: Fact) -> bool:
    return 330 <= (f.end - f.start).days <= 380


def _pick_concept(inst: Instance, concepts: list[str], period_end: date) -> str | None:
    for c in concepts:
        if any(f.concept == c and f.axis is None and f.end == period_end and _annual(f) for f in inst.facts):
            return c
    return None


def partition(values: dict[str, float], total: float) -> list[str] | None:
    """找出加总 ≈ total 的成员组合，取成员最多的；找不到返回 None。"""
    if total == 0:
        return None
    company = [m for m in values if not m.startswith(("us-gaap:", "srt:"))]
    standard = [m for m in values if m.startswith(("us-gaap:", "srt:"))][:8]
    best: list[str] | None = None
    base_sets = [company, []] if company else [[]]
    for base in base_sets:
        for k in range(len(standard) + 1):
            for extra in combinations(standard, k):
                s = list(base) + list(extra)
                if len(s) < 2:
                    continue
                if abs(sum(values[m] for m in s) - total) <= _TOLERANCE * abs(total):
                    if best is None or len(s) > len(best):
                        best = s
    return best


@dataclass
class AxisBreakdown:
    axis: str
    members: list[str]
    revenue: dict[str, dict[date, Fact]]           # member → period_end → fact
    operating_income: dict[str, dict[date, Fact]]
    revenue_concept: str
    complete: bool                                  # 成员加总等于合并 Revenue


def axis_breakdown(inst: Instance, axis: str, period_end: date) -> AxisBreakdown | None:
    concept = _pick_concept(inst, REVENUE_CONCEPTS, period_end)
    if concept is None:
        return None
    rev: dict[str, dict[date, Fact]] = {}
    oi: dict[str, dict[date, Fact]] = {}
    for f in inst.facts:
        if f.axis != axis or not _annual(f):
            continue
        if f.concept == concept:
            rev.setdefault(f.member, {})[f.end] = f
        elif f.concept in OPINC_CONCEPTS:
            oi.setdefault(f.member, {})[f.end] = f
    latest = {m: d[period_end].value for m, d in rev.items() if period_end in d and not _AGG_WORDS.search(m)}
    if len(latest) < 2:
        return None
    total_fact = next((f for f in inst.facts if f.concept == concept and f.axis is None and f.end == period_end
                       and _annual(f)), None)
    members = partition(latest, total_fact.value) if total_fact else None
    complete = members is not None
    if members is None:
        members = list(latest)
    members.sort(key=lambda m: -latest[m])
    return AxisBreakdown(axis, members, rev, oi, concept, complete)


def is_geographic(b: AxisBreakdown) -> bool:
    return sum(bool(_GEO_WORDS.search(m)) for m in b.members) >= max(1, len(b.members) // 2)


def choose(inst: Instance, period_end: date) -> list[tuple[str, AxisBreakdown]]:
    """返回 [(role, breakdown)]，第一个 role = primary。"""
    seg = axis_breakdown(inst, SEGMENT_AXIS, period_end)
    prod = axis_breakdown(inst, PRODUCT_AXIS, period_end)
    geo = axis_breakdown(inst, GEO_AXIS, period_end)
    if seg is not None and is_geographic(seg):
        geo = geo or seg
        seg = None
    out: list[tuple[str, AxisBreakdown]] = []
    if seg is not None:
        out.append(("primary", seg))
        if prod is not None and prod.complete:
            out.append(("product", prod))
    elif prod is not None:
        out.append(("primary", prod))
    if geo is not None and (geo.complete or not out):
        out.append(("geography" if out else "primary", geo))
    return out


# ---------------------------------------------------------------- 下载

def filing_dir(cik: str, accession: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"


def fetch_xbrl_files(cik: str, accession: str) -> tuple[bytes | None, list[bytes]]:
    """返回（实例文件，标签来源列表）。找不到实例时返回 (None, [])。"""
    client = get_sec_client()
    base = filing_dir(cik, accession)
    idx = client.get_json(f"{base}/index.json", cache_key=f"filings/{accession}-index.json", max_age_seconds=None)
    names = [i["name"] for i in idx["directory"]["item"]]
    inst_name = next((n for n in names if n.endswith("_htm.xml")), None)
    if inst_name is None:
        return None, []
    inst = client.get_bytes(f"{base}/{inst_name}", cache_key=f"filings/{accession}_{inst_name}", max_age_seconds=None)
    label_sources = []
    for n in names:
        if n.endswith("_lab.xml") or n.endswith(".xsd"):
            label_sources.append(client.get_bytes(f"{base}/{n}", cache_key=f"filings/{accession}_{n}",
                                                  max_age_seconds=None))
    return inst, label_sources
