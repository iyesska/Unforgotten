from __future__ import annotations

import asyncio
import random
import re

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
from unforgotten.engine.stealth import (
    ACCEPT_LANGUAGES,
    BROWSER_ACCEPT,
    BROWSER_PROFILES,
    BROWSER_USER_AGENTS,
    MAX_DELAY_MS,
    align_client_hints,
    delay_seconds,
    human_pace_seconds,
    randomize_request_headers,
)
from unforgotten.providers.base import StatusCodeProvider
from unforgotten.providers.catalog import _BROWSER_USER_AGENT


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
        return ProbeRequest(
            url=f"https://example.test/users?name={self.normalize_username(username)}"
        )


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


def test_retry_backoff_releases_concurrency_slot(monkeypatch):
    import unforgotten.engine.scanner as scanner_module

    monkeypatch.setattr(scanner_module, "retry_delay_seconds", lambda response, attempt: 0.05)
    seen: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "a.test":
            seen.append("a")
            if seen.count("a") == 1:
                return httpx.Response(429, text="slow down")
            return httpx.Response(200, text="ok")
        seen.append("b")
        return httpx.Response(200, text="ok")

    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=1,
        concurrency=1,
        host_concurrency=2,
        warmup_on_challenge=False,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(options=options, transport=httpx.MockTransport(handler))
    results = asyncio.run(
        engine.scan(
            ["alice"],
            [_NamedProvider("a", "a.test"), _NamedProvider("b", "b.test")],
        )
    )
    assert [r.status for r in results] == [MatchStatus.FOUND, MatchStatus.FOUND]
    # While the first provider sleeps through its retry backoff, the single
    # concurrency slot is free for the other provider.
    assert seen == ["a", "b", "a"]


class _NamedProvider(StatusCodeProvider):
    def __init__(
        self, provider_id: str, host: str = "example.test", accept: str | None = None
    ) -> None:
        self._provider_id = provider_id
        self._host = host
        self._accept = accept

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self._provider_id,
            name=self._provider_id,
            category="tech",
            site_url=f"https://{self._host}",
            profile_url_template=f"https://{self._host}/{{username}}",
            method=QueryMethod.STATUS_CODE,
        )

    def build_request(self, username: str) -> ProbeRequest:
        headers = dict(self.default_headers)
        if self._accept:
            headers["Accept"] = self._accept
        return ProbeRequest(url=f"https://{self._host}/{username}", headers=headers)


def test_randomize_request_headers_swaps_generic_accept_and_keeps_json():
    rng = random.Random(5)
    html_headers = randomize_request_headers(
        {"Accept": "text/html,application/json;q=0.9,*/*;q=0.8"}, rng
    )
    assert html_headers["Accept"] == BROWSER_ACCEPT
    assert html_headers["User-Agent"] in BROWSER_USER_AGENTS
    assert html_headers["Accept-Language"] in ACCEPT_LANGUAGES
    assert html_headers["Sec-Fetch-Mode"] == "navigate"
    assert html_headers["Upgrade-Insecure-Requests"] == "1"

    json_headers = randomize_request_headers({"Accept": "application/json"}, rng)
    assert json_headers["Accept"] == "application/json"
    assert json_headers["User-Agent"] in BROWSER_USER_AGENTS


def test_delay_seconds_bounds_and_zero():
    assert delay_seconds(0, 0) == 0.0
    assert delay_seconds(-10, -10) == 0.0
    assert delay_seconds(100, 0) == pytest.approx(0.1)
    rng = random.Random(3)
    varied = {round(delay_seconds(50, 200, rng), 4) for _ in range(30)}
    assert len(varied) > 1
    assert all(0.05 <= value <= 0.25 for value in varied)
    assert delay_seconds(MAX_DELAY_MS * 10, 0) == pytest.approx(MAX_DELAY_MS / 1000)


def test_stealth_rotates_headers_and_shuffles_schedule():
    seen: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, dict(request.headers)))
        return httpx.Response(200, text="ok")

    providers = [_NamedProvider(f"p{i}", f"site-{i}.test") for i in range(12)]
    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        stealth=True,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(7),
    )
    results = asyncio.run(engine.scan(["alice"], providers))
    # Results stay in the caller's provider order even though requests were shuffled.
    assert [r.provider_id for r in results] == [p.metadata.id for p in providers]
    assert all(r.status == MatchStatus.FOUND for r in results)
    hosts = [host for host, _ in seen]
    assert sorted(hosts) == sorted(f"site-{i}.test" for i in range(12))
    assert hosts != [f"site-{i}.test" for i in range(12)]
    agents = {headers["user-agent"] for _, headers in seen}
    assert agents <= set(BROWSER_USER_AGENTS)
    assert len(agents) > 1
    assert all("unforgotten" not in agent.lower() for agent in agents)
    assert all(headers["accept"] == BROWSER_ACCEPT for _, headers in seen)
    assert all(headers["accept-language"] in ACCEPT_LANGUAGES for _, headers in seen)
    assert all(headers["sec-fetch-mode"] == "navigate" for _, headers in seen)


