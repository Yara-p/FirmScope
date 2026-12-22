"""新安装后的公开数据准备（分发给朋友，用户 2026-12-15）：下载并导入行业基准，省去手动命令。

    python -m app.pipeline.setup_data

- Damodaran：官网“当前”数据集（每年 1 月更新）；期间标签 = 当年（1 月按上一年，官网可能还没更新）。
- QFR：下载当前文件，按文件里的最新季度命名目录再导入（import_qfr 要求两者一致）。
每一步失败只打印原因，不影响其他步骤和 App 使用（行业页会显示“未导入”）。
"""

from __future__ import annotations

import shutil
import sys
from datetime import date

from app.data_sources.benchmarks import benchmarks_config, parse_qfr
from app.pipeline.benchmarks import download, import_damodaran, import_qfr, raw_dir


def damodaran_period(today: date | None = None) -> str:
    d = today or date.today()
    return str(d.year if d.month >= 2 else d.year - 1)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from app.db import SessionLocal

    ok = True
    period = damodaran_period()
    try:
        download("damodaran", period)
        with SessionLocal() as session:
            n = import_damodaran(session, period)
        print(f"Damodaran {period}：已导入 {len(n)} 个文件")
    except Exception as e:  # noqa: BLE001 — 网络等原因，打印后继续
        ok = False
        print(f"Damodaran 未导入：{type(e).__name__}: {str(e)[:200]}")

    try:
        tmp = "_latest"
        download("qfr", tmp)
        cfg = benchmarks_config()["qfr"]
        latest, _ = parse_qfr(raw_dir("qfr", tmp) / cfg["file_name"], cfg)
        dest = raw_dir("qfr", latest)
        if dest.exists():
            shutil.rmtree(dest)
        raw_dir("qfr", tmp).rename(dest)
        with SessionLocal() as session:
            import_qfr(session, latest)
        print(f"QFR {latest}：已导入")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"QFR 未导入：{type(e).__name__}: {str(e)[:200]}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
