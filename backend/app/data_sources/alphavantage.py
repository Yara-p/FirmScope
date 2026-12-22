"""Alpha Vantage 股价和分析师一致预期（用户 2026-12-04 / 2026-12-15 选定；免费额度每天 25 次请求，两个接口共用）。

股价只用 TIME_SERIES_MONTHLY_ADJUSTED（免费）：
- 最新一条是当月截至最近交易日的数据，其 close 当作“最新收盘价”（算市值和估值倍数）；
- 已完结月份的 adjusted close 用来算 5 年波动率（与 Damodaran 同样用月度数据）。
每个 ticker 的原始响应缓存在 data/raw/alphavantage/，默认 12 小时内不重复请求，一天最多几次。
一致预期用 EARNINGS_ESTIMATES（免费）：财年 / 财季的 EPS、Revenue 估计均值、最高、最低、分析师人数；
每个 ticker 缓存 7 天（分析师预期变化慢，省额度）。
密钥只在 backend/.env（ALPHAVANTAGE_API_KEY），不写进缓存文件名、出处链接或错误信息。
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from app.config import get_settings
from app.data_sources.base import DataProvider, DataUnavailable, register_provider

BASE_URL = "https://www.alphavantage.co/query"
FUNCTION = "TIME_SERIES_MONTHLY_ADJUSTED"
SERIES_KEY = "Monthly Adjusted Time Series"
TTL_SECONDS = 12 * 3600
ESTIMATES_FUNCTION = "EARNINGS_ESTIMATES"
ESTIMATES_TTL_SECONDS = 7 * 24 * 3600
MIN_INTERVAL = 1.5          # 两次请求至少间隔（秒）；免费 key 不允许每秒超过 1 次
BURST_RETRY_SECONDS = 2.0
SOURCE_LABEL = "Alpha Vantage"


@dataclass(frozen=True)
class MonthlyBar:
    day: date               # 该月最后一个交易日（当月则为最近交易日）
    close: float            # 实际成交价
    adjusted_close: float   # 拆股、分红复权后
    high: float | None = None   # 当月最高 / 最低成交价（未复权）
    low: float | None = None


@dataclass(frozen=True)
class MonthlySeries:
    ticker: str
    bars: list[MonthlyBar]          # 按日期升序
    last_refreshed: date | None
    fetched_at: datetime            # 本地缓存写入时间
    url: str                        # 出处链接（不含密钥）
    stale: bool = False             # 刷新失败、用了过期缓存

    @property
    def latest(self) -> MonthlyBar:
        return self.bars[-1]


def public_url(ticker: str, function: str = FUNCTION) -> str:
    return f"{BASE_URL}?function={function}&symbol={ticker}"


@dataclass(frozen=True)
class AnnualEstimate:
    fiscal_year_end: date
    revenue_avg: float | None
    revenue_high: float | None
    revenue_low: float | None
    revenue_analysts: int | None
    eps_avg: float | None
    eps_analysts: int | None


@dataclass(frozen=True)
class Estimates:
    ticker: str
    annual: list[AnnualEstimate]    # 只含财年（horizon = fiscal year），按财年结束日升序
    fetched_at: datetime
    url: str
    stale: bool = False


def _num(v: Any) -> float | None:
    try:
        return float(v) if v not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def parse_estimates(data: dict[str, Any], ticker: str, fetched_at: datetime, *, stale: bool = False) -> Estimates:
    rows = data.get("estimates")
    if not isinstance(rows, list):
        raise DataUnavailable(f"Alpha Vantage 没有返回 {ticker} 的一致预期", provider="alphavantage")
    annual = []
    for r in rows:
        if r.get("horizon") != "fiscal year" or not r.get("date"):
            continue
        ra, ea = _num(r.get("revenue_estimate_analyst_count")), _num(r.get("eps_estimate_analyst_count"))
        annual.append(AnnualEstimate(date.fromisoformat(r["date"][:10]), _num(r.get("revenue_estimate_average")),
                                     _num(r.get("revenue_estimate_high")), _num(r.get("revenue_estimate_low")),
                                     int(ra) if ra is not None else None, _num(r.get("eps_estimate_average")),
                                     int(ea) if ea is not None else None))
    annual.sort(key=lambda a: a.fiscal_year_end)
    return Estimates(ticker, annual, fetched_at, public_url(ticker, ESTIMATES_FUNCTION), stale)


def parse_monthly(data: dict[str, Any], ticker: str, fetched_at: datetime, *, stale: bool = False) -> MonthlySeries:
    series = data.get(SERIES_KEY)
    if not isinstance(series, dict) or not series:
        raise DataUnavailable(f"Alpha Vantage 没有返回 {ticker} 的月度股价", provider="alphavantage")
    bars = sorted(
        (MonthlyBar(date.fromisoformat(d), float(v["4. close"]), float(v["5. adjusted close"]),
                    float(v["2. high"]) if v.get("2. high") else None, float(v["3. low"]) if v.get("3. low") else None)
         for d, v in series.items()),
        key=lambda b: b.day,
    )
    lr = (data.get("Meta Data") or {}).get("3. Last Refreshed")
    return MonthlySeries(ticker, bars, date.fromisoformat(lr[:10]) if lr else None, fetched_at, public_url(ticker), stale)


class AlphaVantageProvider(DataProvider):
    name = "alphavantage"

    def __init__(self, *, cache_dir: Path | None = None, api_key: str | None = None,
                 transport: httpx.BaseTransport | None = None, ttl_seconds: float | None = TTL_SECONDS,
                 offline: bool = False):
        self._cache_dir = cache_dir
        self._api_key = api_key
        self._transport = transport
        self._ttl = ttl_seconds
        self._offline = offline
        self._last_request = 0.0
        self._lock = threading.Lock()  # 同时打开几个页面时请求排队，避免触发每秒限流

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir or get_settings().data_dir / "raw" / "alphavantage"

    def _key(self) -> str | None:
        if self._api_key is not None:
            return self._api_key
        k = get_settings().alphavantage_api_key
        return k.get_secret_value().strip() if k else None

    def _cache_path(self, ticker: str, folder: str = "monthly_adjusted") -> Path:
        return self.cache_dir / folder / f"{ticker.upper()}.json"

    def monthly(self, ticker: str) -> MonthlySeries:
        return self._cached(ticker.upper(), FUNCTION, "monthly_adjusted", self._ttl, parse_monthly)

    def estimates(self, ticker: str) -> Estimates:
        """分析师一致预期（EARNINGS_ESTIMATES），缓存 7 天。"""
        ttl = None if self._ttl is None else ESTIMATES_TTL_SECONDS
        return self._cached(ticker.upper(), ESTIMATES_FUNCTION, "earnings_estimates", ttl, parse_estimates)

    def _cached(self, ticker: str, function: str, folder: str, ttl: float | None, parse: Any) -> Any:
        path = self._cache_path(ticker, folder)
        cached: tuple[dict[str, Any], datetime] | None = None
        if path.exists():
            mtime = path.stat().st_mtime
            cached = (json.loads(path.read_text(encoding="utf-8")), datetime.fromtimestamp(mtime, UTC))
            if self._offline or ttl is None or time.time() - mtime <= ttl:
                return parse(cached[0], ticker, cached[1])
        try:
            with self._lock:
                data = self._fetch(ticker, function)
        except DataUnavailable:
            if cached is not None:  # 刷新失败时用旧缓存，并标记过期
                return parse(cached[0], ticker, cached[1], stale=True)
            raise
        result = parse(data, ticker, datetime.now(UTC))   # 先解析，格式不对不写缓存
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)
        return result

    def _fetch(self, ticker: str, function: str = FUNCTION) -> dict[str, Any]:
        if self._offline:
            raise DataUnavailable(f"离线模式，没有 {ticker} 的 {function} 缓存", provider=self.name)
        key = self._key()
        if not key:
            raise DataUnavailable("backend/.env 未设置 ALPHAVANTAGE_API_KEY，无法获取股价", provider=self.name)
        for attempt in range(2):
            wait = MIN_INTERVAL - (time.time() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            try:
                with httpx.Client(timeout=30, transport=self._transport) as client:
                    r = client.get(BASE_URL, params={"function": function, "symbol": ticker, "apikey": key})
            except httpx.TransportError as e:
                raise DataUnavailable(f"连接 Alpha Vantage 失败：{type(e).__name__}", provider=self.name) from e
            finally:
                self._last_request = time.time()
            if r.status_code != 200:
                raise DataUnavailable(f"Alpha Vantage 返回 HTTP {r.status_code}", provider=self.name)
            data = r.json()
            # 错误 / 限流时返回 200 + 这几个字段之一，不能写进缓存
            msg = next((str(data[f]) for f in ("Error Message", "Note", "Information") if f in data), None)
            if msg is None:
                return data
            if attempt == 0 and "per second" in msg:   # 每秒限流：等一下再试一次
                time.sleep(BURST_RETRY_SECONDS)
                continue
            if "per day" in msg or "rate limit" in msg.lower():
                raise DataUnavailable("Alpha Vantage 今日免费额度（25 次）已用完，明天再试", provider=self.name)
            raise DataUnavailable(f"Alpha Vantage：{msg.replace(key, '***')[:160]}", provider=self.name)
        raise DataUnavailable("Alpha Vantage 限流，稍后再试", provider=self.name)


alphavantage = AlphaVantageProvider()
register_provider(alphavantage)
