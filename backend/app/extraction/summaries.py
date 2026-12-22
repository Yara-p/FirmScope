"""财务小结与综合总结（用户 2026-12-04）。

- summarize_financials：读最近 5 个财年的结构化指标和红旗，写“财务小结”（放在关键财务下面）；
  同一次调用里还写关键财务每个分组的小结（结论 + 理由，用户 2026-12-06）和每条红旗的推理（为什么触发 / 没触发、影响和风险）。
- summarize_company：综合画像、业务板块、财务小结、风险、红旗、战略，写“综合总结”（页面最底部），给出基本面倾向。

用户选择“LLM 直接写”，但数字规则不变（SPEC 原则 1）：
- LLM 只能用占位符引用数字：{metric_id}（最新财年值）、{metric_id:yoy}（较上年变化）、{metric_id:FY2024}（某财年值）。
  显示时由 research API 从 metric_values 取值填入；正文里出现任何其他数字的条目整条丢弃并记录。
- 每条结论带 refs（指标 id、红旗 id、风险 / 战略 / 板块条目编号），程序解析成出处（指标 + 财年，或原条目的 citations）。
- 输入（材料）里给 LLM 看数字，是为了让它判断方向和轻重；它写出的数字不会被使用。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from collections.abc import Iterable
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.analysis.metrics import load_metric_defs
from app.extraction.common import Bundle, CitationStats
from app.llm.service import TaskResult
from app.models import Company, CompanySummary, Filing, MetricValue

SUMMARY_SYSTEM = """你是 FirmScope 的财报研究助手，为一位做中长线美股投资的个人投资者写公司分析。

必须遵守：
1. 只依据用户消息里给出的材料（程序从 SEC XBRL 计算的指标、红旗检测结果、以及已从 10-K / 10-Q 整理好的条目），不使用外部知识。
2. 正文里不能直接写任何数字（金额、百分比、倍数、天数、年份、条数都不行）。需要数字时只能写占位符，程序会填入准确值：
   {metric_id} = 最新财年值；{metric_id:yoy} = 较上年变化；{metric_id:FY2024} = 指定财年的值（只能用材料表里出现的财年）。
   metric_id 只能用材料里列出的 id。没有对应指标的数字就不要写，改用“明显”“小幅”“连续”之类的定性描述。
   标为“股价口径”的估值指标只能写 {metric_id}（当前值），不能加 :yoy 或 :FY。
