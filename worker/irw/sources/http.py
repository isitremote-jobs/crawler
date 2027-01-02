from __future__ import annotations

import asyncio
import math
import random
from collections import defaultdict
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from irw.core.errors import ErrorType, SourceError, classify_http_error

RETRY_AFTER_CAP_S = 60.0
_RETRY_AFTER_STATUSES = (429, 503)
# Adaptive pacing on 429: the whole host pauses (Retry-After, else COOLDOWN_S) and its interval grows by
# SLOWDOWN up to MAX_SLOWDOWN x the configured one; each success eases it back by RELAX towards the configured one.
COOLDOWN_S = 30.0
# A host that still refuses right after its pause gets a pause twice as long, up to this; one answer resets it.
MAX_COOLDOWN_S = 240.0
SLOWDOWN = 1.5
MAX_SLOWDOWN = 4.0
RELAX = 0.97


def retry_after_seconds(value: str | None, *, now: datetime | None = None) -> float | None:
    """Parse a Retry-After header (delta-seconds or HTTP-date), clamped to [0, cap]."""
    text = (value or "").strip()
    if not text:
        return None
    try:
        seconds = float(text)
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - (now or datetime.now(UTC))).total_seconds()
    if math.isnan(seconds):
        return None
    return min(max(seconds, 0.0), RETRY_AFTER_CAP_S)


