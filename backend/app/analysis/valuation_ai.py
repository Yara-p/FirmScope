"""估值 tab 的 AI 小结：估值小结（放在估值指标下面）+ 策略小结（放在投资策略下面），一次调用（用户 2026-12-06）。

数字规则（SPEC 原则 1）：
- 材料里给 LLM 看规则计算好的数字（估值倍数、自身分位、行业值、策略判断、DCF、隐含增长），只用于判断方向和轻重。
- LLM 正文只能用占位符 {key} 引用数字；生成时把这一刻的数值快照存下来，显示时用快照填入，
  所以文字和数字永远对应同一时点（股价每天变，文字旁边标“基于 某日 股价”）。
- 正文出现占位符以外的数字 → 整条丢弃并记录。
- 按需生成（点按钮），结果存 company_summaries（kind = valuation_ai，挂在最新一份申报上），LLM 调用本身走 llm_cache。
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.analysis.metrics import load_metric_defs
from app.llm.service import TaskContext, run_json_task
from app.models import Company, CompanySummary, Filing

TASK = "summarize_valuation"
PROMPT_VERSION = "v3"
KIND = "valuation_ai"
TONES = ["positive", "negative", "mixed"]
PLACEHOLDER = re.compile(r"\{([a-z0-9_]+)\}")

SYSTEM = """你是 FirmScope 的估值研究助手，为一位做中长线美股投资的个人投资者解读估值。