3. 每条结论在 refs 里列出依据的编号（材料里方括号中的 id），至少一个。
4. 用中文写；财务指标和会计科目名一律用英文（如 Revenue、Operating Margin、Free Cash Flow）。
5. 写法：直接给判断和原因，不写“根据材料”“数据显示”之类的引导语，不写“不是……而是……”句式，不写空话套话。"""

# 财务小结的指标范围：核心报表科目 + 指标卡 + 几个补充（只列有数据的）
FIN_METRICS = [
    "revenue", "gross_profit", "operating_income", "net_income", "eps_diluted", "operating_cash_flow", "capex",
    "free_cash_flow", "revenue_yoy", "revenue_cagr_3y", "gross_margin", "operating_margin", "net_margin",
    "roe", "roic", "fcf_margin", "ocf_to_net_income", "sbc_to_revenue", "dso", "dio",
    "total_debt", "net_debt", "net_debt_to_ebitda", "interest_coverage", "current_ratio", "debt_to_assets",
    "goodwill_to_assets", "diluted_shares", "diluted_shares_change",
]
YEARS = 5
# 红旗推理只写这些状态（不适用 / 暂无数据的不写）
FLAG_REASON_STATUSES = ("alert", "watch", "ok")

PLACEHOLDER = re.compile(r"\{([a-z0-9_]+)(?::(yoy|FY\d{4}))?\}")
# 允许出现在正文里的、本身带数字的写法：指标英文名、表单名
_ALLOWED_DIGIT_TOKENS = re.compile(r"10-K|10-Q|8-K|Item\s*\d+[A-C]?|3Y CAGR")

VERDICTS = {"strong": "基本面偏强", "neutral": "基本面中性", "weak": "基本面偏弱"}
TONES = ["positive", "negative", "mixed"]


# ---------------------------------------------------------------- 数字占位符

def fmt_value(v: float | None, unit: str) -> str:
    """给 LLM 看的材料格式（只用于输入，不用于显示）。"""
    if v is None:
        return "—"
    if unit == "ratio":
        return f"{v * 100:.1f}%"
    if unit == "x":
        return f"{v:.2f}x"
    if unit == "days":
        return f"{v:.0f} 天"
    if unit == "USD/shares":
        return f"${v:.2f}"
    if unit == "shares":
        return f"{v / 1e9:.2f}B shares"
    a = abs(v)
    return f"{'-' if v < 0 else ''}${a / 1e9:.2f}B" if a >= 1e9 else f"{'-' if v < 0 else ''}${a / 1e6:.0f}M"


def check_text(text: str, allowed_ids: set[str], years: set[int],
               price_ids: frozenset[str] = frozenset()) -> str | None:
    """返回 None 表示通过；否则返回丢弃原因。price_ids：股价口径的估值指标，只能引用当前值。"""
    for m in PLACEHOLDER.finditer(text):
        if m.group(1) not in allowed_ids:
            return f"未知指标占位符 {m.group(0)}"
        if m.group(1) in price_ids and m.group(2):
            return f"股价口径指标只能引用当前值 {m.group(0)}"
        if m.group(2) and m.group(2).startswith("FY") and int(m.group(2)[2:]) not in years:
            return f"财年超出材料范围 {m.group(0)}"
    rest = _ALLOWED_DIGIT_TOKENS.sub("", PLACEHOLDER.sub("", text))
    if re.search(r"[0-9０-９]", rest):
        return "正文含有占位符以外的数字"
    if "{" in rest or "}" in rest:
        return "占位符格式错误"
    return None


def placeholders(texts: Iterable[str]) -> set[tuple[str, str | None]]:
    out: set[tuple[str, str | None]] = set()
    for t in texts:
        for m in PLACEHOLDER.finditer(t or ""):
            out.add((m.group(1), m.group(2)))
    return out


# ---------------------------------------------------------------- 材料

def _fy_rows(session: Session, company: Company, ids: list[str]) -> dict[tuple[str, int], MetricValue]:
    rows = session.execute(select(MetricValue).where(
        MetricValue.company_id == company.id, MetricValue.period_type == "FY",
        MetricValue.metric_id.in_(ids))).scalars().all()
    return {(r.metric_id, r.fiscal_year): r for r in rows}


@dataclass
class MetricMaterial:
    table: str
    ids: set[str]
    years: set[int]
    price_ids: frozenset[str]
    groups: list[str]
    price_label: str | None

    def check(self, text: str) -> str | None:
        return check_text(text, self.ids, self.years, self.price_ids)


def metric_material(session: Session, company: Company, fy: int, info: dict[str, Any]) -> MetricMaterial:
    """指标表给 LLM 看（只用于输入）。分组与页面“关键财务”的分组一致；附行业对比说明。"""
    defs = load_metric_defs()
    years = list(range(fy - YEARS + 1, fy + 1))
    cards = info.get("cards") or []
    card_ids = {c["metric_id"] for c in cards}
    groups: list[str] = []
    by_group: dict[str, list[dict[str, Any]]] = {}
    for c in cards:
        g = c.get("group") or "Other"
        if g not in by_group:
            groups.append(g)
            by_group[g] = []
        by_group[g].append(c)
    extra = [m for m in FIN_METRICS if m not in card_ids]
    for f in info.get("red_flags") or []:
        for e in f.get("evidence") or []:
            if e["metric_id"] not in card_ids and e["metric_id"] not in extra:
                extra.append(e["metric_id"])
    by = _fy_rows(session, company, [c["metric_id"] for c in cards if c.get("period_type") != "PRICE"] + extra)
    ids: set[str] = set()
    price_ids: set[str] = set()
    price_label = None
    head = f"| id | 指标 | {' | '.join(f'FY{y}' for y in years)} | 行业对比 |"
    sep = "|" + "---|" * (len(years) + 3)
    out: list[str] = []
    for g in [*groups, "报表科目与其他"]:
        rows = by_group.get(g) or [{"metric_id": m} for m in extra]
        lines = []
        for c in rows:
            mid = c["metric_id"]
            d = defs.get(mid)
            if d is None:
                continue
            bench = (c.get("benchmark") or {}).get("explain") or ""
            if c.get("period_type") == "PRICE":
                v = (c.get("current") or {}).get("value")
                if v is None:
                    continue
                price_label = price_label or (c.get("current") or {}).get("label")
                price_ids.add(mid)
                ids.add(mid)
                lines.append(f"| [{mid}] | {d['name_en']}（股价口径） | {fmt_value(v, d['unit'])} | {bench} |")
                continue
            vals = [by.get((mid, y)) for y in years]
            if not any(v is not None and v.value is not None for v in vals):
                continue
            ids.add(mid)
            cells = [fmt_value(v.value if v else None, d["unit"]) for v in vals]
            lines.append(f"| [{mid}] | {d['name_en']} | {' | '.join(cells)} | {bench} |")
        if lines:
            price_group = all(c.get("period_type") == "PRICE" for c in rows)
            h = (f"| id | 指标 | 当前值（{price_label}） | 行业对比 |\n|---|---|---|---|" if price_group
                 else f"{head}\n{sep}")
            out.append(f"--- {g} ---\n{h}\n" + "\n".join(lines))
    shown = [g for g in groups if any(c["metric_id"] in ids for c in by_group[g])]
    return MetricMaterial("\n\n".join(out), ids, set(years), frozenset(price_ids), shown, price_label)


def red_flag_reason_material(flags: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """每条红旗的规则、状态和规则给出的说明（含数字，只用于输入）。"""
    rows = [f for f in flags if f.get("status") in FLAG_REASON_STATUSES]
    lines = [f"- [flag:{f['id']}] {f['name']}（{f.get('status_label') or f['status']}）；规则：{f.get('rule') or ''}；"
             f"结果：{f.get('summary') or ''}" for f in rows]
    return "\n".join(lines) or "（无）", [f["id"] for f in rows]


def red_flag_material(flags: list[dict[str, Any]]) -> tuple[str, set[str]]:
    hit = [f for f in flags if f.get("status") in ("alert", "watch")]
    ok = [f for f in flags if f.get("status") == "ok"]
    lines = [f"- [flag:{f['id']}] {f['name']}（{f.get('status_label') or f['status']}）：{f.get('summary', '')}" for f in hit]
    if ok:
        lines.append("- 未触发：" + "、".join(f["name"] for f in ok))
    return "\n".join(lines) or "（无）", {f"flag:{f['id']}" for f in hit}


# ---------------------------------------------------------------- 结果整理

def _entry_out(e: dict[str, Any], keys: list[str], mm: MetricMaterial,
               ref_index: dict[str, Any], rejected: list[dict[str, str]]) -> dict[str, Any] | None:
    for k in keys:
        why = mm.check(e.get(k) or "")
        if why:
            rejected.append({"field": k, "text": (e.get(k) or "")[:200], "reason": why})
            return None
    refs = [r for r in e.get("refs", []) if r in ref_index]
    out = {k: e.get(k) for k in e if k != "refs"}
    out["refs"] = [ref_index[r] for r in refs]
    return out


def _metric_ref(mid: str, fy: int) -> dict[str, Any]:
    return {"type": "metric", "id": mid, "fiscal_year": fy}


def _store(session: Session, company: Company, filing: Filing, kind: str, data: dict[str, Any],
           result: TaskResult) -> None:
    session.execute(delete(CompanySummary).where(CompanySummary.filing_id == filing.id, CompanySummary.kind == kind))
    data["meta"] = {"llm_cache_id": result.cache.id, "model": result.cache.model,
                    "prompt_version": result.cache.prompt_version, "source": "llm"}
    session.add(CompanySummary(company_id=company.id, filing_id=filing.id, kind=kind, data=data,
                               llm_cache_id=result.cache.id))


def _obj(props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _arr(item: dict[str, Any], n: int) -> dict[str, Any]:
    return {"type": "array", "items": item, "maxItems": n}


_STR = {"type": "string"}


def _refs_schema(ids: list[str]) -> dict[str, Any]:
    return {"type": "array", "minItems": 1, "maxItems": 6, "items": {"type": "string", "enum": ids or ["none"]}}


# ---------------------------------------------------------------- 1. 财务小结

def financial_summary_spec(session: Session, company: Company, filing: Filing):  # -> TaskSpec | None
    from app.analysis.company_info import build_company_info
    from app.extraction.tasks import TaskSpec

    fy = filing.fiscal_year
    if fy is None:
        return None
    info = build_company_info(session, company)
    mm = metric_material(session, company, fy, info)
    if not mm.ids:
        return None
    ids = mm.ids
    flags_text, flag_ids = red_flag_material(info.get("red_flags") or [])
    reason_text, reason_ids = red_flag_reason_material(info.get("red_flags") or [])
    ref_ids = sorted(ids) + sorted(flag_ids)
    point = _obj({"title": _STR, "tone": {"type": "string", "enum": TONES}, "text": _STR, "refs": _refs_schema(ref_ids)})
    group = _obj({"group": {"type": "string", "enum": mm.groups or ["none"]},
                  "tone": {"type": "string", "enum": TONES},
                  "conclusion": _STR, "reasons": _arr(_STR, 3), "refs": _refs_schema(sorted(ids))})
    flag = _obj({"id": {"type": "string", "enum": reason_ids or ["none"]}, "reasoning": _STR, "impact": _STR})
    schema = _obj({"headline": _STR, "points": _arr(point, 5), "groups": _arr(group, len(mm.groups) or 1),
                   "red_flags": _arr(flag, len(reason_ids) or 1)})
    price_note = f"（估值类指标为股价口径：{mm.price_label}）" if mm.price_label else ""
    prompt = f"""任务：根据 {company.name}（{company.ticker}）最近 {YEARS} 个财年的财务数据，写三部分内容，放在页面“关键财务”模块里。
