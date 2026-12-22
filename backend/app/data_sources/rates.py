"""折现率输入：无风险利率（美国财政部每日国债收益率）和股权风险溢价（Damodaran 每月隐含 ERP）。

- 财政部 CSV 不需要 key；按年份取当年全部交易日，取最新一行的 10 Yr。缓存 12 小时。
- Damodaran ERPbymonth.xlsx 每月初更新；取最新月份那一行。缓存 7 天。
- 另外读取已下载的 Damodaran wacc.xls 表头里的 “Long Term Treasury bond rate =”，用于把行业 Cost of Debt
  换算成信用利差（Cost of Debt − 当时国债利率）。
都是外部原始数据，原样返回并带出处；刷新失败时用旧缓存并标记 stale，没有缓存则抛 DataUnavailable。
"""

from __future__ import annotations

import csv
import io
import threading
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from app.config import get_settings, load_yaml_config
from app.data_sources.base import DataUnavailable

USER_AGENT = "FirmScope personal research tool"


@dataclass(frozen=True)
class Rate:
    value: float              # 小数（0.0508 = 5.08%）
    as_of: date
    label: str                # 来源名
    detail: str               # 列名等口径说明
    url: str                  # 出处页面
    fetched_at: datetime
    stale: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {"value": self.value, "as_of": self.as_of.isoformat(), "label": self.label, "detail": self.detail,
                "url": self.url, "fetched_at": self.fetched_at.isoformat(timespec="seconds"), "stale": self.stale}


def _cfg() -> dict[str, Any]:
    return load_yaml_config("valuation")


class _Cached:
    """简单文件缓存：TTL 内直接读；过期则下载，失败回退旧缓存（stale）。"""

    def __init__(self, name: str, *, transport: httpx.BaseTransport | None = None, cache_dir: Path | None = None,
                 offline: bool = False, user_agent: str = USER_AGENT):
        self.name = name
        self._user_agent = user_agent
        self._transport = transport
        self._cache_dir = cache_dir
        self._offline = offline
        self._lock = threading.Lock()

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir or get_settings().data_dir / "raw" / "rates"

    def _get(self, file_name: str, url: str, ttl: float) -> tuple[bytes, datetime, bool]:
        path = self.cache_dir / file_name
        cached = None
        if path.exists():
            mtime = path.stat().st_mtime
            cached = (path.read_bytes(), datetime.fromtimestamp(mtime, UTC))
            if self._offline or time.time() - mtime <= ttl:
                return cached[0], cached[1], False
        if self._offline:
            raise DataUnavailable(f"离线模式，没有 {self.name} 缓存", provider=self.name)
        try:
            with self._lock, httpx.Client(timeout=60, transport=self._transport, follow_redirects=True,
                                          headers={"User-Agent": self._user_agent}) as client:
                r = client.get(url)
            if r.status_code != 200:
                raise DataUnavailable(f"{self.name} 返回 HTTP {r.status_code}", provider=self.name)
        except (httpx.TransportError, DataUnavailable) as e:
            if cached is not None:
                return cached[0], cached[1], True
            if isinstance(e, DataUnavailable):
                raise
            raise DataUnavailable(f"连接 {self.name} 失败：{type(e).__name__}", provider=self.name) from e
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(r.content)
        tmp.replace(path)
        return r.content, datetime.now(UTC), False


# ---------------------------------------------------------------- 财政部国债收益率


def parse_treasury_csv(text: str, column: str) -> tuple[date, float]:
    """返回最新交易日和该列收益率（CSV 里是百分数，转成小数）。"""
    rows = list(csv.DictReader(io.StringIO(text)))
    best: tuple[date, float] | None = None
    for row in rows:
        raw = (row.get(column) or "").strip()
        d = (row.get("Date") or "").strip()
        if not raw or not d:
            continue
        day = datetime.strptime(d, "%m/%d/%Y").date()
        if best is None or day > best[0]:
            best = (day, float(raw) / 100)
    if best is None:
        raise DataUnavailable(f"财政部 CSV 里没有 {column} 列的数据", provider="treasury")
    return best


class TreasuryProvider(_Cached):
    def __init__(self, **kw: Any):
        super().__init__("treasury", **kw)

    def ten_year(self, today: date | None = None) -> Rate:
        cfg = _cfg()["risk_free"]
        year = (today or date.today()).year
        content, fetched, stale = self._get(f"treasury_{year}.csv", cfg["url"].format(year=year),
                                            float(cfg["ttl_hours"]) * 3600)
        try:
            day, value = parse_treasury_csv(content.decode("utf-8-sig"), cfg["column"])
        except DataUnavailable:
            if (today or date.today()).month == 1:   # 新年头几天当年文件可能还没有数据，退回上一年
                return self.ten_year(date(year - 1, 12, 31))
            raise
        return Rate(value, day, cfg["label"], f"Daily Treasury Par Yield Curve · {cfg['column']}", cfg["page"],
                    fetched, stale)


# ---------------------------------------------------------------- Damodaran 隐含 ERP


def parse_erp_xlsx(content: bytes, sheet: str, column: str) -> tuple[date, float]:
    import openpyxl
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return _parse_erp(openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True), sheet, column)


def _parse_erp(wb: Any, sheet: str, column: str) -> tuple[date, float]:
    if sheet not in wb.sheetnames:
        raise DataUnavailable(f"ERPbymonth.xlsx 没有工作表 {sheet}", provider="damodaran_erp")
    rows = wb[sheet].iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(rows)]
    if column not in header:
        raise DataUnavailable(f"ERPbymonth.xlsx 找不到列 {column}（Damodaran 可能改了列名）", provider="damodaran_erp")
    ci = header.index(column)
    best: tuple[date, float] | None = None
    for r in rows:
        d, v = r[0], r[ci] if ci < len(r) else None
        if isinstance(d, datetime) and isinstance(v, (int, float)):
            if best is None or d.date() > best[0]:
                best = (d.date(), float(v))
    if best is None:
        raise DataUnavailable("ERPbymonth.xlsx 没有可用的 ERP 数据", provider="damodaran_erp")
    return best


class DamodaranERPProvider(_Cached):
    def __init__(self, **kw: Any):
        super().__init__("damodaran_erp", **kw)

    def latest(self) -> Rate:
        cfg = _cfg()["erp"]
        content, fetched, stale = self._get("ERPbymonth.xlsx", cfg["url"], float(cfg["ttl_days"]) * 86400)
        day, value = parse_erp_xlsx(content, cfg["sheet"], cfg["column"])
        return Rate(value, day, cfg["label"], cfg["column"], cfg["page"], fetched, stale)


# ---------------------------------------------------------------- wacc.xls 表头参数


def damodaran_wacc_riskfree(path: Path) -> float | None:
    """wacc.xls 表头 “Long Term Treasury bond rate =” 右边的数（Damodaran 计算行业 Cost of Debt 时的国债利率）。"""
    import xlrd

    if not path.exists():
        return None
    book = xlrd.open_workbook(str(path))
    for sh in book.sheets():
        for r in range(min(sh.nrows, 30)):
            row = sh.row_values(r)
            for i, cell in enumerate(row):
                if str(cell).strip().lower().startswith("long term treasury bond rate"):
                    nums = [v for v in row[i + 1:] if isinstance(v, float)]
                    return nums[0] if nums else None
    return None


treasury = TreasuryProvider()
damodaran_erp = DamodaranERPProvider()
