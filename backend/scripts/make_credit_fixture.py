r"""阶段 7 测试夹具：从本地缓存截取真实数据（不做任何修改），写到 tests/fixtures/credit/。

- CHTR 10-K 债务附注表格（HTML 里含 “notes due” 的表格，原样保留）
- MSFT 10-K XBRL instance 中 DebtInstrumentAxis 相关事实（只删掉无关事实，保留引用到的 context）+ 成员标签
- FRED ICE BofA OAS CSV（AAA / BBB / CCC）和 Damodaran ratings.xls 原文件

用法（在 backend/ 下，先跑过管道和信用页让缓存存在）：
    .venv\Scripts\python scripts/make_credit_fixture.py
"""

import json
import shutil
import sys
from pathlib import Path

from lxml import etree, html

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.pipeline.debt import _cells, _is_candidate, _FACE, _MAT_DATE, _MAT_YEARS, _RATE, DEBT_AXIS  # noqa: E402
from app.data_sources.sec import sec_edgar  # noqa: E402
from app.pipeline.xbrl_segments import NS, fetch_xbrl_files, parse_labels  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "credit"
RAW = get_settings().data_dir / "raw"

CHTR_10K = "0001091667-26-000017"
MSFT_10K = ("0001193125-26-323660", "msft-20260630")


def chtr_tables() -> None:
    doc = html.fromstring((RAW / "sec" / "filings" / f"{CHTR_10K}.htm").read_bytes())
    # 只保留解析器认作逐只债券表的表格（同一判定函数），其余原文不放进夹具
    # 相邻关系决定跨页表格是否合并，所以保留第一张到最后一张之间的全部表格（原样）
    tables = list(doc.iter("table"))
    idx = [i for i, t in enumerate(tables) if _is_candidate([_cells(tr) for tr in t.iter("tr")])]
    keep = tables[min(idx): max(idx) + 1]
    body = "\n".join(etree.tostring(t, encoding="unicode") for t in keep)
    src = f"<!-- https://www.sec.gov/Archives/edgar/data/1091667/{CHTR_10K.replace('-', '')}/chtr-20251231.htm（债务附注表格原文） -->"
    (OUT / "chtr_10k_debt_tables.html").write_text(f"{src}\n<html><head><meta charset='utf-8'></head><body>\n{body}\n</body></html>\n", encoding="utf-8")


def msft_instance() -> None:
    acc, _ = MSFT_10K
    inst, label_sources = fetch_xbrl_files(sec_edgar.resolve_cik("MSFT"), acc)
    root = etree.fromstring(inst)
    ctx = {c.get("id"): c for c in root.findall("x:context", NS)}
    debt_ctx = {i for i, c in ctx.items() if any(m.get("dimension") == DEBT_AXIS for m in c.iterfind(".//xbrldi:explicitMember", NS))}
    wanted = set(_FACE) | set(_MAT_YEARS) | {_RATE, _MAT_DATE, "DebtInstrumentCreditRating"}
    used: set[str] = set()
    for el in list(root):
        if not isinstance(el.tag, str):
            root.remove(el)
            continue
        q = etree.QName(el)
        if q.localname in ("context", "unit"):
            continue
        ref = el.get("contextRef")
        if q.localname in wanted and (ref in debt_ctx or q.localname == "DebtInstrumentCreditRating"):
            used.add(ref)
        else:
            root.remove(el)
    for i, c in ctx.items():
        if i not in used:
            root.remove(c)
    (OUT / f"msft_{acc}_debt_instance.xml").write_bytes(etree.tostring(root, xml_declaration=True, encoding="utf-8"))
    labels: dict[str, str] = {}
    for src in label_sources:
        labels.update(parse_labels(src))
    members = {m.text.strip().replace(":", "_") for c in root.findall("x:context", NS) for m in c.iterfind(".//xbrldi:explicitMember", NS)}
    sub = {k: v for k, v in labels.items() if k in members}
    (OUT / f"msft_{acc}_debt_labels.json").write_text(json.dumps(sub, ensure_ascii=False, indent=0), encoding="utf-8")


def market_files() -> None:
    for name in ("fred_BAMLC0A1CAAA.csv", "fred_BAMLC0A4CBBB.csv", "fred_BAMLH0A3HYC.csv", "ratings.xls"):
        shutil.copyfile(RAW / "credit" / name, OUT / name)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    chtr_tables()
    msft_instance()
    market_files()
    for p in sorted(OUT.iterdir()):
        print(p.name, p.stat().st_size // 1024, "KB")