读者已经能看到指标卡和三年报表，你要做的是把数字串起来、给出判断：哪些在变好、哪些在变差、彼此之间有什么关系（例如增长靠什么、利润率为什么变、现金流和利润是否一致、资本开支和负债的变化意味着什么）。
写法：先给结论，再给观点和理由；数据只是支撑理由的证据，不要罗列数字。

1. 财务小结（整体）
- headline：一句话总评，不超过 40 字。
- points：3–5 条要点，按重要性排序，覆盖增长、盈利、现金流、资产负债 / 股东回报中最值得说的方面；没有值得说的方面就不写。
  title：不超过 12 字的短语（如“利润率连续扩张”“资本开支大幅上升”）；tone：positive / negative / mixed；
  text：80–150 字，写清变化、原因或指标之间的联系、意味着什么；需要数字时用占位符，例如“Operating Margin 升至 {{operating_margin}}，较上年 {{operating_margin:yoy}}”。
  refs：依据的指标 id 或红旗 id。触发的红旗如果重要，要写进对应要点。

2. groups：指标表里每个分组（{"、".join(mm.groups)}）各一条。
- conclusion：这一组的结论，一句话，不超过 25 字（如“盈利能力强且仍在提升”“杠杆低，偿债无压力”）；
- reasons：1–3 条理由，每条不超过 50 字，说明为什么得出这个结论（趋势、指标之间的关系、和行业对比）；可以用少量占位符作证据；
- tone：positive / negative / mixed；refs：这一组里依据的指标 id。
- 估值类分组{price_note}：说清当前估值相对行业、相对公司自身盈利和增长处在什么位置、市场隐含了什么预期；不给买卖建议。