必须遵守：
1. 只依据用户消息里的材料（程序按规则计算好的估值指标、历史分位、行业值、投资策略判断、DCF 和反推增长），不使用外部知识，不猜测材料以外的事实。
2. 正文里不能直接写任何数字（金额、百分比、倍数、年份、条数都不行）。需要数字时只能写占位符 {key}，key 只能用材料里方括号中列出的 key，程序会填入准确值。没有对应 key 的数字就用“明显”“略”“大幅”之类的定性描述。
3. 用专业表达（低估 / 高估、相对行业折价 / 溢价、历史分位、估值低位 / 高位），必要时紧跟一句白话解释；不用“便宜”“贵”作结论。
4. 不给买卖建议，不写目标价，不说“建议买入 / 卖出 / 持有”；只解释估值处在什么位置、为什么、取决于什么。
5. 用中文写；指标名和策略名一律用英文（如 P/E、EV / Sales、FCF Yield、Quality Investing）。
6. 写法：直接给判断和原因，不写“根据材料”“数据显示”之类的引导语，不写“不是……而是……”句式，不写空话套话。"""


def _fmt(v: float | None, unit: str) -> str:
    if v is None:
        return "—"
    if unit == "ratio":
        return f"{v * 100:.1f}%"
    if unit == "x":
        return f"{v:.1f}x"
    if unit == "usd":
        return f"${v:,.2f}"
    if unit == "pctl":      # 分位：取整，和界面上的分位一致
        return f"{v * 100:.0f}%"
    return f"{v:,.2f}"


# ---------------------------------------------------------------- 材料与可引用的数值


def build_material(page: dict[str, Any]) -> tuple[str, dict[str, dict[str, Any]], list[str]]:
    """返回 (材料文本, 数值快照 {key: {value, unit}}, refs 可选值)。"""
    values: dict[str, dict[str, Any]] = {}

    def put(key: str, v: float | None, unit: str) -> str:
        if v is None:
            return "—"
        values[key] = {"value": v, "unit": unit}
        return f"[{key}] {_fmt(v, unit)}"

    price = (page.get("price") or {}).get("close")
    lines = [f"公司：{page['name']}（{page['ticker']}），行业（Damodaran）：{(page.get('industry') or {}).get('damodaran')}",
             f"当前股价：{put('price', price, 'usd')}（{(page.get('price') or {}).get('day')}）", "",
             "=== 估值指标（当前值 | 自身 5 年分位：比多少比例的月份高 | 行业值）===",
             "倍数类越低估值越低；收益率类（Yield）越高估值越低。"]
    for m in page["metrics"]:
        mid, unit = m["metric_id"], m["unit"]
        cur = put(mid, m["current"].get("value"), unit)
        if cur == "—":
            lines.append(f"- {m['name_en']}：暂无（{m['current'].get('unavailable_reason')}）")
            continue
        parts = [f"- {m['name_en']}：{cur}"]
        w5 = ((m.get("history") or {}).get("windows") or {}).get("5y") or {}
        if w5.get("percentile") is not None:
            parts.append(f"5 年分位 {put(mid + '_pct5y', w5['percentile'], 'pctl')}，"
                         f"5 年中位数 {put(mid + '_median5y', w5['stats']['median'], unit)}")
        w3 = ((m.get("history") or {}).get("windows") or {}).get("3y") or {}
        if w3.get("percentile") is not None:
            parts.append(f"3 年分位 {put(mid + '_pct3y', w3['percentile'], 'pctl')}")
        ind = m.get("industry")
        if ind and mid != "peg":
            parts.append(f"行业 {put(mid + '_industry', ind['value'], unit)}"
                         + (f"（{m['industry_signal']['text']}）" if m.get("industry_signal") else ""))
        lines.append("；".join(parts))
        rd = (m.get("reading") or {}).get("5y") or {}
        if rd.get("now"):
            lines.append(f"  规则解读：{rd['now']}" + (f" 意味着：{rd['implies']}" if rd.get("implies") else ""))

    lines += ["", "=== 投资策略（规则判断）==="]
    refs = sorted(values)
    for s in page.get("strategies") or []:
        refs.append(f"strategy:{s['key']}")
        crit = "；".join(f"{r['mark']} {r['text'] or r['name_en'] + '（' + (r.get('unavailable_reason') or '') + '）'}"
                        for r in s["results"])
        lines.append(f"- [strategy:{s['key']}] {s['name']}：{s['verdict_label']}。{s.get('question') or ''} {crit}")
        for r in s["results"]:
            if r.get("explain"):
                lines.append(f"  · {r['name_en']}：{r['explain']}")

    d = page.get("dcf") or {}
    if d:
        sc = d["scenarios"]
        dist = d.get("distribution") or {}
        refs += ["dcf", "implied_growth"]
        lines += ["", "=== [dcf] DCF Scenario Analysis（每股价值）===",
                  f"Bear {put('dcf_bear', sc['bear']['per_share'], 'usd')}，Base {put('dcf_base', sc['base']['per_share'], 'usd')}，"
                  f"Bull {put('dcf_bull', sc['bull']['per_share'], 'usd')}（极端组合）；1 万次模拟 "
                  f"P10 {put('dcf_p10', dist.get('p10'), 'usd')}、P50 {put('dcf_p50', dist.get('p50'), 'usd')}、"
                  f"P90 {put('dcf_p90', dist.get('p90'), 'usd')}，P50 相对股价 {put('dcf_upside', dist.get('p50_upside'), 'ratio')}，"
                  f"{put('dcf_share_above', dist.get('price_share_above'), 'ratio')} 的模拟价值高于现价"]
        for s in ("bear", "base", "bull"):
            ex = sc[s].get("explain") or {}
            lines.append(f"- {sc[s]['label']}：" + "；".join(ex.get("assumptions") or []))
        ig = d.get("implied_growth") or {}
        if ig.get("value") is not None:
            lines += ["", "=== [implied_growth] 反推隐含增长 ===",
                      f"股价隐含第 1–5 年营收增速 {put('implied_growth', ig['value'], 'ratio')}"]
            for c in ig.get("compare") or []:
                if c.get("value") is not None:
                    lines.append(f"- {c['name_en']}：{put('cmp_' + c['key'], c['value'], 'ratio')}")
    rng = page.get("range") or {}
    if rng.get("conclusion"):
        refs.append("range")
        lines += ["", "=== [range] 估值区间汇总 ===", rng["conclusion"]["text"]]
        for b in rng["bars"]:
            if b.get("verdict"):
                lines.append(f"- {b['label']}：{b['verdict']['text']}")
    refs = sorted(set(refs))
    return "\n".join(lines), values, refs


def _allowed_tokens() -> re.Pattern[str]:
    names = {d["name_en"] for d in load_metric_defs().values() if re.search(r"\d", d["name_en"])}
    names |= {"10-K", "10-Q", "10Y", "52W", "3Y", "5Y", "12-1M", "10M", "S&P 500", "P/E", "EV / EBIT"}
    pats = [re.escape(n) for n in sorted(names, key=len, reverse=True)]
    # 描述时间窗口的写法（不是数据）：3 / 5 / 10 年、52 周、10 / 12 个月、第 1–5 年
    pats += [r"第\s*\d+\s*[–-]\s*\d+\s*年", r"(?<!\d)(?:3|5|10)\s*年", r"(?<!\d)52\s*周", r"(?<!\d)(?:10|12)\s*个月"]
    return re.compile("|".join(pats))


def check_text(text: str, keys: set[str]) -> str | None:
    for m in PLACEHOLDER.finditer(text):
        if m.group(1) not in keys:
            return f"未知占位符 {m.group(0)}"
    rest = _allowed_tokens().sub("", PLACEHOLDER.sub("", text))
    if re.search(r"[0-9０-９]", rest):
        return "正文含有占位符以外的数字"
    if "{" in rest or "}" in rest:
        return "占位符格式错误"
    return None


def render(text: str, values: dict[str, dict[str, Any]]) -> str:
    return PLACEHOLDER.sub(lambda m: _fmt(values[m.group(1)]["value"], values[m.group(1)]["unit"])
                           if m.group(1) in values else m.group(0), text)


# ---------------------------------------------------------------- 生成与读取


def _schema(refs: list[str]) -> dict[str, Any]:
    point = {"type": "object", "additionalProperties": False, "required": ["title", "tone", "text", "refs"],
             "properties": {"title": {"type": "string"}, "tone": {"type": "string", "enum": TONES},
                            "text": {"type": "string"},
                            "refs": {"type": "array", "minItems": 1, "maxItems": 6,
                                     "items": {"type": "string", "enum": refs or ["none"]}}}}
    block = {"type": "object", "additionalProperties": False, "required": ["headline", "points"],
             "properties": {"headline": {"type": "string"}, "points": {"type": "array", "items": point, "maxItems": 4}}}
    return {"type": "object", "additionalProperties": False, "required": ["valuation", "strategies"],
            "properties": {"valuation": block, "strategies": block}}


def _prompt(page: dict[str, Any], material: str) -> str:
    return f"""任务：为 {page['name']}（{page['ticker']}）的估值页写两段 AI 小结。读者已经能看到每个指标的数值和颜色，你要把它们串起来，说清“贵还是便宜、为什么、取决于什么”。

