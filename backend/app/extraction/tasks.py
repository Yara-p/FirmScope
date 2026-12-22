"""阶段 3 的 LLM 抽取任务（SPEC 8.3 第 1、2、3、6 点）。

每个任务先用确定性代码准备材料（只取需要的 Item / 段落），生成 TaskSpec（prompt、schema、材料）；
dry-run 只看 TaskSpec 是否命中缓存；正式运行时调用 run_json_task，核对引用后写入结果表。

任务（routing 名见 config/llm_routing.yaml）：
- extract_company_profile：公司画像 + 业务板块说明（10-K Item 1，分部说明另加 Item 8 分部附注）
- extract_segments：仅当 XBRL 没有分部维度数据时，从分部附注抽取数字，标注“LLM 抽取，待核对”
- extract_risk_factors：最新 10-K 每条风险的一句话概要和分类
- compare_risk_factors：有改动条目的措辞变化判断（只发送增删的句子）、删除条目概要、10-Q 新增条目概要
- summarize_mdna：MD&A 的管理层优先事项和展望（只抽最新 10-K；言行对照已删除，用户 2026-12-08）
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.analysis.metrics import load_metric_defs
from app.analysis.risk_factors import Match, RiskBlock
from app.extraction.common import (
    CITATIONS_SCHEMA,
    SYSTEM_PROMPT,
    Bundle,
    CitationStats,
    resolve_entry,
    text_with_citations,
)
from app.llm.service import TaskContext, TaskResult, input_hash, run_json_task
from app.models import (
    Company,
    CompanyProfile,
    Filing,
    FilingSection,
    LLMCache,
    MdnaItem,
    RiskComparison,
    RiskItem,
    Segment,
)

PROMPT_VERSIONS = {
    "extract_company_profile": "profile-v5",
    "extract_segments": "segments-v1",
    "extract_risk_factors": "risksum-v2",
    "compare_risk_factors": "riskcmp-v2",
    "summarize_mdna": "mdna-v4",
    # 财务小结 / 综合总结（app/extraction/summaries.py）
    "summarize_financials": "finsum-v2",
    "summarize_company": "cosum-v1",
}

IMPORTANCE = ["high", "medium", "low"]
IMPORTANCE_RULE = ("high = 公司特有、影响大或正在发生的风险（集中度、关键诉讼与监管、核心业务依赖等）；"
                   "medium = 有一定针对性；low = 几乎所有公司都有的通用风险（宏观、汇率、人才、股价波动等）。"
                   "high 控制在总条数的三分之一以内。")

RISK_CATEGORIES = ["宏观与地缘", "竞争与市场", "业务与执行", "供应链与运营", "技术、网络安全与数据", "AI 相关",
                   "法律与监管", "财务与税务", "人才与治理", "其他"]

# 战略 / 展望 impacts 可选的指标（FY 口径，见 metrics.yaml）
IMPACT_METRICS = ["revenue", "gross_profit", "operating_income", "net_income", "operating_cash_flow", "capex",
                  "free_cash_flow", "gross_margin", "operating_margin", "net_margin", "fcf_margin",
                  "diluted_shares", "total_debt", "sbc_to_revenue"]


@dataclass
class TaskSpec:
    task: str
    filing: Filing
    bundle: Bundle
    prompt: str
    schema: dict[str, Any]
    apply: Callable[[Session, TaskResult, CitationStats], None]
    note: str = ""
    system: str = SYSTEM_PROMPT

    @property
    def prompt_version(self) -> str:
        return PROMPT_VERSIONS[self.task]

    def cached(self, session: Session, model: str | None) -> bool:
        """model = None：任何模型的缓存都算（用量面板换了模型后，已完成的旧申报不因此重跑）。"""
        h = input_hash(self.system, self.prompt, self.schema)
        q = select(LLMCache.id).where(LLMCache.task_type == self.task, LLMCache.input_hash == h,
                                      LLMCache.prompt_version == self.prompt_version)
        if model is not None:
            q = q.where(LLMCache.model == model)
        return session.execute(q).first() is not None

    def run(self, session: Session) -> tuple[TaskResult, CitationStats]:
        ctx = TaskContext(self.bundle.company.id, self.bundle.company.ticker, self.filing.accession_number)
        result = run_json_task(session, task=self.task, prompt_version=self.prompt_version, system=self.system,
                               prompt=self.prompt, schema=self.schema, ctx=ctx)
        stats = CitationStats()
        self.apply(session, result, stats)
        session.commit()
        return result, stats


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or list(props), "additionalProperties": False}


def _arr(item: dict[str, Any], max_items: int | None = None) -> dict[str, Any]:
    a: dict[str, Any] = {"type": "array", "items": item}
    if max_items:
        a["maxItems"] = max_items
    return a


_STR = {"type": "string"}


def _cite_meta(stats: CitationStats, result: TaskResult) -> dict[str, Any]:
    return {"llm_cache_id": result.cache.id, "model": result.cache.model, "prompt_version": result.cache.prompt_version,
            "citations_total": stats.total, "citations_verified": stats.verified,
            "citations_rejected": stats.rejected, "source": "llm"}


# ---------------------------------------------------------------- 1. 公司画像 + 业务板块说明

def segment_note_range(section: FilingSection) -> tuple[int, int] | None:
    """Item 8 中分部附注（Segment Information）的段落范围。"""
    start = None
    for p in section.paragraphs:
        t = p["text"].strip()
        if start is None and len(t) < 90 and re.search(r"segment information", t, re.I):
            start = p["n"]
        elif start is not None and p["n"] > start + 2 and len(t) < 90 and re.match(r"^note\s+\d+\b", t, re.I):
            return start, p["n"] - 1
    if start is None:
        return None
    return start, min(start + 80, section.paragraphs[-1]["n"])


# 画像字段：都是短语列表（用户 2026-12-03：极简、不重复、原文没有就不提）
PROFILE_LISTS = {
    "products": ("主要产品（名称即可）", 8),
    "services": ("主要服务（名称即可）", 8),
    "revenue_model": ("收入方式，如“硬件一次性销售”“订阅”“按使用量计费”“广告”“授权”", 4),
    "customers": ("客户类型", 4),
    "channels": ("销售渠道", 4),
    "moat": ("公司自述的竞争优势", 4),
    "growth_focus": ("管理层强调的投入重点与增长方向", 4),
    "key_dependencies": ("关键依赖：供应商、代工、合作伙伴、平台、许可等", 4),
}


PROFILE_CHIPS = {"products", "services"}


def revenue_note_range(section: FilingSection, max_len: int = 40) -> tuple[int, int] | None:
    """Item 8 中收入确认（Revenue Recognition）的段落范围：从第一个短标题起，到下一个 Note 或 max_len 段为止。"""
    start = None
    for p in section.paragraphs:
        t = p["text"].strip()
        # 标题写法不一：MSFT “Revenue Recognition”，AAPL 会计政策下直接是 “Revenue”
        if start is None and len(t) < 90 and (re.search(r"revenue recognition", t, re.I)
                                              or re.fullmatch(r"revenues?", t, re.I)):
            start = p["n"]
        elif start is not None and (p["n"] >= start + max_len or
                                    (p["n"] > start + 2 and len(t) < 90 and re.match(r"^note\s+\d+\b", t, re.I)
                                     and "revenue" not in t.lower())):
            return start, p["n"] - 1
    if start is None:
        return None
    return start, min(start + max_len, section.paragraphs[-1]["n"])


def profile_spec(company: Company, filing: Filing, item1: FilingSection, item8: FilingSection | None,
                 segment_names: list[tuple[str, str]], segment_axis: str | None = None,
                 product_names: list[tuple[str, str]] | None = None) -> TaskSpec:
    """segment_names: [(member, name)]，来自 XBRL 的主展示维度；segment_axis 为该维度。
    product_names: 产品 / 服务维度（role = product）的成员；主维度本身就是产品维度时为空。
    用户 2026-12-03：业务板块里的每个分部 / 产品线都要能展开看“是什么、什么功能、原文亮点”；
    有产品维度时，画像里的 products / services 只写类别名。"""
    product_names = product_names or []
    bundle = Bundle(company)
    bundle.add(filing, item1)
    note = segment_note_range(item8) if item8 is not None else None
    if item8 is not None and note:
        bundle.add(filing, item8, note, label=f"{filing.form} {filing.fiscal_year} Item 8 分部附注（Segment Information）")
    rev = revenue_note_range(item8) if item8 is not None else None
    if item8 is not None and rev and not (note and rev[0] <= note[1] and note[0] <= rev[1]):
        bundle.add(filing, item8, rev, label=f"{filing.form} {filing.fiscal_year} Item 8 收入确认（Revenue Recognition）")
    seg_ids = [f"S{i}" for i in range(1, len(segment_names) + 1)]
    prod_ids = [f"P{i}" for i in range(1, len(product_names) + 1)]
    seg_list = "\n".join([f"{sid}: {name}（业务分部）" for sid, (_, name) in zip(seg_ids, segment_names)]
                         + [f"{pid}: {name}（产品 / 服务线）" for pid, (_, name) in zip(prod_ids, product_names)]) or "（无）"
    item = _obj({"text": _STR, "citations": CITATIONS_SCHEMA})
    # 用户 2026-12-03：短语直接显示，点击再看更具体的说明（detail）；产品 / 服务是标签，不带说明
    item_d = _obj({"text": _STR, "detail": _STR, "citations": CITATIONS_SCHEMA})
    schema = _obj({
        "tagline": text_with_citations(),
        **{k: _arr(item if k in PROFILE_CHIPS else item_d, n) for k, (_, n) in PROFILE_LISTS.items()},
        "competitors": _arr(_obj({"name": _STR, "area": _STR, "citations": CITATIONS_SCHEMA}), 10),
        "segments": _arr(_obj({"id": {"type": "string", "enum": (seg_ids + prod_ids) or ["S0"]},
                               "kind": {"type": "string", "enum": ["product", "service", "mixed"]},
                               "description": _STR, "main_offerings": _arr(_STR, 6),
                               "highlights": _arr(_STR, 3), "citations": CITATIONS_SCHEMA})),
    })
    by_product = segment_axis == "srt:ProductOrServiceAxis" or bool(product_names)
    prompt = f"""任务：根据下面的 10-K 原文整理公司画像卡片，给投资者快速扫读。页面上另有业务板块、风险因素、MD&A 战略模块，这里不要重复那些内容。

