from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest

from unforgotten.core.challenge import (
    find_block_redirect_marker,
    find_body_challenge_marker,
    find_not_found_redirect_marker,
    find_off_profile_redirect_marker,
)
from unforgotten.core.models import MatchStatus, ProbeRequest, ProviderMetadata, QueryMethod
from unforgotten.engine.antibot import detect_challenge
from unforgotten.engine.scanner import ScanOptions, SearchEngine, retry_delay_seconds
from unforgotten.engine.stealth import BROWSER_PROFILES, randomize_request_headers
from unforgotten.providers.base import BaseProvider, StatusCodeProvider
from unforgotten.providers.catalog import GistProvider, GitHubProvider


class _FallbackProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="fallback-test",
            name="Fallback Test",
            category="tech",
            site_url="https://primary.test",
            profile_url_template="https://html.test/{username}",
            method=QueryMethod.STATUS_CODE,
        )

    def build_request(self, username: str) -> ProbeRequest:
        return ProbeRequest(
            url=f"https://primary.test/api/{username}",
            headers=dict(self.default_headers),
        )

    def build_fallback_requests(self, username: str) -> list[ProbeRequest]:
        return [
            ProbeRequest(
                url=f"https://html.test/{username}",
                headers=dict(self.default_headers),
            )
        ]


class _RedirectProvider(BaseProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="redirect-test",
            name="Redirect Test",
            category="tech",
            site_url="https://example.test",
            profile_url_template="https://example.test/{username}",
            method=QueryMethod.STATUS_CODE,
        )

    def evaluate(self, *, username, status_code, headers, body, url, json_body=None):
        return self.found(profile_url=url, reason="ok")


def test_retry_delay_honors_http_date_retry_after():
    future = datetime.now(timezone.utc) + timedelta(seconds=2)
    response = httpx.Response(429, headers={"Retry-After": format_datetime(future, usegmt=True)})
    assert 0.0 <= retry_delay_seconds(response, 1) <= 2.1


def test_retry_delay_past_http_date_is_zero():
    past = datetime.now(timezone.utc) - timedelta(seconds=30)
    response = httpx.Response(503, headers={"Retry-After": format_datetime(past, usegmt=True)})
    assert retry_delay_seconds(response, 1) == 0.0


def test_detect_challenge_from_header_and_body():
    assert detect_challenge(403, {"cf-mitigated": "challenge"}, "") == "cf-mitigated:challenge"
    assert detect_challenge(200, {}, "<title>Just a moment...</title>") is not None
    assert detect_challenge(200, {}, "<html>regular profile</html>") is None
    assert find_body_challenge_marker("<title>Just a moment...</title>") is not None


def test_block_redirect_detection():
    assert find_block_redirect_marker(
        "https://site.test/alice", "https://site.test/login?next=/alice"
    )
    assert find_block_redirect_marker("https://site.test/alice", "https://site.test/alice") is None
    assert (
        find_block_redirect_marker("https://site.test/alice", "https://site.test/alice?tab=repos")
        is None
    )


def test_off_profile_redirect_detection():
    assert (
        find_off_profile_redirect_marker("https://site.test/alice", "https://site.test/", "alice")
        == "site-root"
    )
    assert (
        find_off_profile_redirect_marker(
            "https://site.test/alice", "https://site.test/alice", "alice"
        )
        is None
    )
    assert (
        find_off_profile_redirect_marker(
            "https://site.test/alice", "https://www.site.test/alice/", "alice"
        )
        is None
    )
    assert (
        find_off_profile_redirect_marker(
            "https://site.test/alice", "https://site.test/404", "alice"
        )
        == "username-dropped"
    )
    assert (
        find_off_profile_redirect_marker(
            "https://play.site.test/player/alice", "https://other.test/play/", "alice"
        )
        == "cross-site:other.test"
    )


def test_not_found_redirect_detection():
    assert (
        find_not_found_redirect_marker("https://site.test/alice", "https://site.test/404")
        == "not-found-page:/404"
    )
    assert (
        find_not_found_redirect_marker("https://site.test/alice", "https://site.test/404/")
        == "not-found-page:/404"
    )
    assert find_not_found_redirect_marker(
        "https://site.test/alice", "https://site.test/page-not-found.html"
    )
    assert find_not_found_redirect_marker("https://site.test/alice", "https://site.test/not_found")
    assert find_not_found_redirect_marker("https://site.test/alice", "https://site.test/ooops")
    assert find_not_found_redirect_marker("https://site.test/alice", "https://site.test/oops/")
    assert (
        find_not_found_redirect_marker("https://site.test/alice", "https://other.test/404") is None
    )
    assert find_not_found_redirect_marker("https://site.test/404", "https://site.test/404") is None
    assert (
        find_not_found_redirect_marker("https://site.test/alice", "https://site.test/alice/404")
        is None
    )


