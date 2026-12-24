from __future__ import annotations

import asyncio
import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from unforgotten.config.settings import ScanDefaults
from unforgotten.core.contracts import Provider
from unforgotten.core.models import Confidence, MatchStatus, ProbeOutcome, ScanResult
from unforgotten.engine.stealth import delay_seconds, randomize_request_headers
from unforgotten.storage.cache import CacheStore
from unforgotten.utils.logging import get_logger
from unforgotten.version import __version__

logger = get_logger(__name__)

ProgressCallback = Callable[[int, int, ScanResult], None]
DEFAULT_USER_AGENT = f"Unforgotten/{__version__} (+https://github.com/iyesska/Unforgotten)"
MAX_RETRY_WAIT_SECONDS = 5.0


def retry_delay_seconds(response: httpx.Response | None, attempt: int) -> float:
    """Bounded wait before the next retry, honoring a numeric Retry-After header."""
    if response is not None:
        retry_after = response.headers.get("retry-after")
        if retry_after is not None:
            try:
                requested = float(retry_after.strip())
            except ValueError:
                requested = None
            if requested is not None and requested >= 0:
                return min(requested, MAX_RETRY_WAIT_SECONDS)
    return min(0.4 * attempt, 1.2)


@dataclass(slots=True)
class ScanOptions:
    timeout: float = 10.0
    concurrency: int = 25
    retries: int = 1
    verify_tls: bool = True
    include_nsfw: bool = False
    use_cache: bool = True
    cache_ttl_seconds: int = 900
    proxy: str | None = None
    user_agent: str = DEFAULT_USER_AGENT
    stealth: bool = False
    delay_ms: int = 0
    jitter_ms: int = 0

    @classmethod
    def from_defaults(cls, defaults: ScanDefaults) -> ScanOptions:
        return cls(
            timeout=defaults.timeout,
            concurrency=defaults.concurrency,
            retries=defaults.retries,
            verify_tls=defaults.verify_tls,
            include_nsfw=defaults.include_nsfw,
            proxy=getattr(defaults, "proxy", None),
            user_agent=getattr(defaults, "user_agent", DEFAULT_USER_AGENT),
        )