写法要求（很重要）：
- 极简：每条是短语，不是句子；中文不超过 18 字（产品、服务、公司名直接用英文原名）。
- 不写“原文称”“公司表示”“根据 10-K”“公司自述”之类的引导语，直接写内容。
- 各字段之间不要重复同一信息；不写空话套话（如“致力于创新”“提供多种产品”）。
- 原文没有的信息就返回空列表，不要写“未说明”“未披露”。
- 不写任何数字。
- 除 products、services 外，每条另给 detail：点开后才显示的具体说明，60–100 字，写清“具体是什么 / 涉及哪些产品或对象 / 怎么运作”，
  不重复 text 本身；原文没有更具体的内容就返回空字符串。
- revenue_model 的 detail 要更详细（100–150 字）：哪些产品或服务用这种方式收费、谁付钱、
  怎么计价（一次性 / 按期订阅 / 按用量 / 分成 / 授权费）、收入怎么确认（一次性确认还是随时间确认）、合同期限或续约特点；
  可以参考 Item 8 的收入确认附注（Revenue Recognition），但同样不写数字。

输出字段：
- tagline.text：一句话说清公司是什么、核心靠什么赚钱，不超过 40 字；不在这里罗列客户、渠道、竞争。
{chr(10).join(f"- {k}：{d}，最多 {n} 条" for k, (d, n) in PROFILE_LISTS.items())}
{"  （业务板块模块已经按产品 / 服务线展示 Revenue 并逐项说明，这里 products 和 services 只写类别名，"
   "如“操作系统”“办公软件”“云服务”“游戏”“智能手机”，每个不超过 8 字，各最多 6 个，不写具体产品名。）" if by_product else ""}
