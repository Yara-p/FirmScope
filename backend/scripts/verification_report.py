r"""生成人工核对清单：关键科目逐年数值 + 用的 XBRL 标签 + SEC 原始申报链接。

用法（在 backend/ 下，先跑过管道）：
    .venv\Scripts\python scripts/verification_report.py MSFT
输出：docs/verification/<TICKER>_stage1.md
"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.analysis.metrics import load_metric_defs  # noqa: E402
from app.config import REPO_ROOT  # noqa: E402
from app.data_sources.sec import filing_url  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Company, Filing, MetricValue  # noqa: E402

LINE_ITEMS = ["revenue", "gross_profit", "operating_income", "net_income", "eps_diluted",
              "operating_cash_flow", "capex", "free_cash_flow", "total_debt"]
RATIOS = ["gross_margin", "operating_margin", "net_margin", "roe", "roic", "ocf_to_net_income",
          "current_ratio", "net_debt_to_ebitda", "dso", "diluted_shares_change"]
YEARS = 5


def fmt(v, unit):
    if v is None:
        return "暂无"
    if unit == "USD":
        return f"{v / 1e6:,.0f}"
    if unit == "ratio":
        return f"{v * 100:.1f}%"
    if unit == "USD/shares":
        return f"{v:.2f}"
    return f"{v:,.2f}"


def main(ticker: str) -> Path:
    defs = load_metric_defs()
    with SessionLocal() as s:
        c = s.scalar(select(Company).where(Company.ticker == ticker.upper()))
        rows = s.scalars(select(MetricValue).where(MetricValue.company_id == c.id)).all()
        filings = {f.accession_number: f for f in s.scalars(select(Filing).where(Filing.company_id == c.id))}

    fy = {(r.metric_id, r.fiscal_year): r for r in rows if r.period_type == "FY"}
    years = sorted({r.fiscal_year for r in rows if r.period_type == "FY" and r.metric_id == "revenue"
                    and r.value is not None})[-YEARS:]

    def link(acc):
        f = filings.get(acc)
        return f"[{f.form} {f.filing_date}]({f.url})" if f else f"[{acc}]({filing_url(c.cik, acc)})"

    out = [f"# {c.name}（{c.ticker}）阶段 1 核对清单", "",
           f"CIK {c.cik} · SIC {c.sic} {c.sic_description} · 财年截止 {c.fiscal_year_end[:2]}-{c.fiscal_year_end[2:]}", "",
           "请把下表数字和 10-K 原文核对。金额单位：百万美元（EPS 为美元）。",
           "“来源”是该数值最新出现的申报；若后来被重述，会标注 ⚠ 重述，并列出旧值。", ""]

    out += ["## 1. 关键科目（财年）", "", "| 科目 | " + " | ".join(f"FY{y}" for y in years) + " |",
            "|---|" + "---:|" * len(years)]
    for m in LINE_ITEMS:
        cells = [fmt(fy.get((m, y)).value if fy.get((m, y)) else None, defs[m]["unit"]) for y in years]
        out.append(f"| {defs[m]['name']} | " + " | ".join(cells) + " |")
    out.append("")

    out += [f"## 2. 出处（FY{years[-1]}）", "", "| 科目 | 数值 | XBRL 标签 | 来源申报 | 备注 |", "|---|---:|---|---|---|"]
    for m in LINE_ITEMS:
        r = fy.get((m, years[-1]))
        if r is None or r.value is None:
            out.append(f"| {defs[m]['name']} | 暂无 | | | {r.unavailable_reason if r else ''} |")
            continue
        inp = r.inputs or {}
        tags = inp.get("tags") or sorted({t for v in inp.values() if isinstance(v, dict) for t in v.get("tags", [])})
        accs = inp.get("accessions") or sorted({a for v in inp.values() if isinstance(v, dict) for a in v.get("accessions", [])})
        note = []
        if inp.get("restated"):
            note.append("⚠ 重述，旧值 " + ", ".join(fmt(v, defs[m]["unit"]) for v in inp.get("prior_values", [])))
        if inp.get("derived"):
            note.append(inp["derived"])
        if inp.get("not_reported_treated_as_zero"):
            note.append("未披露按 0 计：" + ", ".join(inp["not_reported_treated_as_zero"]))
        out.append(f"| {defs[m]['name']} | {fmt(r.value, defs[m]['unit'])} | {'<br>'.join(t.split(':')[1] for t in tags)} "
                   f"| {'<br>'.join(link(a) for a in accs)} | {'；'.join(note)} |")
    out.append("")

    out += ["## 3. 关键比率（财年）", "", "| 指标 | 公式 | " + " | ".join(f"FY{y}" for y in years) + " |",
            "|---|---|" + "---:|" * len(years)]
    for m in RATIOS:
        cells = []
        for y in years:
            r = fy.get((m, y))
            cells.append(fmt(r.value, defs[m]["unit"]) if r and r.value is not None else "暂无")
        out.append(f"| {defs[m]['name']} | {defs[m]['formula']} | " + " | ".join(cells) + " |")
    out.append("")

    ttm = sorted((r for r in rows if r.period_type == "TTM" and r.metric_id == "revenue" and r.value is not None),
                 key=lambda r: r.period_end)[-1]
    out += ["## 4. 最新 TTM", "",
            f"截至 {ttm.period_end}（FY{ttm.fiscal_year} {ttm.fiscal_period}，日历 {ttm.calendar_period}）：",
            f"营收 {fmt(ttm.value, 'USD')}，推算方法 {ttm.inputs.get('method')}。", ""]

    unavailable = Counter(r.unavailable_reason for r in rows
                          if r.period_type == "FY" and r.fiscal_year in years and r.value is None)
    notes = sum(1 for r in rows if r.period_type == "Q" and (r.inputs or {}).get("note"))
    out += ["## 5. 数据质量", "",
            f"- 最近 {YEARS} 个财年里“暂无数据”的指标：{sum(unavailable.values())} 条"]
    out += [f"  - {reason}（{n} 条）" for reason, n in unavailable.most_common()]
    out += [f"- 季度合计与全年不一致（因重述）而被标注的单季数值：{notes} 条", ""]

    dest = REPO_ROOT / "docs" / "verification" / f"{c.ticker}_stage1.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(out), encoding="utf-8")
    return dest


if __name__ == "__main__":
    for t in sys.argv[1:]:
        print(main(t))
