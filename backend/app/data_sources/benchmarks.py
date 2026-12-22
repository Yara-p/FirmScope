"""行业基准文件解析：Damodaran（.xls / indname.xlsx）和 Census QFR（qfr_tabs_f.xlsx）。

只做确定性解析和换算（公式写进 label），不估算、不补缺；读不到的值为 None。
要导入哪些列 / 科目由 config/benchmarks.yaml 决定。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from app.config import load_yaml_config


@dataclass(frozen=True)
class StatRow:
    industry: str
    key: str
    period: str
    value: float | None
    unit: str
    label: str


@dataclass
class ParsedDataset:
    title: str
    published_on: date | None
    rows: list[StatRow] = field(default_factory=list)


@dataclass(frozen=True)
class MemberRow:
    company_name: str
    exchange_ticker: str
    ticker: str
    industry: str
    sector: str | None
    sic: str | None


_CFG_CACHE: dict[str, Any] = {}


def benchmarks_config() -> dict[str, Any]:
    """config/benchmarks.yaml，按文件修改时间缓存（行业页一次请求会读几十次）。调用方不要修改返回值。"""
    from app.config import get_settings

    mtime = (get_settings().config_dir / "benchmarks.yaml").stat().st_mtime
    if _CFG_CACHE.get("mtime") != mtime:
        _CFG_CACHE.update(mtime=mtime, data=load_yaml_config("benchmarks"))
    return _CFG_CACHE["data"]


def norm(s: Any) -> str:
    """表头 / 行名规范化：去掉填充符（QFR 的点线在 Excel 里是乱码字符）、合并空白、小写。"""
    text = str(s or "")
    text = re.sub(r"[^\w\s,'()$&/.:+-]", " ", text)
    text = re.sub(r"\.{2,}", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "")
    if not s or s.upper() in {"NA", "N/A", "#N/A", "(D)", "(S)", "(X)", "(NA)", "-"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


# ---------------------------------------------------------------- Damodaran


def parse_damodaran_xls(path: Path, spec: dict[str, Any], period: str) -> ParsedDataset:
    import xlrd

    book = xlrd.open_workbook(str(path))
    sheet = next(s for s in book.sheets() if norm(s.name) != norm("Variables & FAQ"))
    published: date | None = None
    header_idx: int | None = None
    for r in range(sheet.nrows):
        first = norm(sheet.cell_value(r, 0))
        if first.startswith("date updated") and published is None:
            v = sheet.cell_value(r, 1)
            if isinstance(v, float) and v > 0:
                published = xlrd.xldate_as_datetime(v, book.datemode).date()
        if first == "industry name":
            header_idx = r
            break
    if header_idx is None:
        raise ValueError(f"{path.name}：找不到 Industry Name 表头行")

    header = [norm(v) for v in sheet.row_values(header_idx)]
    # 同名列（如 vebitda.xls 的两组 EV/EBITDA）用 occurrence 指定第几次出现，默认第 1 次
    wanted = {(norm(name), int(c.get("occurrence", 1))): c for name, c in spec["columns"].items()}
    col_of: dict[str, tuple[int, str, dict[str, Any]]] = {}
    seen: dict[str, int] = {}
    for i, h in enumerate(header):
        seen[h] = seen.get(h, 0) + 1
        c = wanted.get((h, seen[h]))
        if c is not None and c["key"] not in col_of:
            col_of[c["key"]] = (i, str(sheet.cell_value(header_idx, i)).strip(), c)
    missing = [name for name, c in spec["columns"].items() if c["key"] not in col_of]
    if missing:
        raise ValueError(f"{path.name}：表头里找不到列 {missing}（Damodaran 可能改了列名，需更新 config/benchmarks.yaml）")

    out = ParsedDataset(title=spec["title"], published_on=published)
    for r in range(header_idx + 1, sheet.nrows):
        industry = str(sheet.cell_value(r, 0)).strip()
        if not industry:
            break
        values: dict[str, float | None] = {}
        for key, (i, label, c) in col_of.items():
            values[key] = _num(sheet.cell_value(r, i))
            out.rows.append(StatRow(industry, key, period, values[key], c["unit"], label))
        for key, d in (spec.get("derive") or {}).items():
            base = values.get(d["from"])
            out.rows.append(StatRow(industry, key, period, None if base is None else base * d["times"],
                                    d["unit"], d["label"]))
    return out


def damodaran_cross_derive(parsed: dict[str, ParsedDataset], rules: dict[str, dict[str, Any]],
                           period: str) -> dict[str, list[StatRow]]:
    """跨文件派生（config cross_derive）：按行业取 num、den 两个 stat，结果放进 into 指定的文件。"""
    values: dict[tuple[str, str], float | None] = {}
    for ds in parsed.values():
        for r in ds.rows:
            values.setdefault((r.industry, r.key), r.value)
    industries = sorted({ind for ind, _ in values})
    out: dict[str, list[StatRow]] = {}
    for key, rule in rules.items():
        if rule["into"] not in parsed:
            raise ValueError(f"cross_derive {key}：into={rule['into']} 不在 datasets 里")
        rows = out.setdefault(rule["into"], [])
        for ind in industries:
            num, den = values.get((ind, rule["num"])), values.get((ind, rule["den"]))
            if num is None and den is None:
                continue
            if den is not None and rule.get("den_one_minus"):
                den = 1 - den
            v = None if num is None or den is None or den == 0 else num / den * float(rule.get("times", 1))
            rows.append(StatRow(ind, key, period, v, rule["unit"], rule["label"]))
    return out


def parse_damodaran_members(path: Path) -> list[MemberRow]:
    """indname.xlsx 的 “By industry” 表，只保留 Country = United States。"""
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb["By industry"] if "By industry" in wb.sheetnames else wb.worksheets[0]
        rows = ws.iter_rows(values_only=True)
        header = [norm(v) for v in next(rows)]
        idx = {k: header.index(k) for k in ("company name", "exchange:ticker", "industry group", "primary sector",
                                             "sic code", "country")}
        out = []
        for row in rows:
            if not row or str(row[idx["country"]] or "").strip() != "United States":
                continue
            ex_ticker = str(row[idx["exchange:ticker"]] or "").strip()
            industry = str(row[idx["industry group"]] or "").strip()
            if not ex_ticker or not industry:
                continue
            sic = row[idx["sic code"]]
            out.append(MemberRow(
                company_name=str(row[idx["company name"]] or "").strip(),
                exchange_ticker=ex_ticker,
                ticker=ex_ticker.split(":", 1)[-1].strip().upper(),
                industry=industry,
                sector=(str(row[idx["primary sector"]]).strip() or None) if row[idx["primary sector"]] else None,
                sic=None if sic in (None, "") else str(sic).split(".")[0].strip(),
            ))
        return out
    finally:
        wb.close()


# ---------------------------------------------------------------- Census QFR

_QUARTER = re.compile(r"(\d)\s*Q\D*(\d{4})")


def _quarter(v: Any) -> str | None:
    m = _QUARTER.search(str(v or ""))
    return f"{m.group(2)}Q{m.group(1)}" if m else None


def _strip_footnote(s: str) -> str:
    return re.sub(r"\s+\d$", "", s.strip())


@dataclass
class QfrGroup:
    industry: str
    size_class: str
    quarters: list[str]
    items: dict[str, list[float | None]] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)


def _parse_qfr_sheet(rows: list[tuple[Any, ...]], items: dict[str, str], next_row_items: dict[str, str],
                     size_class: str) -> list[QfrGroup]:
    if len(rows) < 6:
        return []
    header, qrow = rows[3], rows[4]
    starts = [i for i, v in enumerate(header) if i > 0 and v]
    groups: list[tuple[QfrGroup, list[int]]] = []
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(qrow)
        parts = [p.strip() for p in str(header[start]).split("\n") if p.strip()]
        if len(parts) < 2:
            continue
        industry, size = _strip_footnote(parts[0]), _strip_footnote(parts[1])
        if norm(size) != norm(size_class):
            continue
        cols = [i for i in range(start, end) if _quarter(qrow[i])]
        groups.append((QfrGroup(industry, size, [_quarter(qrow[i]) for i in cols]), cols))  # type: ignore[misc]
    if not groups:
        return []
    want = {norm(k): v for k, v in items.items()}
    want_next = {norm(k): v for k, v in next_row_items.items()}
    for r in range(5, len(rows)):
        label = norm(rows[r][0])
        key, src = None, r
        if label in want:
            key = want[label]
        elif label in want_next and r + 1 < len(rows):
            key, src = want_next[label], r + 1
        if key is None:
            continue
        for g, cols in groups:
            if key in g.items:  # 只取第一次出现（百万美元部分；后面是百分比部分）
                continue
            vals = [_num(rows[src][i]) if i < len(rows[src]) else None for i in cols]
            if all(v is None for v in vals):
                continue
            g.items[key] = vals
            g.labels[key] = re.sub(r"\s+", " ", re.sub(r"[^\w\s,'()$&/.:+-]", " ", str(rows[r][0]))).strip()
    return [g for g, _ in groups]


def parse_qfr(path: Path, cfg: dict[str, Any]) -> tuple[str, list[QfrGroup]]:
    """返回（最新季度，各行业分组）。只读 cfg['size_class'] 那一组。"""
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    merged: dict[str, QfrGroup] = {}
    try:
        for name in wb.sheetnames:
            m = re.match(r"T\d+_([01])-", name)
            if not m:
                continue
            items = cfg["income_items"] if m.group(1) == "0" else cfg["balance_items"]
            next_items = {} if m.group(1) == "0" else (cfg.get("balance_items_next_row") or {})
            rows = list(wb[name].iter_rows(values_only=True))
            for g in _parse_qfr_sheet(rows, items, next_items, cfg["size_class"]):
                cur = merged.get(g.industry)
                if cur is None:
                    merged[g.industry] = g
                elif cur.quarters == g.quarters:
                    for k, v in g.items.items():
                        cur.items.setdefault(k, v)
                        cur.labels.setdefault(k, g.labels[k])
    finally:
        wb.close()
    if not merged:
        raise ValueError(f"{path.name}：没有找到“{cfg['size_class']}”分组，QFR 表格格式可能变了")
    latest = max(q for g in merged.values() for q in g.quarters)
    return latest, list(merged.values())


def _div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


def qfr_stat_rows(groups: list[QfrGroup]) -> list[StatRow]:
    """原始科目（每个季度一行）+ 最新季度的派生比率（公式写在 label 里）。"""
    out: list[StatRow] = []
    for g in groups:
        for key, vals in g.items.items():
            for q, v in zip(g.quarters, vals, strict=True):
                out.append(StatRow(g.industry, key, q, v, "USD_millions", g.labels[key]))
        if len(g.quarters) < 5:
            continue
        latest = g.quarters[-1]

        def col(key: str, i: int, g: QfrGroup = g) -> float | None:
            vals = g.items.get(key)
            return vals[i] if vals else None

        def ttm(key: str, g: QfrGroup = g) -> float | None:
            vals = g.items.get(key)
            if not vals or any(v is None for v in vals[-4:]):
                return None
            return sum(vals[-4:])  # type: ignore[arg-type]

        def avg(key: str) -> float | None:
            a, b = col(key, -1), col(key, 0)
            return None if a is None or b is None else (a + b) / 2

        sales = ttm("net_sales")
        derived = {
            "net_sales_ttm": (sales, "USD_millions", "近 4 季 Net sales 合计"),
            "revenue_yoy_q": (None if _div(col("net_sales", -1), col("net_sales", 0)) is None
                              else _div(col("net_sales", -1), col("net_sales", 0)) - 1,  # type: ignore[operator]
                              "ratio", f"Net sales {g.quarters[-1]} / {g.quarters[0]} − 1（单季同比）"),
            "operating_margin_ttm": (_div(ttm("income_from_operations"), sales), "ratio",
                                     "近 4 季 Income from operations / Net sales"),
            "net_margin_ttm": (_div(ttm("income_after_tax"), sales), "ratio",
                               "近 4 季 Income after income taxes / Net sales"),
            "roe_ttm": (_div(ttm("income_after_tax"), avg("stockholders_equity")), "ratio",
                        f"近 4 季税后利润 / Stockholders' equity（{g.quarters[0]} 与 {latest} 平均）"),
            "current_ratio": (_div(col("total_current_assets", -1), col("total_current_liabilities", -1)), "x",
                              f"{latest} Total current assets / Total current liabilities"),
            "debt_to_assets": (_div(col("total_liabilities", -1), col("total_assets", -1)), "ratio",
                               f"{latest} Total liabilities / Total Assets"),
            "interest_coverage_ttm": (_div(ttm("income_from_operations"), ttm("interest_expense")), "x",
                                      "近 4 季 Income from operations / Interest expense"),
            "asset_turnover_ttm": (_div(sales, avg("total_assets")), "x",
                                   f"近 4 季 Net sales / Total Assets（{g.quarters[0]} 与 {latest} 平均）"),
            "dso": (None if _div(avg("trade_receivables"), sales) is None
                    else _div(avg("trade_receivables"), sales) * 365, "days",  # type: ignore[operator]
                    f"Trade receivables（{g.quarters[0]} 与 {latest} 平均）/ 近 4 季 Net sales × 365"),
        }
        for key, (v, unit, label) in derived.items():
            out.append(StatRow(g.industry, key, latest, v, unit, label))
    return out


def qfr_industry_for_sic(sic: str | None) -> str | None:
    """SEC SIC → QFR 行业（config/benchmarks.yaml 的人工对照表）。"""
    if not sic or not str(sic).isdigit():
        return None
    code = int(sic)
    for entry in benchmarks_config()["qfr"]["sic_crosswalk"]:
        lo, hi = entry["sic"]
        if lo <= code <= hi:
            return entry["industry"]
    return None