输出：
- valuation（估值小结，放在估值指标下面）：
  headline：一句话总评，不超过 40 字。
  points：3–4 条，按重要性排序。至少一条专门解释关键指标（例如 P/E、EV/EBITDA、FCF Yield）：当前值和自身历史、行业相比处在什么位置，说明市场在定价什么（参考材料里的“规则解读”，用自己的话讲清推理）。其余覆盖：DCF 与隐含增长说明市场在假设什么、各种方法是否一致。
- strategies（策略小结，放在投资策略下面）：
  headline：一句话说明这家公司现在最像哪类投资风格的标的，不超过 40 字。
  points：2–4 条。说明符合 / 不符合的策略背后的原因（哪些规则满足、哪些没满足、意味着什么），以及相互矛盾的信号（例如质量好但动量弱）如何理解。
- 每条：title 不超过 12 字；tone：positive / negative / mixed；text 60–140 字，写清判断和原因，需要数字时用占位符（例如“P/E 为 {{pe}}，处于 5 年 {{pe_pct5y}} 分位”）；refs 列出依据的 key（方括号里的）。

{material}"""


def latest_filing(session: Session, company: Company) -> Filing | None:
    return session.scalars(select(Filing).where(Filing.company_id == company.id)
                           .order_by(Filing.filing_date.desc(), Filing.id.desc())).first()


def generate(session: Session, company: Company, page: dict[str, Any]) -> dict[str, Any]:
    if page.get("unsupported_reason"):
        raise ValueError(page["unsupported_reason"])
    filing = latest_filing(session, company)
    if filing is None:
        raise ValueError("没有申报记录")
    material, values, refs = build_material(page)
    result = run_json_task(session, task=TASK, prompt_version=PROMPT_VERSION, system=SYSTEM,
                           prompt=_prompt(page, material), schema=_schema(refs),
                           ctx=TaskContext(company_id=company.id, ticker=company.ticker))
    keys = set(values)
    rejected: list[dict[str, str]] = []
    out: dict[str, Any] = {}
    for sec in ("valuation", "strategies"):
        blk = result.data.get(sec) or {}
        head = blk.get("headline", "")
        why = check_text(head, keys)
        if why:
            rejected.append({"field": f"{sec}.headline", "text": head[:200], "reason": why})
            head = ""
        pts = []
        for p in blk.get("points", []):
            bad = check_text(p.get("title", ""), keys) or check_text(p.get("text", ""), keys)
            if bad:
                rejected.append({"field": f"{sec}.points", "text": (p.get("text") or "")[:200], "reason": bad})
                continue
            pts.append({"title": p["title"], "tone": p.get("tone"), "text": p["text"],
                        "refs": [r for r in p.get("refs", []) if r in refs]})
        out[sec] = {"headline": head, "points": pts}
    data = {**out, "values": values, "rejected": rejected,
            "price_day": (page.get("price") or {}).get("day"),
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "meta": {"llm_cache_id": result.cache.id, "model": result.cache.model,
                     "prompt_version": result.cache.prompt_version, "source": "llm", "cached": not result.called}}
    session.execute(delete(CompanySummary).where(CompanySummary.company_id == company.id, CompanySummary.kind == KIND))
    session.add(CompanySummary(company_id=company.id, filing_id=filing.id, kind=KIND, data=data,
                               llm_cache_id=result.cache.id))
    session.commit()
    return load(session, company) or {}


def load(session: Session, company: Company) -> dict[str, Any] | None:
    """读取已生成的小结，占位符用生成时的数值快照填入。"""
    row = session.scalars(select(CompanySummary).where(CompanySummary.company_id == company.id,
                                                       CompanySummary.kind == KIND)
                          .order_by(CompanySummary.created_at.desc())).first()
    if row is None:
        return None
    d = row.data
    vals = d.get("values") or {}
    out: dict[str, Any] = {"price_day": d.get("price_day"), "generated_at": d.get("generated_at"),
                           "model": (d.get("meta") or {}).get("model"), "rejected": len(d.get("rejected") or [])}
    for sec in ("valuation", "strategies"):
        blk = d.get(sec) or {}
        out[sec] = {"headline": render(blk.get("headline", ""), vals),
                    "points": [{**p, "title": render(p["title"], vals), "text": render(p["text"], vals)}
                               for p in blk.get("points", [])]}
    return out
