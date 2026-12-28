from __future__ import annotations

import asyncio
import json
import random
import sys
import types

import httpx
import pytest

from unforgotten.core.models import MatchStatus, ProbeRequest, ProviderMetadata, QueryMethod
from unforgotten.engine import challenge_bypass as bypass_module
from unforgotten.engine.challenge_bypass import (
    AutoSolver,
    ChallengeBypassError,
    ChallengeSolution,
    CurlCffiSolver,
    FlareSolverrSolver,
    PlaywrightSolver,
    SolverUnavailable,
    build_challenge_solver,
)
from unforgotten.engine.scanner import ScanOptions, SearchEngine
from unforgotten.providers.base import StatusCodeProvider


class _HostProvider(StatusCodeProvider):
    def __init__(self, provider_id: str = "p", host: str = "blocked.test") -> None:
        self._provider_id = provider_id
        self._host = host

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
        return ProbeRequest(url=f"https://{self._host}/{self.normalize_username(username)}")


class _FakeSolver:
    def __init__(self, *, result=None, exc: Exception | None = None, name: str = "fake"):
        self.name = name
        self.result = result
        self.exc = exc
        self.calls: list[tuple[str, float]] = []

    async def solve(self, url: str, *, timeout: float = 45.0) -> ChallengeSolution | None:
        self.calls.append((url, timeout))
        if self.exc is not None:
            raise self.exc
        if callable(self.result):
            return self.result(url)
        return self.result


def _solution(
    url: str,
    *,
    body: str = "profile page",
    status_code: int = 200,
    cookies: dict[str, str] | None = None,
    user_agent: str | None = "SolvedBrowser/1.0",
    headers: dict[str, str] | None = None,
) -> ChallengeSolution:
    return ChallengeSolution(
        provider="fake",
        requested_url=url,
        url=url,
        status_code=status_code,
        body=body,
        headers=headers if headers is not None else {"content-type": "text/html"},
        cookies=cookies or {},
        user_agent=user_agent,
    )


