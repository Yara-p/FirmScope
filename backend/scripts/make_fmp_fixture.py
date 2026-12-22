r"""把本地缓存的 FMP 原始响应复制成测试夹具（真实数据，不做修改；缓存里本来就不含密钥）。

用法（在 backend/ 下，先在页面或管道里跑过复核让缓存存在）：
    .venv\Scripts\python scripts/make_fmp_fixture.py MSFT AAPL NVDA CHTR
"""

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.data_sources.fmp import STATEMENTS  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "fmp"


def main(tickers: list[str]) -> None:
    src = get_settings().data_dir / "raw" / "fmp"
    for t in (x.upper() for x in tickers):
        files = [Path(ep) / f"{t}_{p}.json" for ep in STATEMENTS for p in ("annual", "quarter")]
        files.append(Path("historical-price-eod") / f"{t}.json")
        for rel in files:
            if (src / rel).exists():
                (OUT / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src / rel, OUT / rel)
                print(OUT / rel)
            else:
                print("缺少缓存：", src / rel)


if __name__ == "__main__":
    main(sys.argv[1:])