3. red_flags：下面每条红旗规则各一条（触发的和未触发的都要写）。
- reasoning：为什么触发或没有触发，50–120 字：这条规则在查什么问题、这家公司的情况怎样、原因可能是什么；触发的要讲清楚是不是真问题（有没有合理解释）。
- impact：触发的写会带来什么影响和风险，不超过 60 字（例如“利润含金量下降，可能提前确认收入”）；未触发的写空字符串。

=== 指标（FY = 公司财年，GAAP；id 在方括号里；行业对比来自 Damodaran / QFR 汇总值）===
{mm.table}

=== 红旗检测 ===
{flags_text}

=== 红旗规则与结果（red_flags 用）===
{reason_text}"""

    ref_index = {**{m: _metric_ref(m, fy) for m in ids},
                 **{f: {"type": "red_flag", "id": f.split(":", 1)[1]} for f in flag_ids}}

    def apply(session: Session, result: TaskResult, stats: CitationStats) -> None:
        d = result.data
        rejected: list[dict[str, str]] = []
        headline = d.get("headline", "")
        if mm.check(headline):
            rejected.append({"field": "headline", "text": headline[:200], "reason": mm.check(headline) or ""})
            headline = ""
        points = [p for p in (_entry_out(x, ["title", "text"], mm, ref_index, rejected)
                              for x in d.get("points", [])) if p]
        groups: dict[str, Any] = {}
        for g in d.get("groups", []):
            if g.get("group") not in mm.groups:
                continue
            why = mm.check(g.get("conclusion", ""))
            if why:
                rejected.append({"field": f"groups.{g['group']}.conclusion", "text": g.get("conclusion", "")[:200],
                                 "reason": why})
                continue
            reasons = []
            for r in g.get("reasons", []):
                why = mm.check(r)
                if why:
                    rejected.append({"field": f"groups.{g['group']}.reasons", "text": r[:200], "reason": why})
                else:
                    reasons.append(r)
            groups[g["group"]] = {"conclusion": g["conclusion"], "tone": g.get("tone"), "reasons": reasons,
                                  "refs": [ref_index[r] for r in g.get("refs", []) if r in ref_index]}
        flags: dict[str, Any] = {}
        for f in d.get("red_flags", []):
            if f.get("id") not in reason_ids:
                continue
            bad = next((w for w in (mm.check(f.get("reasoning", "")), mm.check(f.get("impact", ""))) if w), None)
            if bad:
                rejected.append({"field": f"red_flags.{f['id']}", "text": f.get("reasoning", "")[:200], "reason": bad})
                continue
            flags[f["id"]] = {"reasoning": f["reasoning"], "impact": f.get("impact") or ""}
        _store(session, company, filing, "financial",
               {"fiscal_year": fy, "headline": headline, "points": points, "groups": groups, "red_flags": flags,
                "price_label": mm.price_label, "rejected": rejected}, result)

    return TaskSpec("summarize_financials", filing, Bundle(company), prompt, schema, apply,
                    system=SUMMARY_SYSTEM)


# ---------------------------------------------------------------- 2. 综合总结

def _lines(items: Iterable[str]) -> str:
    return "\n".join(items) or "（无）"


def company_summary_spec(session: Session, company: Company, filing: Filing):  # -> TaskSpec | None
    from app.analysis.company_info import build_company_info
    from app.analysis.research import build_research
    from app.extraction.tasks import TaskSpec

    fy = filing.fiscal_year
    if fy is None:
        return None
    res = build_research(session, company)
    info = build_company_info(session, company)
    mm = metric_material(session, company, fy, info)
    ids = mm.ids
    ref_index: dict[str, Any] = {}

    # 画像
    prof = res.get("profile") or {}
    prof_lines = []
    if prof.get("tagline"):
        prof_lines.append(f"[P0] 定位：{prof['tagline'].get('text', '')}")
        ref_index["P0"] = {"type": "profile", "citations": prof["tagline"].get("citations", [])}
    for key, label in (("revenue_model", "收入方式"), ("moat", "竞争优势"), ("key_dependencies", "关键依赖"),
                       ("customers", "客户")):
        for i, e in enumerate(prof.get(key) or [], 1):
            rid = f"P-{key}-{i}"
            prof_lines.append(f"[{rid}] {label}：{e.get('text', '')}。{e.get('detail', '')}")
            ref_index[rid] = {"type": "profile", "citations": e.get("citations", [])}

    # 业务板块（材料里给占比和增速，正文只能定性描述）
    seg_lines = []
    segs = res.get("segments") or {}
    for role in ("primary", "product"):
        g = segs.get(role)
        if not g:
            continue
        for i, s in enumerate(g.get("items", []), 1):
            rid = f"S-{role}-{i}"
            share = (s.get("share") or {}).get("value")
            yoy = (s.get("yoy") or {}).get("value")
            seg_lines.append(f"[{rid}] {s['name']}（{g['axis_label']}）：Revenue 占比 {fmt_value(share, 'ratio')}，"
                             f"同比 {fmt_value(yoy, 'ratio')}" + (f"；{(s.get('description') or {}).get('text', '')}"
                                                                  if s.get("description") else ""))
            ref_index[rid] = {"type": "segment", "name": s["name"],
                              "citations": (s.get("description") or {}).get("citations", [])}

    # 财务小结（已入库的结果，占位符原样给出）
    fin = session.execute(select(CompanySummary).where(CompanySummary.filing_id == filing.id,
                                                        CompanySummary.kind == "financial")).scalar_one_or_none()
    fin_lines = []
    if fin is not None:
        fin_lines.append(f"总评：{fin.data.get('headline', '')}")
        for i, p in enumerate(fin.data.get("points", []), 1):
            rid = f"F{i}"
            fin_lines.append(f"[{rid}] {p['title']}（{p['tone']}）：{p['text']}")
            ref_index[rid] = {"type": "financial_point", "title": p["title"], "refs": p.get("refs", [])}
    table = mm.table

    flags_text, flag_ids = red_flag_material(info.get("red_flags") or [])
    for f in flag_ids:
        ref_index[f] = {"type": "red_flag", "id": f.split(":", 1)[1]}
    for m in ids:
        ref_index[m] = _metric_ref(m, fy)

    # 风险：重要或有变化的条目
    risk_lines = []
    for i, r in enumerate((res.get("risks") or {}).get("merged") or [], 1):
        changed = r.get("status") in ("new", "intensified", "softened") or r.get("quarter")
        if r.get("status") == "removed" or not (r.get("importance") == "high" or changed):
            continue
        rid = f"R{i}"
        tag = r.get("status_label") if changed and r.get("status") != "continued" else ""
        q = r.get("quarter")
        risk_lines.append(f"[{rid}] {r.get('title') or r.get('heading')}（{r.get('category')}，{r.get('importance')}"
                          f"{'，' + tag if tag else ''}{'，最新 10-Q：' + q['status_label'] if q else ''}）："
                          f"{r.get('summary') or ''}{'；变化：' + r['change'] if r.get('change') else ''}")
        ref_index[rid] = {"type": "risk", "title": r.get("title"),
                          "citations": (r.get("summary_citations") or []) + (r.get("change_citations") or [])}

    # 战略
    st = res.get("strategy") or {}
    st_lines = []
    for key, label in (("priorities", "战略重点"), ("outlook", "展望")):
        for i, e in enumerate(st.get(key) or [], 1):
            rid = f"M-{key}-{i}"
            head = e.get("title") or e.get("statement") or ""
            impacts = "；".join(f"预计 {x['metric_ref']} {x['direction']}（{x.get('note', '')}）" for x in e.get("impacts") or [])
            st_lines.append(f"[{rid}] {label}：{head}。{e.get('detail', '')}{'；' + impacts if impacts else ''}")
            ref_index[rid] = {"type": "strategy", "title": head, "citations": e.get("citations", [])}

    ref_ids = sorted(ref_index)
    item = _obj({"title": _STR, "text": _STR, "refs": _refs_schema(ref_ids)})
    schema = _obj({
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "verdict_reason": _STR,
        "headline": _STR,
        "strengths": _arr(item, 4),
        "concerns": _arr(item, 4),
        "watch": _arr(item, 4),
    })
    prompt = f"""任务：综合下面关于 {company.name}（{company.ticker}，最新 10-K 为 FY{fy}）的各方面信息，写“综合总结”，放在公司信息页最底部。
