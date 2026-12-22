r"""从已下载的行业基准文件生成测试夹具（真实数据的子集，不修改任何数值）。

- Damodaran 各 .xls 很小，原样复制；indname.xlsx（约 8MB）只保留测试用到的几个行业的行 + 少量非美国行（测试国家过滤）。
- QFR 只保留测试用到的几张表（原样复制单元格值）。

用法（在 backend/ 下，先下载过数据）：
    .venv\Scripts\python scripts/make_benchmark_fixtures.py 2026 2026Q2
"""

import shutil
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.data_sources.benchmarks import benchmarks_config  # noqa: E402
from app.pipeline.benchmarks import raw_dir  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "benchmarks"
INDUSTRIES = {"Software (System & Application)", "Computers/Peripherals", "Semiconductor", "Bank (Money Center)"}
QFR_SHEETS = ("T61_", "T63_", "T87_", "T40_", "T82_")  # 计算机外设、其他电子、出版、食品（单组）、采矿 / 批发（两组）


def main(d_period: str, q_period: str) -> None:
    d_out, q_out = OUT / "damodaran" / d_period, OUT / "qfr" / q_period
    d_out.mkdir(parents=True, exist_ok=True)
    q_out.mkdir(parents=True, exist_ok=True)
    cfg = benchmarks_config()
    src = raw_dir("damodaran", d_period)
    for name in cfg["damodaran"]["datasets"]:
        shutil.copyfile(src / name, d_out / name)
    if (src / "_meta.json").exists():
        shutil.copyfile(src / "_meta.json", d_out / "_meta.json")

    wb = openpyxl.load_workbook(src / cfg["damodaran"]["members_file"], read_only=True, data_only=True)
    out = openpyxl.Workbook()
    ws_out = out.active
    ws_out.title = "By industry"
    rows = wb["By industry"].iter_rows(values_only=True)
    ws_out.append(list(next(rows)))
    non_us = 0
    for row in rows:
        if row[2] in INDUSTRIES:
            if row[5] == "United States":
                ws_out.append(list(row))
            elif non_us < 5:
                ws_out.append(list(row))
                non_us += 1
    out.save(d_out / cfg["damodaran"]["members_file"])
    wb.close()

    qsrc = raw_dir("qfr", q_period)
    wb = openpyxl.load_workbook(qsrc / cfg["qfr"]["file_name"], read_only=True, data_only=True)
    out = openpyxl.Workbook()
    out.remove(out.active)
    for name in wb.sheetnames:
        if name.startswith(QFR_SHEETS):
            ws = out.create_sheet(name)
            for row in wb[name].iter_rows(values_only=True):
                ws.append(list(row))
    out.save(q_out / cfg["qfr"]["file_name"])
    wb.close()
    if (qsrc / "_meta.json").exists():
        shutil.copyfile(qsrc / "_meta.json", q_out / "_meta.json")
    # 阶段 6：无风险利率 / ERP 缓存（财政部 CSV、Damodaran ERPbymonth.xlsx），原样复制
    rates_src = Path(__file__).resolve().parent.parent / "data" / "raw" / "rates"
    rates_out = OUT.parent / "rates"
    rates_out.mkdir(parents=True, exist_ok=True)
    for f in rates_src.glob("*"):
        if f.suffix in (".csv", ".xlsx"):
            shutil.copyfile(f, rates_out / f.name)
    print(f"写入 {OUT}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
