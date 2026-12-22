"""限速、重试、缓存。用 httpx.MockTransport，不访问网络。"""

import time

import httpx
import pytest

from app.data_sources.http import CachedHttpClient, HttpFetchError, RateLimiter


def _client(tmp_path, handler, rate=1000.0):
    return CachedHttpClient(headers={"User-Agent": "test test@example.com"}, limiter=RateLimiter(rate),
                            cache_dir=tmp_path, max_attempts=3, transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr("app.data_sources.http.time.sleep", lambda s: None)


def test_sends_user_agent_and_caches(tmp_path):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(200, json={"ok": True})

    c = _client(tmp_path, handler)
    assert c.get_json("https://x/a", cache_key="a.json", max_age_seconds=None) == {"ok": True}
    assert c.get_json("https://x/a", cache_key="a.json", max_age_seconds=None) == {"ok": True}
    assert len(calls) == 1
    assert calls[0].headers["User-Agent"] == "test test@example.com"


def test_expired_cache_refetches(tmp_path):
    calls = []
    c = _client(tmp_path, lambda r: calls.append(r) or httpx.Response(200, json={}))
    c.get_json("https://x/a", cache_key="a.json", max_age_seconds=0)
    c.get_json("https://x/a", cache_key="a.json", max_age_seconds=0)
    assert len(calls) == 2


def test_retries_on_503_then_succeeds(tmp_path):
    responses = iter([httpx.Response(503), httpx.Response(429), httpx.Response(200, json={"n": 1})])
    c = _client(tmp_path, lambda r: next(responses))
    assert c.get_json("https://x/a", cache_key="a.json", max_age_seconds=None) == {"n": 1}


def test_gives_up_after_max_attempts(tmp_path):
    c = _client(tmp_path, lambda r: httpx.Response(503))
    with pytest.raises(HttpFetchError) as e:
        c.get_json("https://x/a", cache_key="a.json", max_age_seconds=None)
    assert e.value.status == 503


@pytest.mark.parametrize("status", [403, 404])
def test_does_not_retry_client_errors(tmp_path, status):
    calls = []
    c = _client(tmp_path, lambda r: calls.append(r) or httpx.Response(status))
    with pytest.raises(HttpFetchError):
        c.get_json("https://x/a", cache_key="a.json", max_age_seconds=None)
    assert len(calls) == 1


def test_rate_limiter_spacing(monkeypatch):
    monkeypatch.undo()  # 需要真实 sleep
    limiter = RateLimiter(20.0)
    t = time.monotonic()
    for _ in range(5):
        limiter.wait()
    assert time.monotonic() - t >= 4 * 0.05 * 0.9