读者已经看过画像、业务板块、财务、风险、红旗、战略各模块；这里要把它们连起来，判断这家公司基本面整体怎么样、最关键的驱动和隐患是什么。

输出：
- verdict：基本面倾向，strong（偏强）/ neutral（中性）/ weak（偏弱）。只看业务质量、成长、盈利、现金流、财务稳健和风险，不考虑估值和股价（没有股价数据）。
- verdict_reason：60–120 字，说明为什么是这个倾向，点出最关键的两三个因素。
- headline：一句话概括这家公司现在的状态，不超过 40 字。
- strengths：核心看点，2–4 条；concerns：主要隐忧，2–4 条；watch：之后要跟踪验证的事项（下一份 10-Q / 10-K 该看什么），2–4 条。
  每条 title 不超过 12 字；text 60–120 字，要把不同模块的信息串起来（例如“战略重点 X → 预计 Capex 上升 → Free Cash Flow 承压”，
  或“增长最快的板块 + 风险条目里对它的依赖”），不要只复述单个模块；refs 列出依据的编号。
- 需要数字时用占位符（见系统说明），例如 {{revenue_yoy}}；板块占比、增速等材料表以外的数字一律不写，用定性描述。

=== 公司画像 ===
{_lines(prof_lines)}

=== 业务板块（最新 10-K，XBRL）===
{_lines(seg_lines)}