- competitors：原文点名的竞争对手（英文原名），area 写竞争领域（不超过 8 字）。原文没点名就返回空列表。
- segments：下列每一项都要输出一条（业务板块模块点开时显示）：
  kind：product（实物或软件产品）/ service（服务、订阅、广告等）/ mixed（两者都有）；
  description：60–100 字，写清它是什么、主要功能或用途、面向谁、怎么赚钱；
  main_offerings：原文里的具体产品名（英文原名），最多 6 个；
  highlights：原文提到的亮点，0–3 条，每条不超过 30 字（如新产品、新功能、增长驱动、战略地位）；原文没有就返回空列表。不写数字。
{seg_list}

{bundle.render()}"""

    def apply(session: Session, result: TaskResult, stats: CitationStats) -> None:
        d = result.data
        out: dict[str, Any] = {"tagline": resolve_entry(d["tagline"], bundle, stats)}
        for k in PROFILE_LISTS:
            out[k] = [resolve_entry(x, bundle, stats) for x in d.get(k, []) if x.get("text", "").strip()]
        out["competitors"] = [resolve_entry(c, bundle, stats) for c in d.get("competitors", []) if c.get("name")]
        out["meta"] = _cite_meta(stats, result)
        session.execute(delete(CompanyProfile).where(CompanyProfile.filing_id == filing.id))
        session.add(CompanyProfile(company_id=company.id, filing_id=filing.id, data=out, llm_cache_id=result.cache.id))
        by_id = {s["id"]: s for s in d.get("segments", [])}
        segs = session.execute(select(Segment).where(Segment.filing_id == filing.id,
                                                     Segment.role.in_(("primary", "product")))).scalars().all()
        id_of = {("primary", m): sid for sid, (m, _) in zip(seg_ids, segment_names)}
        id_of.update({("product", m): pid for pid, (m, _) in zip(prod_ids, product_names)})
        for seg in segs:
            s = by_id.get(id_of.get((seg.role, seg.member), ""))
            if s is None:
                seg.description = None
                continue
            seg.description = {**resolve_entry({"text": s["description"], "main_offerings": s["main_offerings"],
                                                "kind": s.get("kind"), "highlights": s.get("highlights", []),
                                                "citations": s["citations"]}, bundle, stats),
                               "llm_cache_id": result.cache.id, "model": result.cache.model}

    return TaskSpec("extract_company_profile", filing, bundle, prompt, schema, apply)


# ---------------------------------------------------------------- 1b. 分部数字兜底（XBRL 没有时）

def segments_fallback_spec(company: Company, filing: Filing, item8: FilingSection) -> TaskSpec | None:
    note = segment_note_range(item8)
    if note is None:
        return None
    bundle = Bundle(company)
    bundle.add(filing, item8, note, label=f"{filing.form} {filing.fiscal_year} Item 8 分部附注")
    fig = _obj({"metric": {"type": "string", "enum": ["revenue", "operating_income"]},
                "period_end": {"type": "string", "description": "YYYY-MM-DD"},
                "value_as_written": _STR, "scale": {"type": "string", "enum": ["units", "thousands", "millions", "billions"]},
                "citations": CITATIONS_SCHEMA})
    schema = _obj({"segments": _arr(_obj({"name": _STR, "figures": _arr(fig, 12)}), 20)})
    prompt = f"""任务：该申报的 XBRL 没有分部维度数据。请从下面的分部附注中，逐个分部抄录 Revenue 和 Operating Income（原文怎么写就怎么抄，value_as_written 保留原文写法，scale 写表头注明的单位）。
