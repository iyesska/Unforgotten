from __future__ import annotations

import asyncio
import importlib.util
import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from unforgotten.config.settings import ScanDefaults
from unforgotten.core.contracts import Provider
from unforgotten.core.models import (
    Confidence,
    MatchStatus,
    ProbeOutcome,
    ProbeRequest,
    ScanResult,
)
from unforgotten.engine.antibot import (
    detect_block_redirect,
    detect_challenge,
    detect_not_found_redirect,
    detect_off_profile_redirect,
    host_key_for,
    is_blocked_status,
    is_retryable_status,
    warmup_url_for,
)
from unforgotten.engine.challenge_bypass import (
    ChallengeSolution,
    ChallengeSolver,
    build_challenge_solver,
    hostname_of,
)
from unforgotten.engine.stealth import (
    BROWSER_ACCEPT,
    BROWSER_PROFILES,
    BrowserIdentity,
    BrowserProfile,
    align_client_hints,
    delay_seconds,
    human_pace_seconds,
    new_identity,
    randomize_request_headers,
)
from unforgotten.storage.cache import CacheStore
from unforgotten.utils.logging import get_logger
from unforgotten.version import __version__

logger = get_logger(__name__)

ProgressCallback = Callable[[int, int, ScanResult], None]
DEFAULT_USER_AGENT = f"Unforgotten/{__version__} (+https://github.com/iyesska/Unforgotten)"
MAX_RETRY_WAIT_SECONDS = 5.0
PER_HOST_CONCURRENCY = 2
MAX_FALLBACK_REQUESTS = 3
_CLIENT_HINT_KEYS = ("sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform")


def retry_delay_seconds(response: httpx.Response | None, attempt: int) -> float:
    """Bounded wait before the next retry, honoring numeric or HTTP-date Retry-After."""
    if response is not None:
        retry_after = response.headers.get("retry-after")
        if retry_after is not None:
            raw = retry_after.strip()
            try:
                requested = float(raw)
            except ValueError:
                requested = None
            if requested is not None and requested >= 0:
                return min(requested, MAX_RETRY_WAIT_SECONDS)
            if requested is None:
                try:
                    when = parsedate_to_datetime(raw)
                except (TypeError, ValueError, IndexError):
                    when = None
                if when is not None:
                    if when.tzinfo is None:
                        when = when.replace(tzinfo=timezone.utc)
                    wait = (when - datetime.now(timezone.utc)).total_seconds()
                    return max(0.0, min(wait, MAX_RETRY_WAIT_SECONDS))
    return min(0.4 * attempt, 1.2)


def _http2_available() -> bool:
    return importlib.util.find_spec("h2") is not None


def _is_mobile_user_agent(user_agent: str) -> bool:
    lowered = user_agent.lower()
    return any(token in lowered for token in ("android", "iphone", "ipad", "ipod", "mobile"))


def _platform_from_user_agent(user_agent: str) -> str:
    lowered = user_agent.lower()
    if "android" in lowered:
        return "Android"
    if any(token in lowered for token in ("iphone", "ipad", "ipod")):
        return "iOS"
    if "macintosh" in lowered or "mac os" in lowered:
        return "macOS"
    if "linux" in lowered and "android" not in lowered:
        return "Linux"
    return "Windows"