def _flare_client(payload, *, status: int = 200, seen: list[httpx.Request] | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if isinstance(payload, Exception):
            raise payload
        return httpx.Response(status, json=payload)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_flaresolverr_solution_parses_cookies_and_user_agent():
    seen: list[httpx.Request] = []
    client = _flare_client(
        {
            "status": "ok",
            "solution": {
                "url": "https://blocked.test/alice",
                "status": 200,
                "headers": {"Content-Type": "text/html; charset=utf-8"},
                "response": "<html><body>profile page</body></html>",
                "cookies": [
                    {"name": "cf_clearance", "value": "tok123", "domain": ".blocked.test"},
                    {"name": "__ddg1", "value": "x"},
                ],
                "userAgent": "Mozilla/5.0 Solved",
            },
        },
        seen=seen,
    )
    solver = FlareSolverrSolver("http://127.0.0.1:8191", client=client)
    assert solver.endpoint == "http://127.0.0.1:8191/v1"
    solution = asyncio.run(solver.solve("https://blocked.test/alice", timeout=12.0))
    assert solution is not None
    assert solution.provider == "flaresolverr"
    assert solution.requested_url == "https://blocked.test/alice"
    assert solution.status_code == 200
    assert solution.cookies == {"cf_clearance": "tok123", "__ddg1": "x"}
    assert solution.user_agent == "Mozilla/5.0 Solved"
    assert solution.headers["content-type"] == "text/html; charset=utf-8"
    assert solution.has_usable_page() is True
    assert str(seen[0].url) == "http://127.0.0.1:8191/v1"
    assert json.loads(seen[0].content) == {
        "cmd": "request.get",
        "url": "https://blocked.test/alice",
        "maxTimeout": 12000,
    }


def test_flaresolverr_endpoint_normalization_and_env(monkeypatch):
    monkeypatch.delenv("FLARESOLVERR_URL", raising=False)
    assert FlareSolverrSolver().endpoint == "http://127.0.0.1:8191/v1"
    assert FlareSolverrSolver("http://solver:8191/").endpoint == "http://solver:8191/v1"
    assert FlareSolverrSolver("http://solver:8191/v1/").endpoint == "http://solver:8191/v1"
    monkeypatch.setenv("FLARESOLVERR_URL", "http://envsolver:8191")
    assert FlareSolverrSolver().endpoint == "http://envsolver:8191/v1"


def test_flaresolverr_errors_raise_bypass_errors():
    client = _flare_client({"status": "error", "message": "Challenge not solved"})
    solver = FlareSolverrSolver("http://127.0.0.1:8191", client=client)
    with pytest.raises(ChallengeBypassError, match="Challenge not solved"):
        asyncio.run(solver.solve("https://blocked.test/alice"))

    client = _flare_client({"status": "ok", "solution": {}}, status=500)
    solver = FlareSolverrSolver("http://127.0.0.1:8191", client=client)
    with pytest.raises(ChallengeBypassError, match="HTTP 500"):
        asyncio.run(solver.solve("https://blocked.test/alice"))

    client = _flare_client({"status": "ok"})
    solver = FlareSolverrSolver("http://127.0.0.1:8191", client=client)
    with pytest.raises(ChallengeBypassError, match="no solution object"):
        asyncio.run(solver.solve("https://blocked.test/alice"))

    client = _flare_client(httpx.ConnectError("connection refused"))
    solver = FlareSolverrSolver("http://127.0.0.1:8191", client=client)
    with pytest.raises(SolverUnavailable):
        asyncio.run(solver.solve("https://blocked.test/alice"))


def test_solution_page_with_challenge_markers_is_not_usable():
    still_blocked = _solution("https://blocked.test/alice", body="Just a moment...")
    assert still_blocked.has_usable_page() is False
    titled = _solution(
        "https://blocked.test/alice",
        body="<html></html>",
        headers={"content-type": "text/html", "x-solved-title": "Attention Required! | Cloudflare"},
    )
    assert titled.has_usable_page() is False
    blocked_status = _solution("https://blocked.test/alice", status_code=403)
    assert blocked_status.has_usable_page() is False


def test_solution_page_with_vendor_marker_on_normal_page_is_usable():
    page = _solution(
        "https://blocked.test/alice",
        body=(
            "<html><title>alice</title>"
            "<script src='/cdn-cgi/challenge-platform/scripts/jsd/main.js'></script>"
            "</html>" + ("x" * 20_000)
        ),
    )
    assert page.has_usable_page() is True


def test_autosolver_falls_through_unavailable_backend():
    first = _FakeSolver(exc=SolverUnavailable("not running"), name="flaresolverr")
    expected = _solution("https://blocked.test/alice")
    second = _FakeSolver(result=expected, name="playwright")
    solver = AutoSolver([first, second])
    result = asyncio.run(solver.solve("https://blocked.test/alice", timeout=9.0))
    assert result is expected
    assert first.calls == [("https://blocked.test/alice", 9.0)]
    assert second.calls == [("https://blocked.test/alice", 9.0)]


def test_autosolver_reports_all_failures():
    solver = AutoSolver(
        [
            _FakeSolver(exc=SolverUnavailable("down"), name="a"),
            _FakeSolver(exc=ChallengeBypassError("boom"), name="b"),
        ]
    )
    with pytest.raises(ChallengeBypassError, match="down; boom"):
        asyncio.run(solver.solve("https://blocked.test/alice"))


def test_build_challenge_solver_kinds():
    assert build_challenge_solver("off") is None
    assert build_challenge_solver("none") is None
    flare = build_challenge_solver("flaresolverr", "http://127.0.0.1:7000")
    assert isinstance(flare, FlareSolverrSolver)
    assert flare.endpoint == "http://127.0.0.1:7000/v1"
    browser = build_challenge_solver("playwright")
    assert isinstance(browser, PlaywrightSolver)
    auto = build_challenge_solver("auto")
    assert isinstance(auto, AutoSolver)
    assert [s.name for s in auto.solvers] == ["flaresolverr", "curl_cffi", "playwright"]
    with pytest.raises(ValueError, match="Unknown challenge solver"):
        build_challenge_solver("magic")


def test_playwright_solver_reports_missing_dependency(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.async_api", None)
    with pytest.raises(SolverUnavailable, match="playwright: not installed"):
        asyncio.run(PlaywrightSolver().solve("https://blocked.test/alice", timeout=1.0))


def test_engine_uses_solved_page_and_reuses_clearance_for_later_probes():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment")

    def solve(url: str) -> ChallengeSolution:
        return _solution(url, cookies={"cf_clearance": "tok"}, user_agent="SolvedBrowser/1.0")

    solver = _FakeSolver(result=solve)
    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        concurrency=1,
        host_concurrency=1,
        bypass_challenges=True,
        warmup_on_challenge=False,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(1),
        solver=solver,
    )
    results = asyncio.run(engine.scan(["alice", "bob"], [_HostProvider()]))
    assert [r.status for r in results] == [MatchStatus.FOUND, MatchStatus.UNKNOWN]
    assert results[0].profile_url == "https://blocked.test/alice"
    assert solver.calls == [("https://blocked.test/alice", 45.0)]
    assert len(seen) == 2
    # The second probe inherits the clearance cookie and the solved UA.
    assert seen[1].headers.get("user-agent") == "SolvedBrowser/1.0"
    assert "cf_clearance=tok" in seen[1].headers.get("cookie", "")


def test_engine_retries_blocked_probe_with_solver_cookies(monkeypatch):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment")
        return httpx.Response(200, text="profile page")

    async def fast_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("unforgotten.engine.scanner.asyncio.sleep", fast_sleep)

    def solve(url: str) -> ChallengeSolution:
        # Solver cleared the challenge but returned the interstitial body;
        # the scanner should replay the cookie and UA on the retry.
        return _solution(
            url,
            body="Just a moment...",
            status_code=403,
            cookies={"cf_clearance": "tok2"},
            user_agent="SolverUA/9.9",
        )

    solver = _FakeSolver(result=solve)
    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=1,
        concurrency=1,
        bypass_challenges=True,
        warmup_on_challenge=False,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(2),
        solver=solver,
    )
    results = asyncio.run(engine.scan(["alice"], [_HostProvider()]))
    assert results[0].status == MatchStatus.FOUND
    assert len(seen) == 2
    assert seen[1].headers.get("user-agent") == "SolverUA/9.9"
    assert "cf_clearance=tok2" in seen[1].headers.get("cookie", "")
    assert len(solver.calls) == 1


