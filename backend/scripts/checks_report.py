r"""生成数据复核报告（阶段 8）：XBRL vs FMP、股价、内部勾稽、新鲜度。全部来自 source_checks 表（规则判断）。

用法（在 backend/ 下，先跑过管道或打开过页面）：
    .venv\Scripts\python scripts/checks_report.py MSFT [AAPL ...]
    .venv\Scripts\python scripts/checks_report.py --rerun MSFT    # 先重跑复核（重新请求 FMP，约 7 次调用）
输出：docs/verification/<TICKER>_checks.md
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select  # noqa: E402

from app.analysis.source_checks import build_checks_page, ensure_checks, fmt_amount, run_source_checks  # noqa: E402
from app.config import REPO_ROOT  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Company  # noqa: E402

ICON = {"ok": "✓", "basis": "✓ 口径不同", "mismatch": "⚠ 需要核对", "not_covered": "— 不覆盖", "unavailable": "— 暂无"}


def _diff(r: dict) -> str:
    if r["diff"] is None:
        return ""
    if r["diff_kind"] == "abs":
        return f"{r['diff']:+.2f}"
    return f"{r['diff'] * 100:+.2f}%"


def _table(rows: list[dict], with_sources: bool = True) -> list[str]:
    out = ["| 项目 | 期间 | " + ("主来源 | 比较来源 | " if with_sources else "数值 | 对照 | ") + "差异 | 结果 | 说明 |",
           "|---|---|---:|---:|---:|---|---|"]
    for r in rows:
        out.append(f"| {r['name']} | {r['period_label'] or ''} | {fmt_amount(r['primary_value'], r['unit'])} | "
                   f"{fmt_amount(r['compare_value'], r['unit'])} | {_diff(r)} | {ICON.get(r['status'], r['status'])} | "
                   f"{(r['reason'] or '').replace('|', '/')} |")
    return out


def render(page: dict, company: Company) -> str:
    c = page["counts"]
    out = [f"# {company.name}（{company.ticker}）数据复核报告", "",
           f"复核时间 {page['checked_at'] or '—'}"
           + (f" · 基于 [{page['run_filing']['form']} {page['run_filing']['filing_date']}]({page['run_filing']['url']})"
              if page["run_filing"] else ""), "",
           f"一致 {c.get('ok', 0)} · 口径不同 {c.get('basis', 0)} · 需要核对 {c.get('mismatch', 0)} · "
           f"暂无 {c.get('unavailable', 0)} · 过期数据源 {page['stale_count']}", "",
           f"规则：与 FMP 相对差 ≤ {page['rules']['tolerance'] * 100:.0f}% 算一致，EPS 用绝对差 ≤ "
           f"${page['rules']['eps_abs_tolerance']}；超出时先换口径重算，能对上算“口径不同”。内部勾稽容差 "
           f"{page['rules']['internal_tolerance'] * 100:.1f}%。全部为规则判断，未使用 LLM。", ""]
    mism = [r for k in ("cross_source", "price", "internal") for r in page[k] if r["status"] == "mismatch"]
    out += ["## 需要核对", ""]
    out += _table(mism) if mism else ["无。"]
    out += ["", "## 1. XBRL vs FMP", ""]
    if page["coverage"]:
        out += [page["coverage"], ""]
    xs = [r for r in page["cross_source"] if r["check_id"] != "_coverage"]
    out += _table(xs) if xs else ["暂无。"]
    out += ["", "## 2. 股价（Alpha Vantage vs FMP，实际收盘价）", ""]
    out += _table(page["price"]) if page["price"] else ["暂无。"]
    out += ["", "## 3. 内部勾稽（SEC XBRL）", ""]
    out += _table(page["internal"], with_sources=False) if page["internal"] else ["暂无。"]
    out += ["", "## 4. 数据新鲜度", "", "| 数据 | 数据日期 | 状态 | 规则 |", "|---|---|---|---|"]
    for f in page["freshness"]:
        out.append(f"| {f['label']} | {f['as_of'] or '—'} | {f['status_label']}{'（' + f['reason'] + '）' if f['reason'] else ''} | {f['rule']} |")
    return "\n".join(out) + "\n"


def main(tickers: list[str], rerun: bool = False) -> None:
    for t in tickers:
        with SessionLocal() as s:
            c = s.scalars(select(Company).where(func.upper(Company.ticker) == t.upper())).first()
            if c is None:
                print(f"{t.upper()} 尚未入库")
                continue
            if rerun:
                run_source_checks(s, c, force_fetch=True)
            else:
                ensure_checks(s, c)
            dest = REPO_ROOT / "docs" / "verification" / f"{c.ticker}_checks.md"
            dest.write_text(render(build_checks_page(s, c), c), encoding="utf-8")
            print(dest)


if __name__ == "__main__":
    args = sys.argv[1:]
    main([a for a in args if a != "--rerun"], rerun="--rerun" in args)