@dataclass(slots=True)
class ScanOptions:
    timeout: float = 10.0
    concurrency: int = 64
    retries: int = 1
    verify_tls: bool = True
    follow_redirects: bool = True
    include_nsfw: bool = False
    use_cache: bool = True
    cache_ttl_seconds: int = 900
    proxy: str | None = None
    user_agent: str = DEFAULT_USER_AGENT
    stealth: bool = False
    delay_ms: int = 0
    jitter_ms: int = 0
    human_pacing: bool = False
    host_concurrency: int = PER_HOST_CONCURRENCY
    host_block_limit: int = 0
    warmup_on_challenge: bool = True
    bypass_challenges: bool = False
    challenge_solver: str = "auto"
    challenge_solver_url: str | None = None
    challenge_timeout: float = 45.0

    @classmethod
    def from_defaults(cls, defaults: ScanDefaults) -> ScanOptions:
        return cls(
            timeout=defaults.timeout,
            concurrency=max(1, int(getattr(defaults, "concurrency", 64) or 1)),
            retries=defaults.retries,
            verify_tls=defaults.verify_tls,
            follow_redirects=defaults.follow_redirects,
            include_nsfw=defaults.include_nsfw,
            proxy=getattr(defaults, "proxy", None),
            user_agent=getattr(defaults, "user_agent", DEFAULT_USER_AGENT),
            stealth=getattr(defaults, "stealth", False),
            delay_ms=getattr(defaults, "delay_ms", 0),
            jitter_ms=getattr(defaults, "jitter_ms", 0),
            human_pacing=getattr(defaults, "human_pacing", False),
            host_concurrency=max(
                1, int(getattr(defaults, "host_concurrency", PER_HOST_CONCURRENCY) or 1)
            ),
            host_block_limit=max(0, int(getattr(defaults, "host_block_limit", 0) or 0)),
            warmup_on_challenge=getattr(defaults, "warmup_on_challenge", True),
            bypass_challenges=bool(getattr(defaults, "bypass_challenges", False)),
            challenge_solver=str(getattr(defaults, "challenge_solver", "auto") or "auto"),
            challenge_solver_url=getattr(defaults, "challenge_solver_url", None),
            challenge_timeout=max(1.0, float(getattr(defaults, "challenge_timeout", 45.0) or 45.0)),
        )


@dataclass(slots=True)
class _ScanContext:
    client: httpx.AsyncClient
    semaphore: asyncio.Semaphore
    host_semaphores: dict[str, asyncio.Semaphore] = field(default_factory=dict)
    host_cooldowns: dict[str, float] = field(default_factory=dict)
    warmed_hosts: set[str] = field(default_factory=set)
    # Host -> homepage URL fetched during warmup, reused as Referer on the retry.
    warmed_referers: dict[str, str] = field(default_factory=dict)
    # One pinned browser identity per host; rotating UA per request to the same
    # host is itself a fingerprint, so identities only change on a block/retry.
    host_identities: dict[str, BrowserIdentity] = field(default_factory=dict)
    host_blocks: dict[str, int] = field(default_factory=dict)
    quarantined_hosts: set[str] = field(default_factory=set)
    # Host -> last solved challenge (cookies already applied to the shared client).
    host_clearances: dict[str, ChallengeSolution] = field(default_factory=dict)
    host_solver_locks: dict[str, asyncio.Lock] = field(default_factory=dict)
    solver_attempted_hosts: set[str] = field(default_factory=set)


