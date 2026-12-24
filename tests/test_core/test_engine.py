from __future__ import annotations

import asyncio

import httpx
import pytest

from unforgotten.core.models import MatchStatus, ProbeRequest, ProviderMetadata, QueryMethod
from unforgotten.engine.scanner import (
    DEFAULT_USER_AGENT,
    MAX_RETRY_WAIT_SECONDS,
    ScanOptions,
    SearchEngine,
    retry_delay_seconds,
)
from unforgotten.providers.base import StatusCodeProvider


class _QueryProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="query-test",
            name="Query Test",
            category="tech",
            site_url="https://example.test",
            profile_url_template="https://example.test/users?name={username}",
            method=QueryMethod.STATUS_CODE,
        )

    def build_request(self, username: str) -> ProbeRequest:
        return ProbeRequest(url=f"https://example.test/users?name={self.normalize_username(username)}")


class _ProviderUAProvider(StatusCodeProvider):
    default_headers = {
        **StatusCodeProvider.default_headers,
        "User-Agent": "ProviderBrowser/1.0",
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="ua-test",
            name="UA Test",
            category="tech",
            site_url="https://example.test",
            profile_url_template="https://example.test/{username}",
            method=QueryMethod.STATUS_CODE,
        )


def test_engine_preserves_query_string_embedded_in_provider_url():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, text="ok")

    options = ScanOptions(use_cache=False, timeout=5.0, retries=0)
    engine = SearchEngine(options=options, transport=httpx.MockTransport(handler))
    results = asyncio.run(engine.scan(["alice"], [_QueryProvider()]))
    assert seen == ["https://example.test/users?name=alice"]
    assert results[0].status == MatchStatus.FOUND


def _capture_user_agent(options: ScanOptions) -> list[str | None]:
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("user-agent"))
        return httpx.Response(200, text="ok")

    engine = SearchEngine(options=options, transport=httpx.MockTransport(handler))
    asyncio.run(engine.scan(["alice"], [_ProviderUAProvider()]))
    return seen


def test_provider_specific_user_agent_survives_default_config():
    options = ScanOptions(use_cache=False, timeout=5.0, retries=0)
    assert options.user_agent == DEFAULT_USER_AGENT
    assert _capture_user_agent(options) == ["ProviderBrowser/1.0"]


def test_explicit_user_agent_overrides_provider_specific_user_agent():
    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        user_agent="CustomAgent/2.0",
    )
    assert _capture_user_agent(options) == ["CustomAgent/2.0"]


def test_retry_delay_honors_numeric_retry_after():
    response = httpx.Response(429, headers={"Retry-After": "2"})
    assert retry_delay_seconds(response, 1) == 2.0


def test_retry_delay_caps_retry_after():
    response = httpx.Response(429, headers={"Retry-After": "999"})
    assert retry_delay_seconds(response, 1) == MAX_RETRY_WAIT_SECONDS


def test_retry_delay_falls_back_on_missing_or_invalid_retry_after():
    assert retry_delay_seconds(None, 1) == pytest.approx(0.4)
    invalid = httpx.Response(429, headers={"Retry-After": "later"})
    assert retry_delay_seconds(invalid, 2) == pytest.approx(0.8)
    missing = httpx.Response(429)
    assert retry_delay_seconds(missing, 4) == pytest.approx(1.2)