def test_stealth_preserves_explicit_user_agent_and_provider_accept():
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.headers))
        return httpx.Response(200, text="ok")

    provider = _NamedProvider("json", "json.test", accept="application/json")
    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        stealth=True,
        user_agent="CustomAgent/9.9",
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(1),
    )
    asyncio.run(engine.scan(["alice"], [provider]))
    assert seen[0]["user-agent"] == "CustomAgent/9.9"
    assert seen[0]["accept"] == "application/json"
    # JSON-only probes look like same-origin fetch calls, not address-bar navigations.
    assert seen[0]["sec-fetch-site"] == "same-origin"
    assert seen[0]["sec-fetch-mode"] == "cors"
    assert seen[0]["sec-fetch-dest"] == "empty"
    assert seen[0]["origin"] == "https://json.test"


def test_stealth_keeps_provider_specific_browser_user_agent():
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("user-agent"))
        return httpx.Response(200, text="ok")

    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        stealth=True,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(2),
    )
    asyncio.run(engine.scan(["alice"], [_ProviderUAProvider()]))
    assert seen == ["ProviderBrowser/1.0"]


def test_stealth_pins_one_identity_per_host_across_probes():
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.headers))
        return httpx.Response(200, text="ok")

    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        stealth=True,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(11),
    )
    asyncio.run(engine.scan(["alice", "bob"], [_NamedProvider("shared", "shared.test")]))
    assert len(seen) == 2
    # Same host, same persona: UA, language and hints stay pinned instead of rotating.
    assert seen[0]["user-agent"] == seen[1]["user-agent"]
    assert seen[0]["user-agent"] in BROWSER_USER_AGENTS
    assert seen[0]["accept-language"] == seen[1]["accept-language"]
    assert seen[0]["sec-fetch-site"] == "none"
    assert seen[0]["sec-fetch-mode"] == "navigate"


def test_stealth_rotates_identity_on_block_retry(monkeypatch):
    seen: list[dict[str, str]] = []
    responses = iter([httpx.Response(429), httpx.Response(200, text="ok")])

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.headers))
        return next(responses)

    async def fast_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("unforgotten.engine.scanner.asyncio.sleep", fast_sleep)
    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=1,
        stealth=True,
        delay_ms=0,
        jitter_ms=0,
        warmup_on_challenge=False,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(12),
    )
    results = asyncio.run(engine.scan(["alice"], [_NamedProvider("p", "shared.test")]))
    assert results[0].status == MatchStatus.FOUND
    assert len(seen) >= 2
    blocked_ua = seen[0]["user-agent"]
    retry_headers = [h for h in seen[1:] if h["user-agent"] != blocked_ua]
    assert retry_headers, "blocked persona should rotate on retry"


def test_stealth_quarantines_host_after_repeated_blocks():
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(403, text="denied")

    providers = [
        _NamedProvider("p1", "blocked.test"),
        _NamedProvider("p2", "blocked.test"),
    ]
    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        stealth=False,
        concurrency=1,
        host_block_limit=1,
        warmup_on_challenge=False,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(13),
    )
    results = asyncio.run(engine.scan(["alice"], providers))
    assert len(requests) == 1
    assert all(r.status == MatchStatus.UNKNOWN for r in results)
    assert all("quarantined" in (r.reason or "") for r in results)
    assert all(r.evidence == "quarantine:blocked.test" for r in results)