class SearchEngine:
    """Async engine that probes providers for usernames."""

    def __init__(
        self,
        *,
        options: ScanOptions | None = None,
        cache: CacheStore | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self.options = options or ScanOptions()
        self.cache = cache
        self.transport = transport
        self._rng = rng or random.Random()

    async def scan(
        self,
        usernames: list[str],
        providers: list[Provider],
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> list[ScanResult]:
        limits = httpx.Limits(
            max_connections=max(1, self.options.concurrency),
            max_keepalive_connections=max(1, min(self.options.concurrency, 20)),
        )
        timeout = httpx.Timeout(self.options.timeout)
        semaphore = asyncio.Semaphore(max(1, self.options.concurrency))
        total = max(1, len(usernames) * len(providers))
        completed = 0
        results: list[ScanResult] = []

        client_kwargs: dict[str, Any] = {
            "timeout": timeout,
            "limits": limits,
            "follow_redirects": True,
            "verify": self.options.verify_tls,
            "http2": False,
        }
        if self.options.proxy:
            client_kwargs["proxy"] = self.options.proxy
        if self.transport is not None:
            client_kwargs["transport"] = self.transport

        async with httpx.AsyncClient(**client_kwargs) as client:
            scheduled = [
                (username, provider) for username in usernames for provider in providers
            ]
            if self.options.stealth:
                # Randomize request order so scan timing does not fingerprint the catalog order.
                self._rng.shuffle(scheduled)
            tasks = [
                asyncio.create_task(self._scan_one(client, semaphore, provider, username))
                for username, provider in scheduled
            ]
            for task in asyncio.as_completed(tasks):
                result = await task
                results.append(result)
                completed += 1
                if progress_callback is not None:
                    try:
                        progress_callback(completed, total, result)
                    except Exception:
                        logger.debug("progress callback failed", exc_info=True)

        provider_order = {p.metadata.id: index for index, p in enumerate(providers)}
        username_order = {name: index for index, name in enumerate(usernames)}
        results.sort(
            key=lambda r: (
                username_order.get(r.username, 10_000),
                provider_order.get(r.provider_id, 10_000),
            )
        )
        return results

    async def _scan_one(
        self,
        client: httpx.AsyncClient,
        semaphore: asyncio.Semaphore,
        provider: Provider,
        username: str,
    ) -> ScanResult:
        async with semaphore:
            return await self._scan_one_unlocked(client, provider, username)

    async def _scan_one_unlocked(
        self,
        client: httpx.AsyncClient,
        provider: Provider,
        username: str,
    ) -> ScanResult:
        meta = provider.metadata
        normalized = provider.normalize_username(username)
        cache_key = f"{meta.id}:{normalized.lower()}"

        if self.cache and self.options.use_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                cached.from_cache = True
                cached.username = username
                return cached

        if not provider.is_valid_username(normalized):
            outcome = ProbeOutcome(
                status=MatchStatus.INVALID,
                confidence=Confidence.HIGH,
                profile_url=None,
                reason="Username is not valid for this platform.",
            )
            return self._result_from_outcome(
                provider, username, outcome, http_status=None, elapsed_ms=0
            )

        try:
            request = provider.build_request(normalized)
            provider_headers = dict(request.headers)
            provider_ua = provider_headers.get("User-Agent")
            headers = dict(provider_headers)
            if not self.options.stealth and self.options.user_agent:
                # An explicit custom UA always wins. Otherwise providers may opt
                # into their own default UA (some reject the project UA at the edge).
                if (
                    self.options.user_agent != DEFAULT_USER_AGENT
                    or not provider_ua
                    or provider_ua == DEFAULT_USER_AGENT
                ):
                    headers["User-Agent"] = self.options.user_agent
            request = type(request)(
                url=request.url,
                method=request.method,
                headers=headers,
                params=request.params,
                json_body=request.json_body,
                data=request.data,
                allow_redirects=request.allow_redirects,
            )
        except Exception as exc:  # noqa: BLE001 - provider isolation
            logger.debug("provider build_request failed for %s: %s", meta.id, exc)
            outcome = ProbeOutcome(
                status=MatchStatus.ERROR,
                confidence=Confidence.NONE,
                profile_url=None,
                reason="Provider could not build request.",
                evidence=str(exc),
            )
            return self._result_from_outcome(
                provider, username, outcome, http_status=None, elapsed_ms=0
            )

        start = time.perf_counter()
        last_error: str | None = None
        response: httpx.Response | None = None
        attempts = max(1, self.options.retries + 1)

        for attempt in range(1, attempts + 1):
            request_headers = dict(request.headers)
            if self.options.stealth:
                request_headers = randomize_request_headers(provider_headers, self._rng)
                if self.options.user_agent != DEFAULT_USER_AGENT:
                    request_headers["User-Agent"] = self.options.user_agent
                elif provider_ua and provider_ua != DEFAULT_USER_AGENT:
                    # Provider-specific browser UAs (edge-filtered sites) stay intact.
                    request_headers["User-Agent"] = provider_ua
            pace = delay_seconds(
                self.options.delay_ms, self.options.jitter_ms, self._rng
            )
            if pace > 0:
                await asyncio.sleep(pace)
            try:
                response = await client.request(
                    request.method.upper(),
                    request.url,
                    headers=request_headers,
                    # Empty dict params would strip a query string already in the URL.
                    params=dict(request.params) or None,
                    json=request.json_body,
                    data=request.data,
                    follow_redirects=request.allow_redirects,
                )
                last_error = None
                if response.status_code not in (429, 500, 502, 503, 504):
                    break
                last_error = f"HTTP {response.status_code}"
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPError) as exc:
                last_error = str(exc)
                response = None
            except Exception as exc:  # noqa: BLE001 - network isolation
                last_error = str(exc)
                response = None

            if attempt < attempts:
                await asyncio.sleep(retry_delay_seconds(response, attempt))

        elapsed_ms = int((time.perf_counter() - start) * 1000)

        if response is None:
            outcome = ProbeOutcome(
                status=MatchStatus.ERROR,
                confidence=Confidence.NONE,
                profile_url=request.url,
                reason="Request failed.",
                evidence=last_error or "unknown network error",
            )
            return self._result_from_outcome(
                provider,
                username,
                outcome,
                http_status=None,
                elapsed_ms=elapsed_ms,
                error=last_error,
            )

        body = response.text or ""
        json_body: Any | None = None
        content_type = response.headers.get("content-type", "").lower()
        if "json" in content_type or body.lstrip().startswith(("{", "[")):
            try:
                json_body = response.json()
            except (ValueError, json.JSONDecodeError):
                json_body = None

        try:
            outcome = provider.evaluate(
                username=normalized,
                status_code=response.status_code,
                headers=dict(response.headers),
                body=body,
                url=str(response.url),
                json_body=json_body,
            )
        except Exception as exc:  # noqa: BLE001 - provider isolation
            logger.debug("provider evaluate failed for %s: %s", meta.id, exc)
            outcome = ProbeOutcome(
                status=MatchStatus.ERROR,
                confidence=Confidence.NONE,
                profile_url=request.url,
                reason="Provider evaluation failed.",
                evidence=str(exc),
            )

        result = self._result_from_outcome(
            provider,
            username,
            outcome,
            http_status=response.status_code,
            elapsed_ms=elapsed_ms,
            error=last_error,
        )
        result.final_url = str(response.url)

        if self.cache and self.options.use_cache and result.status != MatchStatus.ERROR:
            self.cache.set(cache_key, result, ttl_seconds=self.options.cache_ttl_seconds)
        return result

    @staticmethod
    def _result_from_outcome(
        provider: Provider,
        username: str,
        outcome: ProbeOutcome,
        *,
        http_status: int | None,
        elapsed_ms: int | None,
        error: str | None = None,
    ) -> ScanResult:
        meta = provider.metadata
        return ScanResult(
            username=username,
            provider_id=meta.id,
            provider_name=meta.name,
            category=meta.category,
            site_url=meta.site_url,
            profile_url=outcome.profile_url,
            status=outcome.status,
            confidence=outcome.confidence,
            reason=outcome.reason,
            evidence=outcome.evidence,
            method=meta.method,
            http_status=http_status,
            elapsed_ms=elapsed_ms,
            error=error,
            final_url=None,
        )