这是唯一允许你写数字的任务；这些数字会标注“LLM 抽取，待核对”，不会当作最终值。原文没有就不写。

{bundle.render()}"""

    def apply(session: Session, result: TaskResult, stats: CitationStats) -> None:
        mult = {"units": 1, "thousands": 1e3, "millions": 1e6, "billions": 1e9}
        session.execute(delete(Segment).where(Segment.filing_id == filing.id, Segment.source == "llm"))
        for i, s in enumerate(result.data["segments"]):
            values: dict[str, Any] = {}
            for f in s["figures"]:
                cites = resolve_entry({"citations": f["citations"]}, bundle, stats)["citations"]
                raw = re.sub(r"[,$\s]", "", f["value_as_written"]).replace("(", "-").replace(")", "")
                try:
                    v = float(raw) * mult[f["scale"]]
                except ValueError:
                    continue
                values.setdefault(f["metric"], {})[f["period_end"]] = {
                    "value": v, "period_end": f["period_end"], "value_as_written": f["value_as_written"],
                    "scale": f["scale"], "citations": cites, "needs_review": True}
            session.add(Segment(company_id=company.id, filing_id=filing.id, axis="llm:segment_note", role="primary",
                                member=f"llm:{i}", name=s["name"], seq=i, values=values, source="llm",
                                description={"meta": _cite_meta(stats, result)}))

    return TaskSpec("extract_segments", filing, bundle, prompt, schema, apply,
                    note="XBRL 没有分部数据，LLM 从附注抄录，待核对")


# ---------------------------------------------------------------- 3. 风险因素

def _risk_material(bundle: Bundle, filing: Filing, section: FilingSection) -> str:
    return bundle.add(filing, section).code


def risk_summary_spec(company: Company, filing: Filing, section: FilingSection, blocks: list[RiskBlock],
                      rows: dict[int, RiskItem]) -> TaskSpec:
    bundle = Bundle(company)
    code = _risk_material(bundle, filing, section)
    ids = [f"R{b.seq}" for b in blocks]
    listing = "\n".join(f"R{b.seq}：段落 {code}{b.para_start}–{code}{b.para_end}，标题：{b.heading}" for b in blocks)
    schema = _obj({"risks": _arr(_obj({"id": {"type": "string", "enum": ids}, "title": _STR, "summary": _STR,
                                       "category": {"type": "string", "enum": RISK_CATEGORIES},
                                       "importance": {"type": "string", "enum": IMPORTANCE},
                                       "citations": CITATIONS_SCHEMA}))})
    prompt = f"""任务：下面是 {filing.form}（财年 {filing.fiscal_year}）Item 1A 风险因素。程序已按标题切成 {len(blocks)} 条（R1–R{len(blocks)}）。