def test_engine_solver_failure_falls_back_to_unknown_block():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment")

    solver = _FakeSolver(exc=SolverUnavailable("no backend"))
    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        concurrency=1,
        bypass_challenges=True,
        warmup_on_challenge=False,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(3),
        solver=solver,
    )
    results = asyncio.run(engine.scan(["alice"], [_HostProvider()]))
    assert results[0].status == MatchStatus.UNKNOWN
    assert results[0].evidence == "just a moment"
    assert len(solver.calls) == 1


def test_engine_solved_probe_does_not_count_as_host_block():
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="Just a moment")

    solver = _FakeSolver(result=lambda url: _solution(url, user_agent="SolvedUA/1.0"))
    options = ScanOptions(
        use_cache=False,
        timeout=5.0,
        retries=0,
        concurrency=1,
        host_concurrency=1,
        host_block_limit=1,
        bypass_challenges=True,
        warmup_on_challenge=False,
        delay_ms=0,
        jitter_ms=0,
    )
    engine = SearchEngine(
        options=options,
        transport=httpx.MockTransport(handler),
        rng=random.Random(4),
        solver=solver,
    )
    providers = [_HostProvider("p1"), _HostProvider("p2")]
    results = asyncio.run(engine.scan(["alice"], providers))
    # First probe was solved via the page, so the block budget stays untouched;
    # the second probe still goes out, hits the block, and trips quarantine.
    assert len(requests) == 2
    assert results[0].status == MatchStatus.FOUND
    assert results[1].status == MatchStatus.UNKNOWN
    assert "quarantined" in (results[1].reason or "")
    assert results[1].evidence == "quarantine:blocked.test"
    assert len(solver.calls) == 1


class _FakeCookies:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    def get_dict(self) -> dict[str, str]:
        return dict(self._values)