class HttpClient:
    def __init__(
        self,
        *,
        timeout: float = 25.0,
        retries: int = 2,
        user_agent: str = "JobMonitor/0.1 (personal research; +https://localhost)",
        min_interval_seconds: float = 0.35,
        host_intervals: dict[str, float] | None = None,
        host_groups: dict[str, str] | None = None,
        max_connections: int = 100,
        fail_fast_429: set[str] | frozenset[str] = frozenset(),
    ) -> None:
        self.retries = retries
        self.min_interval_seconds = min_interval_seconds
        self.host_intervals = host_intervals or {}
        # Subdomains that share one rate limit (e.g. every *.jobs.personio.de board) are paced as one host.
        self.host_groups = host_groups or {}
        # Hosts (after grouping) whose 429s are raised at once instead of retried: the caller re-queues the work.
        self.fail_fast_429 = set(fail_fast_429)
        self._base_intervals = dict(self.host_intervals)
        self._cooldown_until: dict[str, float] = defaultdict(float)
        self.rate_limited: dict[str, int] = defaultdict(int)  # 429 responses per host
        self._refusals: dict[str, int] = defaultdict(int)  # pauses in a row without an answer in between
        self.answered: dict[str, int] = defaultdict(int)  # successful responses per host
        # The first refusal of each host: answers it gave before, and the Retry-After it sent (uncapped), for the run log.
        self.first_refusal: dict[str, dict[str, Any]] = {}
        self._last_request_at: dict[str, float] = defaultdict(float)
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._map_lock = asyncio.Lock()
        self.pace_wait_s = 0.0
        self.retry_wait_s = 0.0
        self.request_count = 0
        self.client = httpx.AsyncClient(
            timeout=timeout,
            headers={
                "User-Agent": user_agent,
                "Accept": "application/json, application/xml, text/xml, */*",
            },
            follow_redirects=True,
            limits=httpx.Limits(max_connections=max_connections, max_keepalive_connections=max_connections),
        )

    async def close(self) -> None:
        await self.client.aclose()

    def reset_stats(self) -> None:
        self.pace_wait_s = 0.0
        self.retry_wait_s = 0.0
        self.request_count = 0

    @property
    def stats(self) -> dict[str, Any]:
        """Since the last reset: requests sent (every attempt, incl. retries and
        network failures) and seconds spent waiting (host pacing + retry backoff)."""
        return {"requests": self.request_count, "wait_s": round(self.pace_wait_s + self.retry_wait_s, 3)}

    def _host(self, url: str) -> str:
        host = (urlparse(url).hostname or "unknown").lower()
        for suffix, group in self.host_groups.items():
            if host == suffix or host.endswith("." + suffix):
                return group
        return host

    async def _lock_for(self, host: str) -> asyncio.Lock:
        async with self._map_lock:
            lock = self._host_locks.get(host)
            if lock is None:
                lock = asyncio.Lock()
                self._host_locks[host] = lock
            return lock

    async def _pace(self, host: str) -> None:
        lock = await self._lock_for(host)
        async with lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            interval = self.host_intervals.get(host, self.min_interval_seconds)
            wait = max(interval - (now - self._last_request_at[host]), self._cooldown_until[host] - now)
            if wait > 0:
                self.pace_wait_s += wait
                await asyncio.sleep(wait)
            self._last_request_at[host] = loop.time()

    def _on_429(self, host: str, retry_after: float | None) -> None:
        """Slow the whole host down, not just this request: pause it and widen its interval."""
        self.rate_limited[host] += 1
        loop = asyncio.get_running_loop()
        now = loop.time()
        if now >= self._cooldown_until[host]:  # requests already on their way when the pause began don't count again
            self._refusals[host] += 1
        pause = min(COOLDOWN_S * 2 ** (max(self._refusals[host], 1) - 1), MAX_COOLDOWN_S)
        self._cooldown_until[host] = max(self._cooldown_until[host], now + (retry_after or pause))
        base = self._base_intervals.get(host, self.min_interval_seconds)
        current = self.host_intervals.get(host, base)
        self.host_intervals[host] = min(current * SLOWDOWN, base * MAX_SLOWDOWN)

    def _on_success(self, host: str) -> None:
        self.answered[host] += 1
        self._refusals[host] = 0
        base = self._base_intervals.get(host, self.min_interval_seconds)
        current = self.host_intervals.get(host, base)
        if current > base:
            self.host_intervals[host] = max(base, current * RELAX)

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        last_error: SourceError | None = None
        host = self._host(url)
        for attempt in range(self.retries + 1):
            await self._pace(host)
            self.request_count += 1
            retry_after: float | None = None
            try:
                response = await self.client.request(
                    method, url, params=params, json=json, headers=headers
                )
            except httpx.TimeoutException as exc:
                last_error = SourceError(ErrorType.TIMEOUT, str(exc))
            except httpx.HTTPError as exc:
                last_error = SourceError(ErrorType.NETWORK, str(exc))
            else:
                status = response.status_code
                if status < 400:
                    self._on_success(host)
                    return response
                if status != 429 and status < 500:
                    body = response.text[:300].lower()
                    error_type = classify_http_error(status)
                    if "captcha" in body or "akamai" in body or "attention required" in body:
                        error_type = ErrorType.BLOCKED
                    raise SourceError(error_type, f"HTTP {status} for {url}", http_status=status)
                last_error = SourceError(
                    classify_http_error(status), f"HTTP {status} for {url}", http_status=status
                )
                if status in _RETRY_AFTER_STATUSES:
                    retry_after = retry_after_seconds(response.headers.get("Retry-After"))
                if status == 429:
                    self.first_refusal.setdefault(
                        host, {"after_answers": self.answered[host], "retry_after": response.headers.get("Retry-After")})
                    self._on_429(host, retry_after)
                    if host in self.fail_fast_429:
                        raise last_error
            if attempt < self.retries:
                delay = retry_after if retry_after is not None else (2**attempt) + random.random()
                if last_error.http_status == 429:  # rate limited: back off harder than for a flaky 5xx
                    delay = max(delay, 4.0 * 2**attempt + random.random())
                self.retry_wait_s += delay
                await asyncio.sleep(delay)
        assert last_error is not None
        raise last_error

    async def get_json(self, url: str, **kwargs: Any) -> Any:
        response = await self.request("GET", url, **kwargs)
        try:
            return response.json()
        except ValueError as exc:
            raise SourceError(ErrorType.PARSER, f"Invalid JSON from {url}: {exc}") from exc

    async def post_json(self, url: str, json: Any, **kwargs: Any) -> Any:
        response = await self.request("POST", url, json=json, **kwargs)
        try:
            return response.json()
        except ValueError as exc:
            raise SourceError(ErrorType.PARSER, f"Invalid JSON from {url}: {exc}") from exc

    async def get_text(self, url: str, **kwargs: Any) -> str:
        response = await self.request("GET", url, **kwargs)
        return response.text