页面只突出重要风险，请为每一条输出：
- title：中文小标题，不超过 12 字，点明是什么风险（如“中国供应链集中”“App Store 反垄断”）。
- summary：一句话说清会怎样影响公司，不超过 35 字；不重复 title，不写“原文称”之类的引导语，不写英文整句。
- category：从固定分类中选一个。
- importance：{IMPORTANCE_RULE}
每一条都必须输出，id 与下面的编号一致；citations 引用该条范围内的段落。

条目：
{listing}

{bundle.render()}"""

    def apply(session: Session, result: TaskResult, stats: CitationStats) -> None:
        meta = {"llm_cache_id": result.cache.id, "model": result.cache.model}
        for r in result.data["risks"]:
            seq = int(r["id"][1:])
            row = rows.get(seq)
            if row is None:
                continue
            row.summary = {**resolve_entry({"title": r["title"], "text": r["summary"], "category": r["category"],
                                            "importance": r["importance"], "citations": r["citations"]},
                                           bundle, stats), **meta}

    return TaskSpec("extract_risk_factors", filing, bundle, prompt, schema, apply)


_SENT = re.compile(r"(?<=[.!?;])\s+(?=[A-Z•(“\"])")


def _sentences(section: FilingSection, block: RiskBlock) -> list[tuple[int, str]]:
    out = []
    for p in section.paragraphs:
        if block.para_start <= p["n"] <= block.para_end:
            out += [(p["n"], s.strip()) for s in _SENT.split(p["text"]) if len(s.strip()) > 15]
    return out


def sentence_diff(new_sec: FilingSection, new: RiskBlock, old_sec: FilingSection, old: RiskBlock,
                  limit: int = 12) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """新增句（新申报段落号）和删除句（旧申报段落号）；相似度 ≥ 90 视为同一句。"""
    ns, os_ = _sentences(new_sec, new), _sentences(old_sec, old)
    old_texts = [s for _, s in os_]
    new_texts = [s for _, s in ns]
    added = [(n, s) for n, s in ns if not old_texts or max(fuzz.ratio(s, o) for o in old_texts) < 90]
    removed = [(n, s) for n, s in os_ if not new_texts or max(fuzz.ratio(s, x) for x in new_texts) < 90]
    return added[:limit], removed[:limit]


def risk_compare_spec(company: Company, filing: Filing, section: FilingSection, prior: Filing,
                      prior_section: FilingSection, matches: list[Match], comp_rows: dict[tuple, RiskComparison],
                      new_rows: dict[int, RiskItem], summarize_new: bool) -> TaskSpec | None:
    """modified → 判断措辞变化；removed → 旧条目概要；summarize_new（10-Q）→ 新增条目概要。"""
    modified = [m for m in matches if m.status == "modified"]
    removed = [m for m in matches if m.status == "removed"]
    added = [m for m in matches if m.status == "new"] if summarize_new else []
    if not (modified or removed or added):
        return None
    bundle = Bundle(company)
    n_code = bundle.add(filing, section, label=f"新：{filing.form} {filing.fiscal_year} {section.title[:40]}").code
    o_code = bundle.add(prior, prior_section, label=f"旧：{prior.form} {prior.fiscal_year} {prior_section.title[:40]}").code
    lines = []
    chg_ids, rm_ids, add_ids = [], [], []
    for i, m in enumerate(modified, 1):
        cid = f"C{i}"
        chg_ids.append(cid)
        a, r = sentence_diff(section, m.new, prior_section, m.old)
        lines.append(f"{cid}：标题（新）{m.new.heading}\n  新增句：\n" +
                     ("\n".join(f"    [{n_code}{n}] {s}" for n, s in a) or "    （无）") +
                     "\n  删除句：\n" + ("\n".join(f"    [{o_code}{n}] {s}" for n, s in r) or "    （无）"))
    for i, m in enumerate(removed, 1):
        rid = f"D{i}"
        rm_ids.append(rid)
        lines.append(f"{rid}：旧申报中有、新申报中删除的条目，段落 {o_code}{m.old.para_start}–{o_code}{m.old.para_end}，"
                     f"标题：{m.old.heading}")
    for i, m in enumerate(added, 1):
        nid = f"N{i}"
        add_ids.append(nid)
        lines.append(f"{nid}：新申报新增的条目，段落 {n_code}{m.new.para_start}–{n_code}{m.new.para_end}，"
                     f"标题：{m.new.heading}")
    # 材料只放需要的段落：删除 / 新增条目的全文；有改动条目已在上面列出增删句
    need_new = {n for m in added for n in range(m.new.para_start, m.new.para_end + 1)}
    need_old = {n for m in removed for n in range(m.old.para_start, m.old.para_end + 1)}
    def render_subset(code: str, sec: FilingSection, need: set[int]) -> str:
        return "\n\n".join(f"[{code}{p['n']}] {p['text']}" for p in sec.paragraphs if p["n"] in need)

    schema = _obj({
        "changes": _arr(_obj({"id": {"type": "string", "enum": chg_ids or ["C0"]},
                              "status": {"type": "string", "enum": ["intensified", "softened", "neutral"]},
                              "explanation": _STR, "citations": CITATIONS_SCHEMA})),
        "removed": _arr(_obj({"id": {"type": "string", "enum": rm_ids or ["D0"]}, "title": _STR, "summary": _STR,
                              "category": {"type": "string", "enum": RISK_CATEGORIES},
                              "citations": CITATIONS_SCHEMA})),
        "added": _arr(_obj({"id": {"type": "string", "enum": add_ids or ["N0"]}, "title": _STR, "summary": _STR,
                            "category": {"type": "string", "enum": RISK_CATEGORIES},
                            "importance": {"type": "string", "enum": IMPORTANCE}, "citations": CITATIONS_SCHEMA})),
    })
    prompt = f"""任务：对比同一公司两份申报的风险因素（新：{filing.form} {filing.filing_date}；旧：{prior.form} {prior.filing_date}）。
