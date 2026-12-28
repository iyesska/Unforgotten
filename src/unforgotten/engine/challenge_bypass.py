"""Anti-bot challenge bypass backends.

A challenge response (Cloudflare interstitial / Turnstile, DDoS-Guard,
DataDome, hCaptcha, generic JS challenge) cannot be cleared by replaying
headers alone because the clearance cookie is minted by JavaScript after the
page loads.  A solver drives a real browser through the page once and hands
the scanner back the two things it needs to look like that browser:

- the clearance cookies (``cf_clearance``, ``__ddg*``, ``datadome``, ...), and
- the exact ``User-Agent`` the cookie is bound to.

Three backends ship:

- ``FlareSolverrSolver`` talks to a running FlareSolverr-compatible HTTP
  service (``FLARESOLVERR_URL`` or ``--challenge-solver-url``).
- ``CurlCffiSolver`` makes a browser-impersonated HTTP request through the
  optional ``curl_cffi`` package (``pip install "unforgotten[tls]"``).  It
  carries a real Chrome TLS/HTTP2 fingerprint, which clears the edge WAFs
  that reject httpx's TLS handshake before the origin ever answers.
- ``PlaywrightSolver`` drives a local Chromium through the optional
  ``playwright`` package (``pip install playwright``).  When Playwright's
  bundled browser is absent it falls back to an installed Chrome/Edge and
  clicks a Cloudflare Turnstile checkbox when one is present.

``AutoSolver`` tries FlareSolverr first, then curl_cffi, then Playwright.
Nothing in this module runs unless a scan enables challenge bypass.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from unforgotten.core.challenge import find_body_challenge_marker
from unforgotten.engine.antibot import is_blocked_status
from unforgotten.engine.stealth import BROWSER_PROFILES

logger = logging.getLogger(__name__)

DEFAULT_FLARESOLVERR_URL = "http://127.0.0.1:8191/v1"
FLARESOLVERR_URL_ENV = "FLARESOLVERR_URL"
_MAX_SOLVER_BODY_CHARS = 4_000_000
_CHROME_USER_AGENT = BROWSER_PROFILES[0].user_agent
_TURNSTILE_HOST = "challenges.cloudflare.com"
_TURNSTILE_CLICK_INTERVAL = 2.5
_STEALTH_INIT_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
if (!window.chrome) { window.chrome = { runtime: {} }; }
"""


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


class CurlCffiSolver:
    """Fetch the page with a browser TLS/HTTP2 fingerprint through curl_cffi."""

    name = "curl_cffi"

    def __init__(
        self,
        *,
        impersonate: str = "chrome",
        user_agent: str | None = None,
        proxy: str | None = None,
        verify: bool = True,
    ) -> None:
        self.impersonate = impersonate
        self.user_agent = user_agent or _CHROME_USER_AGENT
        self.proxy = proxy
        self.verify = verify

    async def solve(self, url: str, *, timeout: float = 45.0) -> ChallengeSolution | None:
        try:
            from curl_cffi.requests import AsyncSession
        except ImportError as exc:
            raise SolverUnavailable(
                'curl_cffi: not installed (`pip install "unforgotten[tls]"`)'
            ) from exc

        session_kwargs: dict[str, Any] = {}
        if self.proxy:
            session_kwargs["proxy"] = self.proxy
        if not self.verify:
            session_kwargs["verify"] = False
        headers = {
            "User-Agent": self.user_agent,
            "Accept-Language": "en-US,en;q=0.9",
        }
        started = time.perf_counter()
        try:
            async with AsyncSession(**session_kwargs) as session:
                response = await asyncio.wait_for(
                    session.get(
                        url,
                        impersonate=self.impersonate,
                        headers=headers,
                        timeout=timeout,
                        allow_redirects=True,
                    ),
                    timeout=timeout + 5.0,
                )
                cookies: dict[str, str] = {}
                for source in (session.cookies, response.cookies):
                    try:
                        for name, value in source.get_dict().items():
                            cookies[str(name)] = str(value)
                    except Exception:  # noqa: BLE001 - cookie read is best effort
                        continue
                body = str(response.text or "")[:_MAX_SOLVER_BODY_CHARS]
                response_headers = {str(k).lower(): str(v) for k, v in response.headers.items()}
                return ChallengeSolution(
                    provider=self.name,
                    requested_url=url,
                    url=str(response.url or url),
                    status_code=int(response.status_code),
                    body=body,
                    headers=response_headers,
                    cookies=cookies,
                    user_agent=self.user_agent,
                    elapsed_ms=int((time.perf_counter() - started) * 1000),
                )
        except asyncio.TimeoutError as exc:
            raise ChallengeBypassError(f"curl_cffi: timed out after {timeout:.0f}s") from exc
        except Exception as exc:  # noqa: BLE001 - transport failures surface as solver errors
            raise ChallengeBypassError(f"curl_cffi: {exc}") from exc


