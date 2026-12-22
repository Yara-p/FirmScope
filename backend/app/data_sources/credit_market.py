"""信用相关的外部数据（阶段 7）：FRED 上的 ICE BofA OAS 按评级利差、Damodaran 合成评级表、财政部各期限国债收益率。

都是外部原始数据，原样返回并带出处；刷新失败时用旧缓存并标 stale，没有缓存则抛 DataUnavailable。
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.config import load_yaml_config
from app.data_sources.base import DataUnavailable
from app.data_sources.rates import TreasuryProvider, _Cached, _cfg as _valuation_cfg


def credit_config() -> dict[str, Any]:
    return load_yaml_config("credit")


# ---------------------------------------------------------------- FRED OAS


@dataclass(frozen=True)
class SpreadSeries:
    series: str
    rating: str
    points: list[tuple[date, float]]      # 小数（0.0139 = 139bp）
    url: str
    fetched_at: datetime
    stale: bool

    @property
    def latest(self) -> tuple[date, float] | None:
        return self.points[-1] if self.points else None

    def at_or_before(self, d: date) -> float | None:
        best = None
        for day, v in self.points:
            if day <= d:
                best = v
            else:
                break
        return best

    def monthly(self) -> list[tuple[date, float]]:
        """每月最后一个观测值（图表用）。"""
        out: dict[tuple[int, int], tuple[date, float]] = {}
        for day, v in self.points:
            out[(day.year, day.month)] = (day, v)
        return [out[k] for k in sorted(out)]


def parse_fred_csv(text: str) -> list[tuple[date, float]]:
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or len(rows[0]) < 2:
        raise DataUnavailable("FRED CSV 格式不对", provider="fred")
    out = []
    for r in rows[1:]:
        if len(r) < 2 or not r[1].strip() or r[1].strip() == ".":
            continue
        try:
            out.append((date.fromisoformat(r[0].strip()), float(r[1]) / 100))
        except ValueError:
            continue
    out.sort()
    return out


class FredSpreadProvider(_Cached):
    def __init__(self, **kw: Any):
        cfg = credit_config()["fred"]
        kw.setdefault("user_agent", cfg["user_agent"])
        super().__init__("fred", **kw)

    @property
    def cache_dir(self):  # type: ignore[override]
        from app.config import get_settings

        return self._cache_dir or get_settings().data_dir / "raw" / "credit"

    def series(self, rating: str) -> SpreadSeries:
        cfg = credit_config()
        sid = cfg["oas_series"].get(rating)
        if sid is None:
            raise DataUnavailable(f"没有 {rating} 档的利差序列", provider="fred")
        content, fetched, stale = self._get(f"fred_{sid}.csv", cfg["fred"]["csv_url"].format(series=sid),
                                            float(cfg["fred"]["ttl_hours"]) * 3600)
        pts = parse_fred_csv(content.decode("utf-8-sig"))
        if not pts:
            raise DataUnavailable(f"FRED {sid} 没有数据", provider="fred")
        return SpreadSeries(sid, rating, pts, cfg["fred"]["page_url"].format(series=sid), fetched, stale)


# ---------------------------------------------------------------- Damodaran 合成评级表


@dataclass(frozen=True)
class RatingRow:
    low: float           # 覆盖倍数 > low
    high: float          # ≤ high
    rating: str          # 如 "Baa2/BBB"
    spread: float        # 违约利差（小数）

    @property
    def sp(self) -> str:
        return self.rating.split("/")[-1].strip()


@dataclass(frozen=True)
class RatingTable:
    large: list[RatingRow]
    small: list[RatingRow]
    url: str
    page: str
    fetched_at: datetime
    stale: bool

    def lookup(self, coverage: float, small: bool) -> RatingRow | None:
        for r in (self.small if small else self.large):
            if r.low <= coverage <= r.high or (r.low < coverage < r.high + 1e-5):
                return r
        return None


def _table_after(sheet: Any, title_pat: str, col0: int) -> list[RatingRow]:
    """从标题行（如 “For large non-financial…”）往下找表头 “Rating is”，再读到空行为止。"""
    start = None
    for r in range(sheet.nrows):
        v = str(sheet.cell_value(r, col0)).strip().lower()
        if v.startswith(title_pat):
            start = r
            break
    if start is None:
        return []
    hdr = None
    for r in range(start, min(start + 6, sheet.nrows)):
        if "rating is" in str(sheet.cell_value(r, col0 + 2)).lower():
            hdr = r
            break
    if hdr is None:
        return []
    out = []
    for r in range(hdr + 1, sheet.nrows):
        try:
            lo, hi = float(sheet.cell_value(r, col0)), float(sheet.cell_value(r, col0 + 1))
            rating, spread = str(sheet.cell_value(r, col0 + 2)).strip(), float(sheet.cell_value(r, col0 + 3))
        except (ValueError, TypeError):
            break
        if not rating:
            break
        out.append(RatingRow(lo, hi, rating, spread))
    return out


def parse_ratings_xls(content: bytes) -> tuple[list[RatingRow], list[RatingRow]]:
    import xlrd

    book = xlrd.open_workbook(file_contents=content)
    sheet = book.sheet_by_index(0)
    large = _table_after(sheet, "for large non-financial", 0)
    small = _table_after(sheet, "for smaller and riskier", 0)
    if not large or not small:
        raise DataUnavailable("ratings.xls 里找不到大公司 / 小公司评级表（Damodaran 可能改了版式）",
                              provider="damodaran_ratings")
    return large, small


class DamodaranRatingsProvider(_Cached):
    def __init__(self, **kw: Any):
        super().__init__("damodaran_ratings", **kw)

    @property
    def cache_dir(self):  # type: ignore[override]
        from app.config import get_settings

        return self._cache_dir or get_settings().data_dir / "raw" / "credit"

    def table(self) -> RatingTable:
        cfg = credit_config()["damodaran_ratings"]
        content, fetched, stale = self._get("ratings.xls", cfg["url"], float(cfg["ttl_days"]) * 86400)
        large, small = parse_ratings_xls(content)
        return RatingTable(large, small, cfg["url"], cfg["page"], fetched, stale)


# ---------------------------------------------------------------- 国债各期限


def treasury_yield(tenor_years: float, provider: TreasuryProvider | None = None,
                   today: date | None = None) -> dict[str, Any]:
    """按期限取最近的财政部国债收益率列（已缓存的同一个 CSV）。"""
    from app.data_sources.rates import parse_treasury_csv

    tenors = credit_config()["treasury_tenors"]
    col = min(tenors, key=lambda c: abs(tenors[c] - tenor_years))
    prov = provider or TreasuryProvider()
    cfg = _valuation_cfg()["risk_free"]
    year = (today or date.today()).year
    content, fetched, stale = prov._get(f"treasury_{year}.csv", cfg["url"].format(year=year),
                                        float(cfg["ttl_hours"]) * 3600)
    day, value = parse_treasury_csv(content.decode("utf-8-sig"), col)
    return {"value": value, "as_of": day.isoformat(), "column": col, "label": cfg["label"], "url": cfg["page"],
            "stale": stale}