程序已按文本相似度做了匹配，下面只列出需要你判断的部分。

1. changes（C 开头）：两边都有、但措辞有改动的条目，只给出了增删的句子。判断 status：
   intensified = 风险描述加重（新增了具体事件、扩大了影响范围、语气更强、从“可能”变成“已经发生”等）；
   softened = 风险描述减轻；neutral = 只是改写、更新日期或补充背景，没有实质加重或减轻。
   explanation：一句话说清具体变了什么，不超过 35 字，直接写变化（如“新增欧盟 DMA 罚款进展”），不写“原文称”之类的引导语。
   citations 引用新增句或删除句的段落代码。
2. removed（D 开头）：新申报删掉的条目。title 为中文小标题（不超过 12 字），summary 一句话概括原来讲的风险（不超过 30 字）。
3. added（N 开头）：新申报新增的条目。title（不超过 12 字）+ summary（不超过 35 字）+ 分类 + importance。
   importance：{IMPORTANCE_RULE}

每个编号都必须输出一次；没有对应编号的数组返回空列表。

{chr(10).join(lines)}

=== 材料 {n_code}（新申报，删除 / 新增条目的全文）===
{render_subset(n_code, section, need_new) or "（无）"}

=== 材料 {o_code}（旧申报，删除条目的全文）===
{render_subset(o_code, prior_section, need_old) or "（无）"}"""

    def apply(session: Session, result: TaskResult, stats: CitationStats) -> None:
        meta = {"llm_cache_id": result.cache.id, "model": result.cache.model}
        d = result.data
        for c in d.get("changes", []):
            if c["id"] not in chg_ids:
                continue
            m = modified[chg_ids.index(c["id"])]
            row = comp_rows.get((m.new.seq, m.old.seq))
            if row is None:
                continue
            row.status = c["status"]
            row.method = "llm"
            row.change = {**resolve_entry({"text": c["explanation"], "citations": c["citations"]}, bundle, stats),
                          **meta}
        for r in d.get("removed", []):
            if r["id"] not in rm_ids:
                continue
            m = removed[rm_ids.index(r["id"])]
            row = comp_rows.get((None, m.old.seq))
            if row is not None:
                row.change = {**resolve_entry({"title": r["title"], "text": r["summary"], "category": r["category"],
                                               "citations": r["citations"]}, bundle, stats), **meta}
        for a in d.get("added", []):
            if a["id"] not in add_ids:
                continue
            m = added[add_ids.index(a["id"])]
            row = new_rows.get(m.new.seq)
            if row is not None:
                row.summary = {**resolve_entry({"title": a["title"], "text": a["summary"], "category": a["category"],
                                                "importance": a["importance"], "citations": a["citations"]},
                                               bundle, stats), **meta}

    return TaskSpec("compare_risk_factors", filing, bundle, prompt, schema, apply)


# ---------------------------------------------------------------- 6. MD&A 战略与展望

def mdna_spec(company: Company, filing: Filing, item7: FilingSection) -> TaskSpec:
    bundle = Bundle(company)
    bundle.add(filing, item7)
    defs = load_metric_defs()
    metric_list = "；".join(f"{m}（{defs[m]['name_en'] if isinstance(defs[m], dict) else defs[m].name_en}）"
                            for m in IMPACT_METRICS if m in defs)
    # 用户 2026-12-03：每条战略 / 展望写出预计影响哪些指标、往哪个方向（只写方向，不写数字）
    impacts = _arr(_obj({
        "metric_ref": {"type": "string", "enum": IMPACT_METRICS},
        "direction": {"type": "string", "enum": ["increase", "decrease", "uncertain"]},
        "basis": {"type": "string", "enum": ["stated", "inferred"]},
        "note": _STR,
        "reason": _STR}), 3)
    schema = _obj({
        "priorities": _arr(_obj({"title": _STR, "detail": _STR, "impacts": impacts, "citations": CITATIONS_SCHEMA}), 5),
        "outlook": _arr(_obj({"statement": _STR, "horizon": _STR, "impacts": impacts, "citations": CITATIONS_SCHEMA}), 5),
        # 言行对照已删除（用户 2026-12-08），targets 的结果不再入库。
        # 暂时保留在 prompt / schema 里：一改 prompt，已有缓存和回归样例都会失效，需要重跑 MD&A。
        "targets": _arr(_obj({
            "statement": _STR,
            "metric_ref": {"type": "string", "enum": [*IMPACT_METRICS, "none"]},
            "direction": {"type": "string", "enum": ["increase", "decrease", "maintain", "other"]},
            "horizon": _STR,
            "citations": CITATIONS_SCHEMA}), 6),
    })
    prompt = f"""任务：阅读 {filing.form}（财年 {filing.fiscal_year}）Item 7 MD&A，整理管理层的战略和前瞻表述。