def _system_browser_candidates() -> list[str]:
    """Installed Chrome/Edge binaries Playwright can drive without its own download."""
    candidates: list[str] = []
    if sys.platform == "win32":
        roots = [
            os.environ.get("PROGRAMFILES"),
            os.environ.get("PROGRAMFILES(X86)"),
            os.environ.get("LOCALAPPDATA"),
        ]
        for root in roots:
            if not root:
                continue
            candidates.append(os.path.join(root, "Google", "Chrome", "Application", "chrome.exe"))
            candidates.append(os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"))
    elif sys.platform == "darwin":
        candidates.extend(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
            ]
        )
    else:
        for name in (
            "google-chrome",
            "google-chrome-stable",
            "chromium",
            "chromium-browser",
            "microsoft-edge",
        ):
            for directory in ("/usr/bin", "/usr/local/bin", "/snap/bin"):
                candidates.append(os.path.join(directory, name))
    seen: set[str] = set()
    existing: list[str] = []
    for path in candidates:
        if path in seen or not os.path.isfile(path):
            continue
        seen.add(path)
        existing.append(path)
    return existing


async def _click_turnstile_checkbox(page: Any) -> bool:
    """Click the left-hand checkbox inside a Cloudflare Turnstile iframe."""
    try:
        for frame in page.frames:
            if _TURNSTILE_HOST not in (frame.url or ""):
                continue
            element = await frame.frame_element()
            box = await element.bounding_box()
            if not box:
                continue
            await page.mouse.click(box["x"] + 30, box["y"] + 30)
            return True
    except Exception:  # noqa: BLE001 - missing iframe or detached frame is normal
        return False
    return False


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
        proxy: str | None = None,
    ) -> None:
        self.channel = channel
        self.headless = headless
        self.accept_language = accept_language
        self.poll_interval_ms = poll_interval_ms
        self.proxy = proxy

    def _launch_attempts(self) -> list[dict[str, Any]]:
        if self.channel:
            return [{"channel": self.channel}]
        attempts: list[dict[str, Any]] = [{}]
        attempts.extend({"channel": channel} for channel in ("chrome", "msedge"))
        attempts.extend({"executable_path": path} for path in _system_browser_candidates())
        return attempts

    async def _launch(self, playwright: Any) -> Any:
        errors: list[str] = []
        for extra in self._launch_attempts():
            launch_kwargs: dict[str, Any] = {
                "headless": self.headless,
                "args": ["--disable-blink-features=AutomationControlled"],
                **extra,
            }
            try:
                return await playwright.chromium.launch(**launch_kwargs)
            except Exception as exc:  # noqa: BLE001 - try the next installed browser
                errors.append(str(exc))
        detail = errors[-1] if errors else "no Chromium browser available"
        raise ChallengeBypassError(
            "playwright: could not launch a browser "
            "(`playwright install chromium` or install Chrome/Edge): "
            f"{detail}"
        )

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
                browser = await self._launch(playwright)
                try:
                    context_kwargs: dict[str, Any] = {
                        "viewport": {"width": 1366, "height": 900},
                        "locale": self.accept_language,
                        "extra_http_headers": {
                            "Accept-Language": f"{self.accept_language},en;q=0.9",
                        },
                    }
                    if self.proxy:
                        context_kwargs["proxy"] = {"server": self.proxy}
                    context = await browser.new_context(**context_kwargs)
                    await context.add_init_script(_STEALTH_INIT_SCRIPT)
                    page = await context.new_page()
                    navigation = await page.goto(
                        url, wait_until="domcontentloaded", timeout=int(timeout * 1000)
                    )
                    status_code = navigation.status if navigation is not None else 200
                    initial_url = page.url or url
                    now = time.monotonic()
                    deadline = now + timeout
                    plain_block_deadline: float | None = None
                    last_turnstile_click = 0.0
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
                        now = time.monotonic()
                        if marker is None:
                            # A plain 403 with no challenge markup gets a short grace
                            # window for a JS redirect; only a real marker earns the
                            # full solver timeout.
                            if plain_block_deadline is None:
                                plain_block_deadline = now + min(timeout, 10.0)
                            if now >= plain_block_deadline:
                                break
                        if now - last_turnstile_click >= _TURNSTILE_CLICK_INTERVAL:
                            if await _click_turnstile_checkbox(page):
                                last_turnstile_click = time.monotonic()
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
    kind: str | None = None,
    endpoint: str | None = None,
    *,
    proxy: str | None = None,
    verify: bool = True,
) -> ChallengeSolver | None:
    """Factory for the scan engine. ``off``/``none`` disables bypass."""
    normalized = (kind or "auto").strip().lower()
    if normalized in ("off", "none", "disabled", "false", "0"):
        return None
    if normalized in ("flaresolverr", "flare"):
        return FlareSolverrSolver(endpoint=endpoint)
    if normalized in ("curl_cffi", "curl", "impersonate", "tls"):
        return CurlCffiSolver(proxy=proxy, verify=verify)
    if normalized in ("playwright", "browser", "chromium"):
        return PlaywrightSolver(proxy=proxy)
    if normalized in ("", "auto"):
        return AutoSolver(
            [
                FlareSolverrSolver(endpoint=endpoint),
                CurlCffiSolver(proxy=proxy, verify=verify),
                PlaywrightSolver(proxy=proxy),
            ]
        )
    raise ValueError(
        f"Unknown challenge solver: {kind!r}. "
        "Use auto, flaresolverr, curl_cffi, playwright, or off."
    )


def hostname_of(url: str) -> str | None:
    return urlsplit(url).hostname
