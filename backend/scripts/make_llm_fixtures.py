r"""阶段 3 测试夹具：从本地缓存 / 数据库导出真实申报数据（不做任何修改，只做截取）。

用法（在 backend/ 下，先跑过 python -m app.pipeline.extract MSFT AAPL --dry-run 让原文切分入库）：
    .venv\Scripts\python scripts/make_llm_fixtures.py MSFT AAPL

输出到 tests/fixtures/stage3/：
- {ticker}_filings.json：最近 2 份 10-K（和之后的 10-Q）的元数据与所需 Item 的段落（原文切分结果）
- {ticker}_{accession}_instance.xml：XBRL 实例的截取（只保留 Revenue / Operating Income 事实、其上下文和 dei）
- {ticker}_{accession}_labels.json：维度成员的标签
- msft_1a_snippet.html：MSFT 10-K Item 1A 开头一段 HTML（测试粗体标题识别）
- llm_outputs/：已入库的真实 LLM 输出（llm_cache），用于回归测试（批量抽取跑过之后才有）
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lxml import etree  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import Company, CompanyProfile, Filing, FilingSection, LLMCache, MdnaItem, RiskItem  # noqa: E402
from app.pipeline import xbrl_segments as xs  # noqa: E402
from app.pipeline.filing_text import fetch_html  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "stage3"
ITEMS = {"1", "1A", "7", "8", "9"}


def filing_meta(f: Filing) -> dict:
    return {"accession_number": f.accession_number, "form": f.form, "filing_date": f.filing_date.isoformat(),
            "report_date": f.report_date.isoformat() if f.report_date else None, "fiscal_year": f.fiscal_year,
            "fiscal_period": f.fiscal_period, "url": f.url, "primary_document": f.primary_document}


def trim_instance(data: bytes) -> bytes:
    root = etree.fromstring(data)
    keep_concepts = set(xs.REVENUE_CONCEPTS) | set(xs.OPINC_CONCEPTS)
    used_ctx: set[str] = set()
    for el in list(root):
        if not isinstance(el.tag, str):
            root.remove(el)
            continue
        q = etree.QName(el)
        if q.localname in ("context", "unit"):
            continue
        if q.namespace and "dei" in q.namespace.lower():
            if q.localname.endswith("TextBlock"):
                root.remove(el)
            else:
                used_ctx.add(el.get("contextRef"))
            continue
        if q.localname in keep_concepts:
            used_ctx.add(el.get("contextRef"))
            continue
        root.remove(el)
    for el in list(root):
        if isinstance(el.tag, str) and etree.QName(el).localname == "context" and el.get("id") not in used_ctx:
            root.remove(el)
    return etree.tostring(root, xml_declaration=True, encoding="utf-8")


def main(tickers: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "llm_outputs").mkdir(exist_ok=True)
    with SessionLocal() as s:
        for t in tickers:
            c = s.execute(select(Company).where(Company.ticker == t.upper())).scalar_one()
            ks = s.execute(select(Filing).where(Filing.company_id == c.id, Filing.form == "10-K")
                           .order_by(Filing.filing_date.desc()).limit(2)).scalars().all()
            qs = s.execute(select(Filing).where(Filing.company_id == c.id, Filing.form == "10-Q",
                                                Filing.filing_date > ks[0].filing_date)).scalars().all()
            out = {"company": {"ticker": c.ticker, "cik": c.cik, "name": c.name}, "filings": []}
            for f in [*ks, *qs]:
                secs = s.execute(select(FilingSection).where(FilingSection.filing_id == f.id)).scalars().all()
                keep = [x for x in secs if (x.item in ITEMS if f.form == "10-K" else x.part == "II" and x.item == "1A")]
                if f is not ks[0]:
                    keep = [x for x in keep if x.item in ("1A", "7")]
                out["filings"].append({**filing_meta(f), "sections": [
                    {"item_key": x.item_key, "part": x.part, "item": x.item, "title": x.title,
                     "paragraphs": x.paragraphs} for x in keep]})
            (OUT / f"{t.lower()}_filings.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
            inst, labels = xs.fetch_xbrl_files(c.cik, ks[0].accession_number)
            (OUT / f"{t.lower()}_{ks[0].accession_number}_instance.xml").write_bytes(trim_instance(inst))
            lab: dict[str, str] = {}
            for b in labels:
                lab.update(xs.parse_labels(b))
            members = {f.member.replace(":", "_") for f in xs.parse_instance(inst).facts if f.member}
            (OUT / f"{t.lower()}_{ks[0].accession_number}_labels.json").write_text(
                json.dumps({k: v for k, v in lab.items() if k in members}, ensure_ascii=False, indent=1),
                encoding="utf-8")
            if t.upper() == "MSFT":
                html = fetch_html(ks[0])
                i = html.find("STRATEGIC AND COMPETITIVE RISKS")
                j = html.find("Our cloud and AI strategy requires", i)
                start = html.rfind("<p", 0, i)
                end = html.find("</p>", j) + 4
                (OUT / "msft_1a_snippet.html").write_text(f"<html><body>{html[start:end]}</body></html>",
                                                          encoding="utf-8")
        # 真实 LLM 输出（批量抽取跑过之后）
        rows = s.execute(select(LLMCache)).scalars().all()
        for r in rows:
            name = f"{r.task_type}_{r.input_hash[:12]}.json"
            (OUT / "llm_outputs" / name).write_text(json.dumps(
                {"task_type": r.task_type, "input_hash": r.input_hash, "model": r.model,
                 "prompt_version": r.prompt_version, "output": r.output, "usage": r.usage},
                ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已写入 {OUT}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:] or ["MSFT", "AAPL"])
