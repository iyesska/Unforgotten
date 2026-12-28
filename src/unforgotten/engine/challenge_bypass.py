"""Anti-bot challenge bypass backends.

A challenge response (Cloudflare interstitial / Turnstile, DDoS-Guard,
DataDome, hCaptcha, generic JS challenge) cannot be cleared by replaying
headers alone because the clearance cookie is minted by JavaScript after the
page loads.  A solver drives a real browser through the page once and hands
the scanner back the two things it needs to look like that browser:

- the clearance cookies (``cf_clearance``, ``__ddg*``, ``datadome``, ...), and
- the exact ``User-Agent`` the cookie is bound to.

Two backends ship:

- ``FlareSolverrSolver`` talks to a running FlareSolverr-compatible HTTP
  service (``FLARESOLVERR_URL`` or ``--challenge-solver-url``).
- ``PlaywrightSolver`` drives a local Chromium through the optional
  ``playwright`` package (``pip install playwright`` + ``playwright install
  chromium``).

``AutoSolver`` tries FlareSolverr first and falls back to Playwright.  Nothing
in this module runs unless a scan enables challenge bypass.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from unforgotten.core.challenge import find_body_challenge_marker
from unforgotten.engine.antibot import is_blocked_status

logger = logging.getLogger(__name__)

DEFAULT_FLARESOLVERR_URL = "http://127.0.0.1:8191/v1"
FLARESOLVERR_URL_ENV = "FLARESOLVERR_URL"
_MAX_SOLVER_BODY_CHARS = 4_000_000


class ChallengeBypassError(RuntimeError):
    """The solver could not produce a usable clearance."""


class SolverUnavailable(ChallengeBypassError):
    """The solver backend is not installed or not running."""


@dataclass(slots=True)
class ChallengeSolution:
    """What a solver returns: clearance cookies, browser identity and the page."""

    provider: str
    requested_url: str
    url: str
    status_code: int
    body: str
    headers: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, str] = field(default_factory=dict)
    user_agent: str | None = None
    elapsed_ms: int = 0

    def has_usable_page(self) -> bool:
        """True when the solved page itself is a clean, non-blocked response."""
        if self.status_code <= 0 or is_blocked_status(self.status_code):
            return False
        title = self.headers.get("x-solved-title")
        return (
            find_body_challenge_marker(self.body, status_code=self.status_code, title=title) is None
        )


class ChallengeSolver(Protocol):
    name: str

    async def solve(self, url: str, *, timeout: float = 45.0) -> ChallengeSolution | None:
        """Return a solved challenge for ``url`` or None."""


def _normalize_flaresolverr_url(endpoint: str | None) -> str:
    raw = (endpoint or os.environ.get(FLARESOLVERR_URL_ENV) or DEFAULT_FLARESOLVERR_URL).strip()
    if not raw:
        raw = DEFAULT_FLARESOLVERR_URL
    trimmed = raw.rstrip("/")
    if not trimmed.endswith("/v1"):
        trimmed = f"{trimmed}/v1"
    return trimmed


def _parse_solution(
    payload: Mapping[str, Any], *, requested_url: str, elapsed_ms: int, provider: str
) -> ChallengeSolution:
    status = str(payload.get("status", "")).lower()
    if status != "ok":
        message = str(payload.get("message") or payload.get("error") or "unknown solver error")
        raise ChallengeBypassError(f"{provider}: {message}")
    raw = payload.get("solution")
    if not isinstance(raw, Mapping):
        raise ChallengeBypassError(f"{provider}: response has no solution object")

    cookies: dict[str, str] = {}
    raw_cookies = raw.get("cookies")
    if isinstance(raw_cookies, list):
        for cookie in raw_cookies:
            if not isinstance(cookie, Mapping):
                continue
            name = cookie.get("name")
            if name is not None and "value" in cookie:
                cookies[str(name)] = str(cookie["value"])

    headers: dict[str, str] = {}
    raw_headers = raw.get("headers")
    if isinstance(raw_headers, Mapping):
        headers = {str(k).lower(): str(v) for k, v in raw_headers.items()}

    try:
        status_code = int(raw.get("status") or 0)
    except (TypeError, ValueError):
        status_code = 0
    if status_code <= 0:
        status_code = 200

    body = raw.get("response")
    body_text = str(body)[:_MAX_SOLVER_BODY_CHARS] if body is not None else ""
    if raw.get("title"):
        headers.setdefault("x-solved-title", str(raw["title"]))
    user_agent = raw.get("userAgent")
    return ChallengeSolution(
        provider=provider,
        requested_url=requested_url,
        url=str(raw.get("url") or requested_url),
        status_code=status_code,
        body=body_text,
        headers=headers,
        cookies=cookies,
        user_agent=str(user_agent) if user_agent else None,
        elapsed_ms=elapsed_ms,
    )


class FlareSolverrSolver:
    """Solve a challenge through a running FlareSolverr-compatible service."""

    name = "flaresolverr"

    def __init__(
        self,
        endpoint: str | None = None,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.endpoint = _normalize_flaresolverr_url(endpoint)
        self._client = client

    async def solve(self, url: str, *, timeout: float = 45.0) -> ChallengeSolution | None:
        payload = {
            "cmd": "request.get",
            "url": url,
            "maxTimeout": max(1_000, int(timeout * 1000)),
        }
        started = time.perf_counter()

        async def _post(active: httpx.AsyncClient) -> httpx.Response:
            return await active.post(self.endpoint, json=payload, timeout=timeout + 10.0)

        try:
            if self._client is not None:
                response = await _post(self._client)
            else:
                async with httpx.AsyncClient() as client:
                    response = await _post(client)
        except httpx.TimeoutException as exc:
            raise ChallengeBypassError(
                f"flaresolverr: timed out after {timeout:.0f}s at {self.endpoint}"
            ) from exc
        except httpx.HTTPError as exc:
            raise SolverUnavailable(f"flaresolverr: cannot reach {self.endpoint} ({exc})") from exc

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            raise ChallengeBypassError(
                f"flaresolverr: HTTP {response.status_code} from {self.endpoint}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise ChallengeBypassError("flaresolverr: response is not JSON") from exc
        if not isinstance(data, Mapping):
            raise ChallengeBypassError("flaresolverr: response is not a JSON object")
        return _parse_solution(data, requested_url=url, elapsed_ms=elapsed_ms, provider=self.name)


class PlaywrightSolver:
    """Drive a local headless Chromium through the challenge via Playwright."""

    name = "playwright"

    def __init__(
        self,
        *,
        channel: str | None = None,
        headless: bool = True,
        accept_language: str = "en-US",
        poll_interval_ms: int = 500,
    ) -> None:
        self.channel = channel
        self.headless = headless
        self.accept_language = accept_language
        self.poll_interval_ms = poll_interval_ms

    async def solve(self, url: str, *, timeout: float = 45.0) -> ChallengeSolution | None:
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise SolverUnavailable(
                "playwright: not installed (`pip install playwright` then "
                "`playwright install chromium`)"
            ) from exc

        started = time.perf_counter()
        try:
            async with async_playwright() as playwright:
                launch_kwargs: dict[str, Any] = {
                    "headless": self.headless,
                    "args": ["--disable-blink-features=AutomationControlled"],
                }
                if self.channel:
                    launch_kwargs["channel"] = self.channel
                browser = await playwright.chromium.launch(**launch_kwargs)
                try:
                    context = await browser.new_context(
                        viewport={"width": 1366, "height": 900},
                        locale=self.accept_language,
                    )
                    page = await context.new_page()
                    navigation = await page.goto(
                        url, wait_until="domcontentloaded", timeout=int(timeout * 1000)
                    )
                    status_code = navigation.status if navigation is not None else 200
                    initial_url = page.url or url
                    deadline = time.monotonic() + timeout
                    marker: str | None = None
                    body = ""
                    title = ""
                    while True:
                        try:
                            body = await page.content()
                            title = await page.title()
                        except Exception:  # noqa: BLE001 - page may be mid-navigation
                            pass
                        marker = find_body_challenge_marker(
                            body, status_code=status_code, title=title
                        )
                        navigated_away = page.url and page.url != initial_url
                        if marker is None and (
                            status_code not in (403, 429, 503) or navigated_away
                        ):
                            break
                        remaining_ms = int((deadline - time.monotonic()) * 1000)
                        if remaining_ms <= 0:
                            break
                        try:
                            await page.wait_for_load_state(
                                "networkidle", timeout=min(1_500, remaining_ms)
                            )
                        except Exception:  # noqa: BLE001 - slow pages keep the poll loop going
                            await page.wait_for_timeout(min(self.poll_interval_ms, remaining_ms))

                    if (
                        marker is None
                        and status_code in (403, 429, 503)
                        and page.url != initial_url
                    ):
                        # The interstitial navigated on to the real page; the
                        # original response status belongs to the challenge.
                        status_code = 200

                    cookies: dict[str, str] = {}
                    try:
                        for cookie in await context.cookies():
                            name = cookie.get("name")
                            if name is not None and "value" in cookie:
                                cookies[str(name)] = str(cookie["value"])
                    except Exception:  # noqa: BLE001 - cookie read is best effort
                        pass

                    user_agent: str | None = None
                    try:
                        evaluated = await page.evaluate("navigator.userAgent")
                        if evaluated:
                            user_agent = str(evaluated)
                    except Exception:  # noqa: BLE001 - UA read is best effort
                        pass

                    headers: dict[str, str] = {}
                    if navigation is not None:
                        try:
                            raw_headers = await navigation.all_headers()
                            headers = {str(k).lower(): str(v) for k, v in raw_headers.items()}
                        except Exception:  # noqa: BLE001 - headers are optional
                            headers = {}
                    if title:
                        headers.setdefault("x-solved-title", title)
                    return ChallengeSolution(
                        provider=self.name,
                        requested_url=url,
                        url=page.url or url,
                        status_code=status_code,
                        body=body[:_MAX_SOLVER_BODY_CHARS],
                        headers=headers,
                        cookies=cookies,
                        user_agent=user_agent,
                        elapsed_ms=int((time.perf_counter() - started) * 1000),
                    )
                finally:
                    await browser.close()
        except ChallengeBypassError:
            raise
        except Exception as exc:  # noqa: BLE001 - browser failures surface as solver errors
            raise ChallengeBypassError(f"playwright: {exc}") from exc


class AutoSolver:
    """Try each configured backend in order; first solution wins."""

    name = "auto"

    def __init__(self, solvers: Sequence[ChallengeSolver]) -> None:
        self.solvers = tuple(solvers)

    async def solve(self, url: str, *, timeout: float = 45.0) -> ChallengeSolution | None:
        errors: list[str] = []
        for solver in self.solvers:
            try:
                solution = await solver.solve(url, timeout=timeout)
            except ChallengeBypassError as exc:
                logger.debug("challenge solver %s failed: %s", solver.name, exc)
                errors.append(str(exc))
                continue
            except Exception as exc:  # noqa: BLE001 - one backend must not sink the chain
                logger.debug("challenge solver %s crashed: %s", solver.name, exc, exc_info=True)
                errors.append(f"{solver.name}: {exc}")
                continue
            if solution is not None:
                return solution
            errors.append(f"{solver.name}: no solution returned")
        if errors:
            raise ChallengeBypassError("; ".join(errors))
        return None


def build_challenge_solver(
    kind: str | None = None, endpoint: str | None = None
) -> ChallengeSolver | None:
    """Factory for the scan engine. ``off``/``none`` disables bypass."""
    normalized = (kind or "auto").strip().lower()
    if normalized in ("off", "none", "disabled", "false", "0"):
        return None
    if normalized in ("flaresolverr", "flare"):
        return FlareSolverrSolver(endpoint=endpoint)
    if normalized in ("playwright", "browser", "chromium"):
        return PlaywrightSolver()
    if normalized in ("", "auto"):
        return AutoSolver([FlareSolverrSolver(endpoint=endpoint), PlaywrightSolver()])
    raise ValueError(
        f"Unknown challenge solver: {kind!r}. Use auto, flaresolverr, playwright, or off."
    )


def hostname_of(url: str) -> str | None:
    return urlsplit(url).hostname