def test_human_pace_seconds_is_skewed_and_bounded():
    rng = random.Random(21)
    assert human_pace_seconds(0, 0, rng) == 0.0
    samples = [human_pace_seconds(100, 200, rng) for _ in range(1500)]
    assert all(0.1 <= value <= MAX_DELAY_MS / 1000 for value in samples)
    extra = [value - 0.1 for value in samples]
    mean = sum(extra) / len(extra)
    ordered = sorted(extra)
    median = ordered[len(ordered) // 2]
    assert mean >= median  # log-normal body is right-skewed
    assert max(extra) > 0.5  # occasional reading pause
    assert min(extra) < 0.2  # fast skims still happen


def test_randomize_headers_follow_request_kind():
    rng = random.Random(3)
    fetch = randomize_request_headers(
        {"Accept": "application/json"},
        rng,
        url="https://api.example.test/v1/users/alice",
        site_url="https://example.test",
    )
    assert fetch["Sec-Fetch-Dest"] == "empty"
    assert fetch["Sec-Fetch-Mode"] == "cors"
    assert fetch["Sec-Fetch-Site"] == "same-site"
    assert fetch["Origin"] == "https://example.test"
    assert fetch["Referer"] == "https://example.test/"
    assert "Upgrade-Insecure-Requests" not in fetch
    assert "Sec-Fetch-User" not in fetch

    same_origin = randomize_request_headers(
        {"Accept": "application/json"},
        rng,
        url="https://example.test/api/check",
        site_url="https://example.test",
    )
    assert same_origin["Sec-Fetch-Site"] == "same-origin"

    warm = randomize_request_headers(
        {"Accept": BROWSER_ACCEPT},
        rng,
        url="https://example.test/alice",
        site_url="https://example.test",
        referer="https://example.test/",
    )
    assert warm["Sec-Fetch-Mode"] == "navigate"
    assert warm["Sec-Fetch-Site"] == "same-origin"
    assert warm["Referer"] == "https://example.test/"
    assert "Origin" not in warm


def test_browser_profiles_keep_client_hints_coherent():
    rng = random.Random(4)
    for profile in BROWSER_PROFILES:
        headers = randomize_request_headers({"Accept": BROWSER_ACCEPT}, rng, profile=profile)
        assert headers["User-Agent"] == profile.user_agent
        if profile.sec_ch_ua:
            assert headers["sec-ch-ua"] == profile.sec_ch_ua
            assert headers["sec-ch-ua-platform"] == f'"{profile.platform}"'
        else:
            assert "sec-ch-ua" not in headers
            assert "sec-ch-ua-mobile" not in headers
            assert "sec-ch-ua-platform" not in headers


def test_browser_profiles_use_current_versions_with_matching_hints():
    for profile in BROWSER_PROFILES:
        ua = profile.user_agent
        chromium = re.search(r"Chrome/(\d+)\.", ua)
        firefox = re.search(r"Firefox/(\d+)\.", ua)
        safari = re.search(r"Version/(\d+\.\d+)", ua)
        if chromium:
            major = chromium.group(1)
            assert int(major) >= 159
            assert profile.sec_ch_ua is not None
            assert f'"Chromium";v="{major}"' in profile.sec_ch_ua
            brand = "Microsoft Edge" if "Edg/" in ua else "Google Chrome"
            assert f'"{brand}";v="{major}"' in profile.sec_ch_ua
            edge = re.search(r"Edg/(\d+)\.", ua)
            if edge:
                assert edge.group(1) == major
        elif firefox:
            assert int(firefox.group(1)) >= 162
            assert profile.sec_ch_ua is None
        else:
            assert safari is not None
            assert tuple(int(part) for part in safari.group(1).split(".")) >= (27, 3)
            assert profile.sec_ch_ua is None


def test_provider_browser_user_agent_matches_current_chrome_profile():
    assert _BROWSER_USER_AGENT == BROWSER_PROFILES[0].user_agent


def test_align_client_hints_strips_hints_for_unknown_user_agents():
    headers = {
        "sec-ch-ua": '"Google Chrome";v="159", "Chromium";v="159"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    }
    assert align_client_hints(headers, "ProviderBrowser/1.0") is False
    assert headers == {}


class _ChromeUAProvider(StatusCodeProvider):
    default_headers = {
        **StatusCodeProvider.default_headers,
        "User-Agent": BROWSER_PROFILES[0].user_agent,
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="chrome-ua-test",
            name="Chrome UA Test",
            category="tech",
            site_url="https://example.test",
            profile_url_template="https://example.test/{username}",
            method=QueryMethod.STATUS_CODE,
        )


def test_stealth_realigns_client_hints_to_provider_chrome_user_agent():
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.headers))
        return httpx.Response(200, text="ok")

    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        stealth=True,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(9),
    )
    asyncio.run(engine.scan(["alice"], [_ChromeUAProvider()]))
    assert seen[0]["user-agent"] == BROWSER_PROFILES[0].user_agent
    assert seen[0]["sec-ch-ua"] == BROWSER_PROFILES[0].sec_ch_ua
    assert seen[0]["sec-ch-ua-platform"] == '"Windows"'
    assert seen[0]["sec-ch-ua-mobile"] == "?0"