def test_challenge_markers_cover_anubis_and_other_interstitials():
    assert (
        find_body_challenge_marker("<title>Making sure you&#39;re not a bot!</title>")
        == "making sure you're not a bot"
    )
    assert (
        find_body_challenge_marker("<title>Oh noes!</title><p>Protected by Anubis</p>")
        == "protected by anubis"
    )
    assert find_body_challenge_marker("<html>verifying you are human</html>") == (
        "verifying you are human"
    )
    assert find_body_challenge_marker("<title>Sina Visitor System</title>") == "sina visitor system"
    assert find_body_challenge_marker("<title>Tango Down! | GameBanana</title>") == "tango down!"
    assert find_body_challenge_marker("<title>Bot Challenge</title>") == "bot challenge"


def test_status_provider_treats_empty_200_body_as_unknown():
    outcome = _FallbackProvider().evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        url="https://html.test/alice",
    )
    assert outcome.status == MatchStatus.UNKNOWN
    assert "empty" in outcome.reason.lower()


def test_status_provider_treats_404_challenge_page_as_unknown():
    outcome = _FallbackProvider().evaluate(
        username="alice",
        status_code=404,
        headers={},
        body="<html><title>Just a moment...</title>challenge-platform</html>",
        url="https://example.test/alice",
    )
    assert outcome.status == MatchStatus.UNKNOWN
    assert "challenge" in outcome.reason.lower()


def test_stealth_profiles_keep_client_hints_coherent():
    rng = random.Random(11)
    chrome = BROWSER_PROFILES[0]
    firefox = BROWSER_PROFILES[2]
    chrome_headers = randomize_request_headers({"Accept": "application/json"}, rng, profile=chrome)
    assert chrome_headers["sec-ch-ua"]
    assert chrome_headers["sec-ch-ua-platform"] == '"Windows"'
    firefox_headers = randomize_request_headers(
        {"Accept": "application/json"}, rng, profile=firefox
    )
    assert "sec-ch-ua" not in firefox_headers
    assert "sec-ch-ua-platform" not in firefox_headers


def test_engine_retries_challenge_with_rotated_headers_and_marks_unknown():
    uas: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        uas.append(request.headers.get("user-agent", ""))
        return httpx.Response(200, text="<title>Just a moment...</title>")

    options = ScanOptions(use_cache=False, timeout=5.0, retries=1, jitter_ms=0)
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(4),
    )
    result = asyncio.run(engine.scan(["alice"], [_FallbackProvider()]))
    assert result[0].status == MatchStatus.UNKNOWN
    assert result[0].evidence
    assert len(uas) >= 2
    assert uas[0] != uas[1]


def test_engine_uses_fallback_endpoint_when_primary_blocked():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.method} {request.url}")
        if request.url.host == "primary.test":
            return httpx.Response(403, text="<html>Access denied</html>")
        if request.url.path == "/":
            return httpx.Response(200, text="warm")
        return httpx.Response(200, text="profile")

    options = ScanOptions(use_cache=False, timeout=5.0, retries=0)
    engine = SearchEngine(options=options, transport=httpx.MockTransport(handler))
    result = asyncio.run(engine.scan(["alice"], [_FallbackProvider()]))
    assert result[0].status == MatchStatus.FOUND
    assert any("html.test/alice" in entry for entry in seen)
    assert any("https://primary.test/" in entry for entry in seen)  # warmup root


def test_engine_redirect_to_login_is_unknown_not_found():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login":
            return httpx.Response(200, text="sign in page")
        return httpx.Response(302, headers={"Location": "https://example.test/login?next=/alice"})

    options = ScanOptions(use_cache=False, timeout=5.0, retries=0)
    engine = SearchEngine(options=options, transport=httpx.MockTransport(handler))
    result = asyncio.run(engine.scan(["alice"], [_RedirectProvider()]))
    assert result[0].status == MatchStatus.UNKNOWN
    assert "redirect" in result[0].reason.lower()