class SearchEngine:
    """Async engine that probes providers for usernames."""

    def __init__(
        self,
        *,
        options: ScanOptions | None = None,
        cache: CacheStore | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        rng: random.Random | None = None,
        solver: ChallengeSolver | None = None,
    ) -> None:
        self.options = options or ScanOptions()
        self.cache = cache
        self.transport = transport
        self._rng = rng or random.Random()
        self._solver = solver
        if self._solver is None and self.options.bypass_challenges:
            self._solver = build_challenge_solver(
                self.options.challenge_solver,
                self.options.challenge_solver_url,
                proxy=self.options.proxy,
                verify=self.options.verify_tls,
            )

    async def scan(
        self,
        usernames: list[str],
        providers: list[Provider],
        *,
        progress_callback: ProgressCallback | None = None,
    ) -> list[ScanResult]:
        limits = httpx.Limits(
            max_connections=max(1, self.options.concurrency),
            max_keepalive_connections=max(1, min(self.options.concurrency, 64)),
        )
        timeout = httpx.Timeout(self.options.timeout)
        semaphore = asyncio.Semaphore(max(1, self.options.concurrency))
        total = max(1, len(usernames) * len(providers))
        completed = 0
        results: list[ScanResult] = []

        client_kwargs: dict[str, Any] = {
            "timeout": timeout,
            "limits": limits,
            "follow_redirects": self.options.follow_redirects,
            "verify": self.options.verify_tls,
            # HTTP/2 when the optional h2 package is installed; MockTransport
            # tests stay on HTTP/1.1.
            "http2": self.transport is None and _http2_available(),
        }
        if self.options.proxy:
            client_kwargs["proxy"] = self.options.proxy
        if self.transport is not None:
            client_kwargs["transport"] = self.transport

        async with httpx.AsyncClient(**client_kwargs) as client:
            context = _ScanContext(client=client, semaphore=semaphore)
            scheduled = [(username, provider) for username in usernames for provider in providers]
            if self.options.stealth:
                # Randomize request order so scan timing does not fingerprint the catalog order.
                self._rng.shuffle(scheduled)
            tasks = [
                asyncio.create_task(self._scan_one(context, provider, username))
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
        context: _ScanContext,
        provider: Provider,
        username: str,
    ) -> ScanResult:
        # The concurrency slot is taken per HTTP request inside _scan_one_unlocked,
        # so pacing sleeps, retry backoffs and cooldown waits do not hog slots.
        return await self._scan_one_unlocked(context, provider, username)

    def _host_semaphore(self, context: _ScanContext, host: str) -> asyncio.Semaphore:
        semaphore = context.host_semaphores.get(host)
        if semaphore is None:
            limit = max(1, int(self.options.host_concurrency or PER_HOST_CONCURRENCY))
            semaphore = asyncio.Semaphore(limit)
            context.host_semaphores[host] = semaphore
        return semaphore

    async def _respect_cooldown(self, context: _ScanContext, host: str) -> None:
        deadline = context.host_cooldowns.get(host)
        if deadline is None:
            return
        remaining = deadline - time.monotonic()
        if remaining > 0:
            await asyncio.sleep(min(remaining, MAX_RETRY_WAIT_SECONDS))

    async def _warmup_host(self, context: _ScanContext, request_url: str) -> None:
        """Prime edge cookies with one same-origin root fetch before a retry."""
        if not self.options.warmup_on_challenge:
            return
        warmup = warmup_url_for(request_url)
        host = host_key_for(request_url)
        if not warmup or host in context.warmed_hosts:
            return
        context.warmed_hosts.add(host)
        identity = self._identity_for_host(context, host)
        headers = randomize_request_headers(
            {"Accept": BROWSER_ACCEPT},
            self._rng,
            profile=identity.profile,
            accept_language=identity.accept_language,
        )
        explicit_ua = self.options.user_agent
        if explicit_ua and explicit_ua != DEFAULT_USER_AGENT:
            headers["User-Agent"] = explicit_ua
            for key in _CLIENT_HINT_KEYS:
                headers.pop(key, None)
        self._apply_clearance_user_agent(context, host, headers)
        try:
            async with self._host_semaphore(context, host):
                async with context.semaphore:
                    await context.client.get(
                        warmup,
                        headers=headers,
                        timeout=min(self.options.timeout, 5.0),
                        follow_redirects=True,
                    )
            context.warmed_referers[host] = warmup
        except Exception:  # noqa: BLE001 - warmup failure must not abort the probe
            logger.debug("warmup request failed for %s", warmup, exc_info=True)

    def _identity_for_host(self, context: _ScanContext, host: str) -> BrowserIdentity:
        identity = context.host_identities.get(host)
        if identity is None:
            identity = new_identity(self._rng)
            context.host_identities[host] = identity
        return identity

    def _rotate_host_identity(
        self, context: _ScanContext, host: str, previous_user_agent: str | None
    ) -> BrowserIdentity:
        identity = new_identity(self._rng, exclude_user_agent=previous_user_agent)
        context.host_identities[host] = identity
        return identity

    def _note_host_block(self, context: _ScanContext, host: str) -> bool:
        """Count a real anti-bot block. Returns True when the host is now quarantined."""
        limit = int(self.options.host_block_limit or 0)
        if limit <= 0:
            return False
        count = context.host_blocks.get(host, 0) + 1
        context.host_blocks[host] = count
        if count >= limit:
            if host not in context.quarantined_hosts:
                logger.debug("host %s quarantined after %d anti-bot blocks", host, count)
            context.quarantined_hosts.add(host)
            return True
        return False

    def _apply_clearance_user_agent(
        self, context: _ScanContext, host: str, headers: dict[str, str]
    ) -> None:
        """Keep the UA bound to the clearance cookie unless --user-agent pinned one."""
        clearance = context.host_clearances.get(host)
        if clearance is None or not clearance.user_agent:
            return
        explicit_ua = self.options.user_agent
        if explicit_ua and explicit_ua != DEFAULT_USER_AGENT:
            return
        headers["User-Agent"] = clearance.user_agent
        for key in _CLIENT_HINT_KEYS:
            headers.pop(key, None)

    def _apply_solution(
        self, context: _ScanContext, request_url: str, solution: ChallengeSolution
    ) -> None:
        """Replay clearance cookies on the shared client and pin the solver's UA."""
        hostname = hostname_of(request_url)
        if hostname:
            for name, value in solution.cookies.items():
                context.client.cookies.set(name, value, domain=hostname, path="/")
        host = host_key_for(request_url)
        if host in context.host_clearances:
            return
        context.host_clearances[host] = solution
        if not solution.user_agent:
            return
        existing = self._identity_for_host(context, host)
        known = next((p for p in BROWSER_PROFILES if p.user_agent == solution.user_agent), None)
        profile = known or BrowserProfile(
            user_agent=solution.user_agent,
            platform=_platform_from_user_agent(solution.user_agent),
            mobile=_is_mobile_user_agent(solution.user_agent),
        )
        context.host_identities[host] = BrowserIdentity(
            profile=profile, accept_language=existing.accept_language
        )

    async def _try_bypass(
        self, context: _ScanContext, host: str, request: ProbeRequest
    ) -> ChallengeSolution | None:
        """Spend at most one solver call per host; concurrent probes wait on the lock."""
        if self._solver is None or host in context.solver_attempted_hosts:
            return None
        lock = context.host_solver_locks.get(host)
        if lock is None:
            lock = asyncio.Lock()
            context.host_solver_locks[host] = lock
        async with lock:
            if host in context.solver_attempted_hosts:
                return None
            context.solver_attempted_hosts.add(host)
            try:
                solution = await self._solver.solve(
                    str(request.url), timeout=self.options.challenge_timeout
                )
            except Exception as exc:  # noqa: BLE001 - solver failure falls back to normal handling
                logger.debug("challenge solver failed for %s: %s", host, exc)
                return None
            if solution is None:
                return None
            self._apply_solution(context, str(request.url), solution)
            logger.debug(
                "challenge solved for %s via %s (%d cookies)",
                host,
                solution.provider,
                len(solution.cookies),
            )
            return solution

    @staticmethod
    def _solution_answers(solution: ChallengeSolution, request: ProbeRequest) -> bool:
        if request.method.upper() != "GET":
            return False
        if solution.requested_url != str(request.url):
            return False
        return solution.has_usable_page()

    @staticmethod
    def _response_from_solution(
        request: ProbeRequest, solution: ChallengeSolution
    ) -> httpx.Response:
        skipped = {
            "content-encoding",
            "content-length",
            "transfer-encoding",
            "connection",
            "keep-alive",
            "x-solved-title",
        }
        headers = {k: v for k, v in solution.headers.items() if k.lower() not in skipped}
        if not any(k.lower() == "content-type" for k in headers):
            headers["content-type"] = "text/html; charset=utf-8"
        content = (
            b""
            if solution.status_code in (204, 304)
            else solution.body.encode("utf-8", errors="replace")
        )
        return httpx.Response(
            status_code=solution.status_code,
            headers=headers,
            content=content,
            request=httpx.Request(request.method.upper(), solution.url or str(request.url)),
        )

    def _build_headers(
        self,
        request: ProbeRequest,
        *,
        attempt: int,
        previous_profile_ua: str | None,
        context: _ScanContext | None = None,
        host: str | None = None,
        site_url: str | None = None,
        referer: str | None = None,
    ) -> dict[str, str]:
        base = dict(request.headers)
        provider_ua = base.get("User-Agent")
        use_browser_profile = self.options.stealth or attempt > 1
        if use_browser_profile:
            if context is not None and host is not None:
                identity = self._identity_for_host(context, host)
                if (
                    attempt > 1
                    and previous_profile_ua
                    and identity.profile.user_agent == previous_profile_ua
                    and host not in context.host_clearances
                ):
                    # The pinned persona just got blocked; rotate it for the host so
                    # later probes on the same host inherit the new identity too.
                    identity = self._rotate_host_identity(context, host, previous_profile_ua)
            else:
                identity = new_identity(self._rng, exclude_user_agent=previous_profile_ua)
            headers = randomize_request_headers(
                base,
                self._rng,
                profile=identity.profile,
                accept_language=identity.accept_language,
                url=str(request.url),
                site_url=site_url,
                referer=referer,
            )
        else:
            headers = base

        explicit_ua = self.options.user_agent
        if explicit_ua and explicit_ua != DEFAULT_USER_AGENT:
            headers["User-Agent"] = explicit_ua
            for key in _CLIENT_HINT_KEYS:
                headers.pop(key, None)
        elif provider_ua and provider_ua != DEFAULT_USER_AGENT:
            # Provider-specific browser UAs (edge-filtered sites) stay intact,
            # with Client Hints realigned to that UA instead of the pinned profile.
            headers["User-Agent"] = provider_ua
            if use_browser_profile:
                align_client_hints(headers, provider_ua)
        elif use_browser_profile:
            pass
        else:
            # Plain mode: apply the project/custom UA the same way as before.
            headers["User-Agent"] = explicit_ua or DEFAULT_USER_AGENT
        if context is not None and host is not None:
            self._apply_clearance_user_agent(context, host, headers)
        return headers

    def _fallback_requests(
        self, provider: Provider, username: str, primary: ProbeRequest
    ) -> list[ProbeRequest]:
        builder = getattr(provider, "build_fallback_requests", None)
        if builder is None:
            return []
        try:
            extras = list(builder(username) or [])
        except Exception as exc:  # noqa: BLE001 - provider isolation
            logger.debug(
                "provider build_fallback_requests failed for %s: %s",
                provider.metadata.id,
                exc,
            )
            return []
        seen = {(primary.method.upper(), str(primary.url))}
        unique: list[ProbeRequest] = []
        for extra in extras:
            key = (extra.method.upper(), str(extra.url))
            if key in seen:
                continue
            seen.add(key)
            unique.append(extra)
            if len(unique) >= MAX_FALLBACK_REQUESTS:
                break
        return unique

    async def _scan_one_unlocked(
        self,
        context: _ScanContext,
        provider: Provider,
        username: str,
    ) -> ScanResult:
        meta = provider.metadata
        normalized = provider.normalize_username(username)
        cache_key = f"{meta.id}:{meta.method.value}:{normalized.lower()}"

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

        requests = [request, *self._fallback_requests(provider, normalized, request)]
        primary_host = host_key_for(str(request.url))
        site_url = getattr(meta, "site_url", None)
        start = time.perf_counter()
        attempts = max(1, self.options.retries + 1)
        last_error: str | None = None
        response: httpx.Response | None = None
        chosen_request = request
        body = ""
        request_blocked = False
        quarantined = False
        quarantine_host: str | None = None

        for request_index, current_request in enumerate(requests):
            host = host_key_for(str(current_request.url))
            if host in context.quarantined_hosts:
                quarantined = True
                quarantine_host = host
                response = None
                request_blocked = True
                break
            previous_profile_ua: str | None = None
            response = None
            request_blocked = False
            host_just_quarantined = False

            for attempt in range(1, attempts + 1):
                if host in context.quarantined_hosts:
                    quarantined = True
                    quarantine_host = host
                    request_blocked = True
                    break
                request_headers = self._build_headers(
                    current_request,
                    attempt=attempt,
                    previous_profile_ua=previous_profile_ua,
                    context=context,
                    host=host,
                    site_url=site_url,
                    referer=context.warmed_referers.get(host),
                )
                previous_profile_ua = request_headers.get("User-Agent")
                if self.options.human_pacing:
                    pace = human_pace_seconds(
                        self.options.delay_ms, self.options.jitter_ms, self._rng
                    )
                else:
                    pace = delay_seconds(self.options.delay_ms, self.options.jitter_ms, self._rng)
                if pace > 0:
                    await asyncio.sleep(pace)
                await self._respect_cooldown(context, host)

                try:
                    async with self._host_semaphore(context, host):
                        if host in context.quarantined_hosts:
                            quarantined = True
                            quarantine_host = host
                            request_blocked = True
                            break
                        async with context.semaphore:
                            if host in context.quarantined_hosts:
                                quarantined = True
                                quarantine_host = host
                                request_blocked = True
                                break
                            response = await context.client.request(
                                current_request.method.upper(),
                                current_request.url,
                                headers=request_headers,
                                # Empty dict params would strip a query string already in the URL.
                                params=dict(current_request.params) or None,
                                json=current_request.json_body,
                                data=current_request.data,
                                follow_redirects=(
                                    current_request.allow_redirects
                                    and self.options.follow_redirects
                                ),
                            )
                    body = response.text or ""
                    last_error = None
                    marker = detect_challenge(response.status_code, dict(response.headers), body)
                    if is_retryable_status(response.status_code) or marker is not None:
                        request_blocked = True
                        last_error = f"HTTP {response.status_code}" + (
                            f" ({marker})" if marker else ""
                        )
                        if is_blocked_status(response.status_code) or marker:
                            cooldown = retry_delay_seconds(response, attempt)
                            context.host_cooldowns[host] = max(
                                context.host_cooldowns.get(host, 0.0),
                                time.monotonic() + cooldown,
                            )
                            # A configured solver gets one shot per host: clearance
                            # cookies + matching UA land on the shared client, and a
                            # clean solved page for this exact URL is evaluated directly.
                            solution = await self._try_bypass(context, host, current_request)
                            if solution is not None and self._solution_answers(
                                solution, current_request
                            ):
                                response = self._response_from_solution(current_request, solution)
                                body = response.text or ""
                                request_blocked = False
                                last_error = None
                                break
                            if self._note_host_block(context, host):
                                quarantined = True
                                quarantine_host = host
                                host_just_quarantined = True
                                break
                    else:
                        request_blocked = False
                        break
                except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPError) as exc:
                    last_error = str(exc)
                    response = None
                    request_blocked = True
                except Exception as exc:  # noqa: BLE001 - network isolation
                    last_error = str(exc)
                    response = None
                    request_blocked = True

                if attempt < attempts:
                    if response is not None and (
                        is_blocked_status(response.status_code)
                        or detect_challenge(response.status_code, dict(response.headers), body)
                        is not None
                    ):
                        await self._warmup_host(context, str(current_request.url))
                    await asyncio.sleep(retry_delay_seconds(response, attempt))

            chosen_request = current_request
            if not request_blocked:
                break
            if request_index < len(requests) - 1:
                # Primary endpoint blocked/rate-limited: try the provider's fallback.
                next_host = host_key_for(str(requests[request_index + 1].url))
                if next_host in context.quarantined_hosts:
                    quarantined = True
                    quarantine_host = next_host
                    break
                if response is not None and not host_just_quarantined:
                    await self._warmup_host(context, str(current_request.url))
                # A fallback on another host gets its own identity/cooldown; do not
                # let the previous host's quarantine decide the final outcome.
                quarantined = False
                quarantine_host = None
                continue
            break

        elapsed_ms = int((time.perf_counter() - start) * 1000)

        if quarantined:
            # Stop spending requests on a host that is already blocking us; the
            # remaining probes resolve as unknown evidence instead of errors.
            outcome = ProbeOutcome(
                status=MatchStatus.UNKNOWN,
                confidence=Confidence.LOW,
                profile_url=None,
                reason="Skipped: host quarantined after repeated anti-bot blocks.",
                evidence=f"quarantine:{quarantine_host or primary_host}",
            )
            return self._result_from_outcome(
                provider, username, outcome, http_status=None, elapsed_ms=elapsed_ms
            )

        if response is None:
            outcome = ProbeOutcome(
                status=MatchStatus.ERROR,
                confidence=Confidence.NONE,
                profile_url=None,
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

        json_body: Any | None = None
        content_type = response.headers.get("content-type", "").lower()
        if "json" in content_type or body.lstrip().startswith(("{", "[")):
            try:
                json_body = response.json()
            except (ValueError, json.JSONDecodeError):
                json_body = None

        response_headers = dict(response.headers)
        challenge_marker = detect_challenge(response.status_code, response_headers, body)

        try:
            outcome = provider.evaluate(
                username=normalized,
                status_code=response.status_code,
                headers=response_headers,
                body=body,
                url=str(response.url),
                json_body=json_body,
            )
        except Exception as exc:  # noqa: BLE001 - provider isolation
            logger.debug("provider evaluate failed for %s: %s", meta.id, exc)
            outcome = ProbeOutcome(
                status=MatchStatus.ERROR,
                confidence=Confidence.NONE,
                profile_url=chosen_request.url,
                reason="Provider evaluation failed.",
                evidence=str(exc),
            )

        if challenge_marker and outcome.status in (
            MatchStatus.FOUND,
            MatchStatus.NOT_FOUND,
        ):
            # A challenge page served with 200/404 must never become a false
            # found or a false not_found.
            outcome = ProbeOutcome(
                status=MatchStatus.UNKNOWN,
                confidence=Confidence.LOW,
                profile_url=None,
                reason="Blocked by anti-bot challenge page.",
                evidence=challenge_marker,
            )

        if outcome.status == MatchStatus.FOUND:
            redirect_marker = detect_not_found_redirect(str(chosen_request.url), str(response.url))
            if redirect_marker:
                outcome = ProbeOutcome(
                    status=MatchStatus.NOT_FOUND,
                    confidence=Confidence.HIGH,
                    profile_url=None,
                    reason="Profile request was redirected to a not-found page.",
                    evidence=redirect_marker,
                )
            else:
                redirect_marker = detect_block_redirect(str(chosen_request.url), str(response.url))
                if redirect_marker:
                    outcome = ProbeOutcome(
                        status=MatchStatus.UNKNOWN,
                        confidence=Confidence.LOW,
                        profile_url=None,
                        reason="Profile request was redirected to an auth/challenge page.",
                        evidence=redirect_marker,
                    )
                else:
                    off_profile_marker = detect_off_profile_redirect(
                        str(chosen_request.url), str(response.url), normalized
                    )
                    if off_profile_marker:
                        outcome = ProbeOutcome(
                            status=MatchStatus.UNKNOWN,
                            confidence=Confidence.LOW,
                            profile_url=None,
                            reason="Profile request was redirected away from the profile URL.",
                            evidence=off_profile_marker,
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

        if (
            self.cache
            and self.options.use_cache
            and result.status != MatchStatus.ERROR
            and challenge_marker is None
            and not is_blocked_status(response.status_code)
        ):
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
