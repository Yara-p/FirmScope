r"""从本地缓存的 SEC companyfacts 中截取标准科目用到的标签，生成测试夹具（真实数据，不做任何修改）。

用法（在 backend/ 下，先跑过管道让缓存存在）：
    .venv\Scripts\python scripts/make_fixture.py MSFT AAPL
    .venv\Scripts\python scripts/make_fixture.py --merge MSFT AAPL   # 只补夹具里还没有的标签，已有标签原样保留
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.data_sources.sec import sec_edgar  # noqa: E402
from app.pipeline.standardize import load_concepts  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
# 标准科目以外还要用到的标签（估值：封面流通股数）
EXTRA_TAGS = {"dei:EntityCommonStockSharesOutstanding"}


def main(tickers: list[str], merge: bool = False) -> None:
    wanted: set[str] = set(EXTRA_TAGS)
    for c in load_concepts().values():
        for cand in c.candidates:
            wanted.update(cand)
    for t in tickers:
        cik = sec_edgar.resolve_cik(t)
        src = get_settings().data_dir / "raw" / "sec" / "companyfacts" / f"CIK{cik}.json"
        data = json.loads(src.read_text(encoding="utf-8"))
        subset = {"cik": data["cik"], "entityName": data["entityName"],
                  "source": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", "facts": {}}
        dest = OUT / f"{t.lower()}_companyfacts_subset.json"
        if merge and dest.exists():
            subset = json.loads(dest.read_text(encoding="utf-8"))
        for tax, tags in data["facts"].items():
            for tag, body in tags.items():
                if f"{tax}:{tag}" in wanted and tag not in subset["facts"].get(tax, {}):
                    subset["facts"].setdefault(tax, {})[tag] = {"units": body["units"]}
        dest.write_text(json.dumps(subset, separators=(",", ":")), encoding="utf-8")
        print(dest, dest.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    args = sys.argv[1:]
    main([a for a in args if a != "--merge"], merge="--merge" in args)