class _FakeCurlResponse:
    status_code = 200
    url = "https://blocked.test/alice"
    text = "<html><head><title>Alice</title></head><body>profile</body></html>"
    headers = {"Content-Type": "text/html; charset=utf-8"}
    cookies = _FakeCookies({"cf_clearance": "tok-curl"})


def _install_fake_curl_cffi(monkeypatch, sessions: list) -> None:
    class FakeAsyncSession:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.cookies = _FakeCookies({"cf_clearance": "tok-curl"})
            self.calls: list[tuple[str, dict]] = []
            sessions.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return False

        async def get(self, url: str, **kwargs):
            self.calls.append((url, kwargs))
            return _FakeCurlResponse()

    module = types.ModuleType("curl_cffi.requests")
    module.AsyncSession = FakeAsyncSession  # type: ignore[attr-defined]
    parent = types.ModuleType("curl_cffi")
    parent.requests = module  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "curl_cffi", parent)
    monkeypatch.setitem(sys.modules, "curl_cffi.requests", module)


def test_curl_cffi_solver_reports_missing_dependency(monkeypatch):
    monkeypatch.setitem(sys.modules, "curl_cffi", None)
    monkeypatch.setitem(sys.modules, "curl_cffi.requests", None)
    with pytest.raises(SolverUnavailable, match="curl_cffi: not installed"):
        asyncio.run(CurlCffiSolver().solve("https://blocked.test/alice", timeout=1.0))


def test_curl_cffi_solver_returns_solution_and_forwards_options(monkeypatch):
    sessions: list = []
    _install_fake_curl_cffi(monkeypatch, sessions)
    solver = CurlCffiSolver(proxy="http://proxy.test:8080", verify=False)
    solution = asyncio.run(solver.solve("https://blocked.test/alice", timeout=12.0))
    assert solution is not None
    assert solution.provider == "curl_cffi"
    assert solution.requested_url == "https://blocked.test/alice"
    assert solution.status_code == 200
    assert solution.cookies == {"cf_clearance": "tok-curl"}
    assert solution.user_agent == solver.user_agent
    assert solution.has_usable_page() is True
    assert sessions[0].kwargs == {"proxy": "http://proxy.test:8080", "verify": False}
    request = sessions[0].calls[0][1]
    assert request["impersonate"] == "chrome"
    assert request["headers"]["User-Agent"] == solver.user_agent
    assert request["timeout"] == 12.0
    assert request["allow_redirects"] is True


def test_build_challenge_solver_includes_curl_cffi_kind():
    solver = build_challenge_solver("curl_cffi")
    assert isinstance(solver, CurlCffiSolver)
    auto = build_challenge_solver("auto", proxy="http://proxy.test:8080", verify=False)
    assert isinstance(auto, AutoSolver)
    assert [s.name for s in auto.solvers] == ["flaresolverr", "curl_cffi", "playwright"]
    assert auto.solvers[1].proxy == "http://proxy.test:8080"
    assert auto.solvers[1].verify is False
    assert auto.solvers[2].proxy == "http://proxy.test:8080"


def test_playwright_solver_prefers_explicit_channel(monkeypatch):
    solver = PlaywrightSolver(channel="msedge")
    assert solver._launch_attempts() == [{"channel": "msedge"}]
    monkeypatch.setattr(bypass_module, "_system_browser_candidates", lambda: [])
    attempts = PlaywrightSolver()._launch_attempts()
    assert attempts == [{}, {"channel": "chrome"}, {"channel": "msedge"}]


def test_system_browser_candidates_only_returns_existing_files(monkeypatch):
    root = r"C:\Program Files" if sys.platform == "win32" else "/opt/browsers"
    monkeypatch.setattr(bypass_module.sys, "platform", "win32")
    monkeypatch.setenv("PROGRAMFILES", root)
    monkeypatch.delenv("PROGRAMFILES(X86)", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    expected = bypass_module.os.path.join(root, "Google", "Chrome", "Application", "chrome.exe")
    monkeypatch.setattr(bypass_module.os.path, "isfile", lambda path: path == expected)
    assert bypass_module._system_browser_candidates() == [expected]