=== 财务小结（占位符会在页面上填入数值）===
{_lines(fin_lines)}

=== 指标（FY，GAAP；id 在方括号里）===
{table}

=== 红旗检测 ===
{flags_text}

=== 风险因素（只列重要或有变化的条目）===
{_lines(risk_lines)}

=== 未来战略（10-K MD&A）===
{_lines(st_lines)}"""

    def apply(session: Session, result: TaskResult, stats: CitationStats) -> None:
        d = result.data
        rejected: list[dict[str, str]] = []
        out: dict[str, Any] = {"fiscal_year": fy, "verdict": d.get("verdict"),
                               "verdict_label": VERDICTS.get(d.get("verdict", ""), "")}
        for k in ("verdict_reason", "headline"):
            v = d.get(k, "")
            why = mm.check(v)
            if why:
                rejected.append({"field": k, "text": v[:200], "reason": why})
                v = ""
            out[k] = v
        for k in ("strengths", "concerns", "watch"):
            out[k] = [e for e in (_entry_out(x, ["title", "text"], mm, ref_index, rejected)
                                  for x in d.get(k, [])) if e]
        out["rejected"] = rejected
        _store(session, company, filing, "overall", out, result)

    return TaskSpec("summarize_company", filing, Bundle(company), prompt, schema, apply,
                    system=SUMMARY_SYSTEM)