写法要求：极简短语，不写“管理层表示”“原文称”之类的引导语；三个字段之间不要重复同一件事；原文没有就返回空列表。

- priorities：最重要的战略重点，最多 5 条。title 不超过 10 字；detail 不超过 30 字，只写“做什么、为什么”。
- outlook：对下一期或未来的展望、预期、指引，最多 5 条。statement 不超过 30 字；horizon 写时间范围（如“下一财年”“未来几年”），原文没写就填空字符串。
- targets：可以在下一年检验的具体预期或承诺（例如“Capex 继续增加”“Operating Margin 下降”），最多 6 条，statement 不超过 25 字；与 outlook 重复的也要列出（这里用于下一年核对）。
  metric_ref：能对应到下列指标之一就填指标 id，否则填 none；direction 为该指标的预期方向。
  可选指标：{metric_list}
  风险提示类的泛泛表述（“可能”“如果”）不算目标。原文没有可检验的目标就返回空列表。
- priorities 和 outlook 的每一条都给 impacts：这件事预计影响哪些财务指标（最多 3 个，从上面的可选指标里选 metric_ref），
  direction 为可能的方向（increase / decrease / uncertain）；basis：原文明确说了这种影响填 stated，
  是你根据原文合理推断的填 inferred（推断要保守，只写直接、明显的影响）；note 不超过 20 字，说明影响途径（如“折旧增加压低利润率”）；
  reason 写预计的理由和依据，50–100 字：原文具体说了什么（可概括原文表述，用中文），
  以及从这件事到该指标变化的逻辑链（例如“投入增加 → 折旧 / 运营成本上升 → 利润率承压”）；
  inferred 的要说明推断依据和不确定之处。reason 不写数字。
  看不出对财务指标有明显影响就返回空列表。
不要写任何数字，包括原文里的指引数字（这些在 citations 的原文里可以核对）。

{bundle.render()}"""

    def apply(session: Session, result: TaskResult, stats: CitationStats) -> None:
        session.execute(delete(MdnaItem).where(MdnaItem.filing_id == filing.id))
        d = result.data
        meta = {"model": result.cache.model}
        for kind, key in (("priority", "priorities"), ("outlook", "outlook")):
            for i, e in enumerate(d.get(key, []), 1):
                entry = resolve_entry(e, bundle, stats)
                session.add(MdnaItem(company_id=company.id, filing_id=filing.id, kind=kind, seq=i,
                                     data={**entry, **meta}, llm_cache_id=result.cache.id))

    return TaskSpec("summarize_mdna", filing, bundle, prompt, schema, apply)
