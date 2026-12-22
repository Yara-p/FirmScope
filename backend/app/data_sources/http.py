"""通用 HTTP 工具：限速、重试（指数退避）、本地文件缓存。"""

from __future__ import annotations

import json
import random
import threading
import time
from pathlib import Path
from typing import Any

import httpx

RETRY_STATUS = {429, 500, 502, 503, 504}


class RateLimiter:
    """全局最小间隔限速，线程安全。"""

    def __init__(self, max_per_second: float):
        if max_per_second <= 0:
            raise ValueError("max_per_second 必须 > 0")
        self.min_interval = 1.0 / max_per_second
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self.min_interval
        if delay > 0:
            time.sleep(delay)


class HttpFetchError(Exception):
    def __init__(self, url: str, status: int | None, message: str):
        super().__init__(f"{message}（{status or '无响应'}）：{url}")
        self.url = url
        self.status = status


class CachedHttpClient:
    def __init__(self, *, headers: dict[str, str], limiter: RateLimiter, cache_dir: Path,
                 max_attempts: int = 5, timeout: float = 60.0, transport: httpx.BaseTransport | None = None):
        self._client = httpx.Client(headers=headers, timeout=timeout, follow_redirects=True, transport=transport)
        self._limiter = limiter
        self._cache_dir = cache_dir
        self._max_attempts = max_attempts

    def cache_path(self, key: str) -> Path:
        return self._cache_dir / key

    def get_bytes(self, url: str, *, cache_key: str, max_age_seconds: float | None) -> bytes:
        """max_age_seconds=None 表示永久缓存（申报原文这类不会变的文件）。"""
        path = self.cache_path(cache_key)
        if path.exists():
            age = time.time() - path.stat().st_mtime
            if max_age_seconds is None or age <= max_age_seconds:
                return path.read_bytes()
        content = self._fetch(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(content)
        tmp.replace(path)
        return content

    def get_json(self, url: str, *, cache_key: str, max_age_seconds: float | None) -> Any:
        return json.loads(self.get_bytes(url, cache_key=cache_key, max_age_seconds=max_age_seconds))

    def _fetch(self, url: str) -> bytes:
        last_status: int | None = None
        for attempt in range(self._max_attempts):
            self._limiter.wait()
            try:
                r = self._client.get(url)
            except httpx.TransportError:
                last_status = None
            else:
                if r.status_code == 200:
                    return r.content
                if r.status_code == 404:
                    raise HttpFetchError(url, 404, "数据源没有这个文件")
                if r.status_code not in RETRY_STATUS:
                    raise HttpFetchError(url, r.status_code, "请求被拒绝")
                last_status = r.status_code
                retry_after = r.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    time.sleep(min(int(retry_after), 60))
                    continue
            if attempt < self._max_attempts - 1:
                time.sleep(min(2**attempt, 30) + random.uniform(0, 0.5))
        raise HttpFetchError(url, last_status, f"重试 {self._max_attempts} 次仍失败")
