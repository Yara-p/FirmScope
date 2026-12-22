"""Financial Modeling Prep（FMP）：只用于复核（config/sources.yaml 的 verify_with），不作为最终值。

免费档（2026-12-08 官网 pricing-plans + 实测 stable API）：
- 每天 250 次调用；历史 5 年；30 天带宽 500MB。
- `limit` 最大 5（超过返回 402 “must be between 0 and 5”）→ 最多最近 5 个财年、5 个季度。
- 部分代码不在免费覆盖范围（如 CHTR：402 “symbol is not available under your current subscription”）。

每个请求的原始响应缓存在 data/raw/fmp/，“不覆盖”也缓存，避免反复浪费额度。
密钥只在 backend/.env（FMP_API_KEY），不写进缓存文件名、出处链接或错误信息。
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

BASE_URL = "https://financialmodelingprep.com/stable/"
STATEMENTS = ("income-statement", "balance-sheet-statement", "cash-flow-statement")
FREE_LIMIT = 5
STATEMENT_TTL = 7 * 24 * 3600      # 报表：一周内不重复请求（复核按申报触发，见 analysis/source_checks.py）
PRICE_TTL = 12 * 3600
NOT_COVERED_TTL = 30 * 24 * 3600
MIN_INTERVAL = 0.3
SOURCE_LABEL = "FMP"
PUBLIC_SITE = "https://site.financialmodelingprep.com"


class FmpNotCovered(DataUnavailable):
    """该代码不在当前（免费）订阅覆盖范围。"""


@dataclass(frozen=True)
class FmpResponse:
    rows: list[dict[str, Any]]
    fetched_at: datetime
    url: str                 # 出处链接（不含密钥）
    stale: bool = False


def public_url(endpoint: str, params: dict[str, Any]) -> str:
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return f"{BASE_URL}{endpoint}?{q}"


class FmpProvider(DataProvider):
    name = "fmp"

    def __init__(self, *, cache_dir: Path | None = None, api_key: str | None = None,
                 transport: httpx.BaseTransport | None = None, offline: bool = False):
        self._cache_dir = cache_dir
        self._api_key = api_key
        self._transport = transport
        self._offline = offline
        self._last_request = 0.0
        self._lock = threading.Lock()

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir or get_settings().data_dir / "raw" / "fmp"

    def _key(self) -> str | None:
        if self._api_key is not None:
            return self._api_key
        k = get_settings().fmp_api_key
        return k.get_secret_value().strip() if k else None

    # ------------------------------------------------------------ 公共接口
    def statement(self, endpoint: str, ticker: str, period: str = "annual", *, force: bool = False) -> FmpResponse:
        """period: annual | quarter。返回最近 FREE_LIMIT 期，按日期降序（FMP 原样）。"""
        if endpoint not in STATEMENTS:
            raise ValueError(endpoint)
        ticker = ticker.upper()
        params = {"symbol": ticker, "period": period, "limit": FREE_LIMIT}
        path = self.cache_dir / endpoint / f"{ticker}_{period}.json"
        return self._cached(endpoint, params, path, STATEMENT_TTL, force=force)

    def daily_prices(self, ticker: str, start: date, end: date, *, force: bool = False) -> FmpResponse:
        """未复权日线（historical-price-eod/full）。缓存按 ticker，一个文件覆盖最近一段区间。"""
        ticker = ticker.upper()
        params = {"symbol": ticker, "from": start.isoformat(), "to": end.isoformat()}
        path = self.cache_dir / "historical-price-eod" / f"{ticker}.json"
        resp = self._cached("historical-price-eod/full", params, path, PRICE_TTL, force=force, ranged=(start, end))
        return resp

    # ------------------------------------------------------------ 缓存
    def _cached(self, endpoint: str, params: dict[str, Any], path: Path, ttl: float, *, force: bool,
                ranged: tuple[date, date] | None = None) -> FmpResponse:
        url = public_url(endpoint, params)
        cached = None
        if path.exists():
            mtime = path.stat().st_mtime
            cached = (json.loads(path.read_text(encoding="utf-8")), datetime.fromtimestamp(mtime, UTC))
            body = cached[0]
            covers = ranged is None or (body.get("from") is not None and body["from"] <= ranged[0].isoformat()
                                        and body.get("to", "") >= ranged[1].isoformat())
            nc_ttl = NOT_COVERED_TTL if body.get("not_covered") else ttl
            if self._offline or (not force and time.time() - mtime <= nc_ttl and (covers or body.get("not_covered"))):
                return self._parse(body, cached[1], url)
        try:
            with self._lock:
                rows = self._fetch(endpoint, params)
        except FmpNotCovered as e:
            self._write(path, {"not_covered": str(e), "params": params})
            raise
        except DataUnavailable:
            if cached is not None and not cached[0].get("not_covered"):
                return self._parse(cached[0], cached[1], url, stale=True)
            raise
        body = {"rows": rows, "params": params}
        if ranged:
            body["from"], body["to"] = ranged[0].isoformat(), ranged[1].isoformat()
        self._write(path, body)
        return FmpResponse(rows, datetime.now(UTC), url)

    @staticmethod
    def _write(path: Path, body: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(body), encoding="utf-8")
        tmp.replace(path)

    def _parse(self, body: dict[str, Any], fetched_at: datetime, url: str, *, stale: bool = False) -> FmpResponse:
        if body.get("not_covered"):
            raise FmpNotCovered(body["not_covered"], provider=self.name)
        return FmpResponse(list(body.get("rows") or []), fetched_at, url, stale)

    # ------------------------------------------------------------ 网络
    def _fetch(self, endpoint: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        if self._offline:
            raise DataUnavailable(f"离线模式，没有 FMP {endpoint} 缓存", provider=self.name)
        key = self._key()
        if not key:
            raise DataUnavailable("backend/.env 未设置 FMP_API_KEY，无法复核", provider=self.name)
        wait = MIN_INTERVAL - (time.time() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        try:
            with httpx.Client(timeout=30, transport=self._transport) as client:
                r = client.get(BASE_URL + endpoint, params={**params, "apikey": key})
        except httpx.TransportError as e:
            raise DataUnavailable(f"连接 FMP 失败：{type(e).__name__}", provider=self.name) from e
        finally:
            self._last_request = time.time()
        text = r.text.replace(key, "***")
        if r.status_code == 402:
            if "symbol" in text.lower():
                raise FmpNotCovered(f"FMP 免费档不覆盖 {params.get('symbol')}", provider=self.name)
            raise DataUnavailable("FMP 免费档不支持该请求参数", provider=self.name)
        if r.status_code == 429 or "limit reach" in text.lower():
            raise DataUnavailable("FMP 今日免费额度（250 次）已用完，明天再试", provider=self.name)
        if r.status_code in (401, 403):
            raise DataUnavailable(f"FMP 拒绝访问（HTTP {r.status_code}），检查 FMP_API_KEY", provider=self.name)
        if r.status_code != 200:
            raise DataUnavailable(f"FMP 返回 HTTP {r.status_code}", provider=self.name)
        try:
            data = r.json()
        except ValueError as e:
            if "subscription" in text.lower() or "premium" in text.lower():
                raise FmpNotCovered(f"FMP 免费档不覆盖 {params.get('symbol')}", provider=self.name) from e
            raise DataUnavailable("FMP 返回的不是 JSON", provider=self.name) from e
        if isinstance(data, dict):
            msg = str(data.get("Error Message") or data.get("error") or data)[:160]
            if "symbol" in msg.lower() and ("subscription" in msg.lower() or "premium" in msg.lower()):
                raise FmpNotCovered(f"FMP 免费档不覆盖 {params.get('symbol')}", provider=self.name)
            raise DataUnavailable(f"FMP：{msg.replace(key, '***')}", provider=self.name)
        return data


fmp = FmpProvider()
register_provider(fmp)