def test_engine_redirect_to_home_is_unknown_not_found():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(200, text="<html>home page</html>")
        return httpx.Response(302, headers={"Location": "https://example.test/"})

    options = ScanOptions(use_cache=False, timeout=5.0, retries=0)
    engine = SearchEngine(options=options, transport=httpx.MockTransport(handler))
    result = asyncio.run(engine.scan(["alice"], [_RedirectProvider()]))
    assert result[0].status == MatchStatus.UNKNOWN
    assert "redirect" in result[0].reason.lower()
    assert result[0].evidence == "site-root"


def test_engine_redirect_to_404_page_is_not_found():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/404":
            return httpx.Response(200, text="<html>page not found</html>")
        return httpx.Response(302, headers={"Location": "https://example.test/404"})

    options = ScanOptions(use_cache=False, timeout=5.0, retries=0)
    engine = SearchEngine(options=options, transport=httpx.MockTransport(handler))
    result = asyncio.run(engine.scan(["alice"], [_RedirectProvider()]))
    assert result[0].status == MatchStatus.NOT_FOUND
    assert result[0].evidence == "not-found-page:/404"
    assert result[0].profile_url is None


def test_github_token_header_and_html_fallback(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_example_token")
    provider = GitHubProvider()
    request = provider.build_request("alice")
    assert request.headers["Authorization"] == "Bearer ghp_example_token"
    assert request.headers["X-GitHub-Api-Version"] == "2022-11-28"
    fallbacks = provider.build_fallback_requests("alice")
    assert fallbacks and fallbacks[0].url == "https://github.com/alice"

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    assert "Authorization" not in provider.build_request("alice").headers


def test_github_challenge_page_not_classified_as_not_found():
    provider = GitHubProvider()
    outcome = provider.evaluate(
        username="alice",
        status_code=404,
        headers={},
        body="<html><title>Just a moment...</title></html>",
        url="https://github.com/alice",
    )
    assert outcome.status == MatchStatus.UNKNOWN


@pytest.mark.parametrize("status", [403, 429, 503])
def test_blocked_status_codes_are_retryable(status):
    from unforgotten.engine.antibot import is_retryable_status

    assert is_retryable_status(status)


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (200, "<html><title>octocat gists</title>octocaptcha_origin_optimization</html>"),
        (404, "<html><title>Page not found</title>captchaApiKey</html>"),
        (404, "<html><title>Page not found</title>/cdn-cgi/challenge-platform/x.js</html>"),
        (200, "<html><title>Profile</title>www.recaptcha.net</html>"),
        (200, "<html><title>Giphy</title>too many requests</html>"),
        (200, "<html><title>CodeChef</title>akamaihd.net</html>"),
        (404, "<html><title>Wattpad</title>awswaf challenge.js</html>"),
    ],
)
def test_vendor_markers_on_normal_pages_are_not_challenges(status, body):
    padded = body + ("x" * 20_000)
    assert detect_challenge(status, {}, padded) is None


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, "<html><title>Client Challenge</title></html>", "client challenge"),
        (202, "<html><script>window.gokuProps = {};</script>awswaf</html>", "gokuprops"),
        (403, "<html><title>Attention Required! | Cloudflare</title></html>", "attention required"),
        (403, "<html>Access denied</html>", "access denied"),
        (404, "<html><title>Just a moment...</title>challenge-platform</html>", "just a moment"),
    ],
)
def test_real_challenge_markers_are_detected(status, body, expected):
    assert detect_challenge(status, {}, body) == expected


def test_status_provider_404_with_captcha_bundle_is_not_found():
    outcome = _FallbackProvider().evaluate(
        username="alice",
        status_code=404,
        headers={},
        body="<html><title>Page not found</title>recaptchaSiteKey</html>" + ("x" * 20_000),
        url="https://example.test/alice",
    )
    assert outcome.status == MatchStatus.NOT_FOUND


def test_status_provider_200_with_octocaptcha_bundle_is_found():
    outcome = GistProvider().evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><title>alice gists</title>octocaptcha_origin_optimization</html>"
        + ("x" * 20_000),
        url="https://gist.github.com/alice",
    )
    assert outcome.status == MatchStatus.FOUND


def test_engine_does_not_retry_vendor_marker_on_normal_page():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            text=(
                "<html><title>alice</title>"
                "<script src='/cdn-cgi/challenge-platform/scripts/jsd/main.js'></script>"
                "</html>" + ("x" * 20_000)
            ),
        )

    options = ScanOptions(use_cache=False, timeout=5.0, retries=2, jitter_ms=0)
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(5),
    )
    result = asyncio.run(engine.scan(["alice"], [_FallbackProvider()]))
    assert result[0].status == MatchStatus.FOUND
    assert calls == 1
