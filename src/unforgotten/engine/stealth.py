from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

# Rotating realistic browser profiles for stealth scans. The project User-Agent
# is intentionally never used here; an explicit --user-agent still wins.
# Each profile keeps the User-Agent and Client Hints coherent so a Chrome UA is
# never paired with Firefox headers or a desktop platform with a mobile hint.


@dataclass(frozen=True, slots=True)
class BrowserProfile:
    user_agent: str
    platform: str
    mobile: bool
    sec_ch_ua: str | None = None


_WIN_PLATFORM = "Windows"
_MAC_PLATFORM = "macOS"
_LINUX_PLATFORM = "Linux"
_ANDROID_PLATFORM = "Android"
_IOS_PLATFORM = "iOS"

# Current stable browser majors (verified December 2026): Chrome/Edge 159,
# Firefox 162, Safari 27.3. Chromium derives its GREASE brand list from the
# major version, so the Sec-CH-UA constants carry the version in their names
# and must be refreshed together with the matching profiles below.
_CHROME_159_HINTS = '"Google Chrome";v="159", "Not/A)Brand";v="8", "Chromium";v="159"'
_EDGE_159_HINTS = '"Microsoft Edge";v="159", "Not/A)Brand";v="8", "Chromium";v="159"'


BROWSER_PROFILES: tuple[BrowserProfile, ...] = (
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
        ),
        platform=_WIN_PLATFORM,
        mobile=False,
        sec_ch_ua=_CHROME_159_HINTS,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36 Edg/159.0.0.0"
        ),
        platform=_WIN_PLATFORM,
        mobile=False,
        sec_ch_ua=_EDGE_159_HINTS,
    ),
    BrowserProfile(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0",
        platform=_WIN_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/27.3 Safari/605.1.15"
        ),
        platform=_MAC_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
        ),
        platform=_MAC_PLATFORM,
        mobile=False,
        sec_ch_ua=_CHROME_159_HINTS,
    ),
    BrowserProfile(
        user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:162.0) Gecko/20100101 Firefox/162.0",
        platform=_MAC_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
        ),
        platform=_LINUX_PLATFORM,
        mobile=False,
        sec_ch_ua=_CHROME_159_HINTS,
    ),
    BrowserProfile(
        user_agent="Mozilla/5.0 (X11; Linux x86_64; rv:162.0) Gecko/20100101 Firefox/162.0",
        platform=_LINUX_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        user_agent="Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:162.0) Gecko/20100101 Firefox/162.0",
        platform=_LINUX_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        # WebKit froze the iOS token at 18_7; the real Safari major lives in Version/.
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/27.3 Mobile/15E148 Safari/604.1"
        ),
        platform=_IOS_PLATFORM,
        mobile=True,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/159.0.0.0 Mobile Safari/537.36"
        ),
        platform=_ANDROID_PLATFORM,
        mobile=True,
        sec_ch_ua=_CHROME_159_HINTS,
    ),
)

BROWSER_USER_AGENTS: tuple[str, ...] = tuple(p.user_agent for p in BROWSER_PROFILES)

ACCEPT_LANGUAGES: tuple[str, ...] = (
    "en-US,en;q=0.9",
    "en-GB,en;q=0.9",
    "en-US,en;q=0.8",
    "en-CA,en;q=0.9,fr-CA;q=0.8",
    "en-AU,en;q=0.9",
)

# BaseProvider's default Accept; replaced with a realistic browser value in stealth.
GENERIC_ACCEPT = "text/html,application/json;q=0.9,*/*;q=0.8"
BROWSER_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"
)
MAX_DELAY_MS = 60_000
_CLIENT_HINT_KEYS = ("sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform")


def pick_profile(rng: random.Random | None = None) -> BrowserProfile:
    return (rng or random).choice(BROWSER_PROFILES)


def pick_user_agent(rng: random.Random | None = None) -> str:
    return pick_profile(rng).user_agent


def pick_accept_language(rng: random.Random | None = None) -> str:
    return (rng or random).choice(ACCEPT_LANGUAGES)


def _profile_for_user_agent(user_agent: str) -> BrowserProfile | None:
    for profile in BROWSER_PROFILES:
        if profile.user_agent == user_agent:
            return profile
    return None


def align_client_hints(headers: dict[str, str], user_agent: str) -> bool:
    """Match Sec-CH-UA* headers to a profile User-Agent, or strip them.

    Called when an explicit or provider User-Agent overrides the pinned profile
    UA mid-request: otherwise Client Hints from the previous profile could pair
    a Chrome UA with Edge/macOS hints, or a Firefox UA with Chromium hints.
    Returns True when hints were emitted for a known Chromium profile.
    """
    for key in _CLIENT_HINT_KEYS:
        headers.pop(key, None)
    profile = _profile_for_user_agent(user_agent)
    if profile is None or not profile.sec_ch_ua:
        return False
    headers["sec-ch-ua"] = profile.sec_ch_ua
    headers["sec-ch-ua-mobile"] = "?1" if profile.mobile else "?0"
    headers["sec-ch-ua-platform"] = f'"{profile.platform}"'
    return True


@dataclass(frozen=True, slots=True)
class BrowserIdentity:
    """One pinned browser persona: UA, client hints and language stay together."""

    profile: BrowserProfile
    accept_language: str


def new_identity(
    rng: random.Random | None = None, *, exclude_user_agent: str | None = None
) -> BrowserIdentity:
    """Pick a fresh coherent identity, optionally avoiding a given User-Agent."""
    r = rng or random
    pool = [p for p in BROWSER_PROFILES if p.user_agent != exclude_user_agent]
    profile = r.choice(pool or list(BROWSER_PROFILES))
    return BrowserIdentity(profile=profile, accept_language=pick_accept_language(r))


def _origin_of(url: str | None) -> str | None:
    if not url:
        return None
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def _site_relation(request_url: str | None, site_url: str | None) -> str:
    """Approximate Sec-Fetch-Site from the request URL and the provider's site URL."""
    if not request_url or not site_url:
        return "same-origin"
    request_host = (urlsplit(request_url).hostname or "").lower()
    site_host = (urlsplit(site_url).hostname or "").lower()
    if not request_host or not site_host:
        return "same-origin"
    if request_host == site_host:
        return "same-origin"
    if request_host.endswith("." + site_host) or site_host.endswith("." + request_host):
        return "same-site"
    return "cross-site"


def _is_api_accept(accept: str | None) -> bool:
    value = (accept or "").lower()
    return "application/json" in value and "text/html" not in value


def randomize_request_headers(
    headers: Mapping[str, str],
    rng: random.Random,
    *,
    profile: BrowserProfile | None = None,
    accept_language: str | None = None,
    url: str | None = None,
    site_url: str | None = None,
    referer: str | None = None,
) -> dict[str, str]:
    """Return request headers with a coherent rotating browser profile.

    Provider-specific Accept values (for example application/json) are preserved;
    the generic BaseProvider Accept is swapped for a realistic browser value.
    Client Hints are emitted only for Chromium-based profiles and stripped for
    Safari/Firefox so the header set never contradicts the User-Agent.

    Header shape follows the request kind: HTML probes look like address-bar
    navigations, while JSON-only API probes look like same-site fetch/XHR calls
    (fetch Sec-Fetch values plus Origin/Referer for the provider's site) instead
    of a document navigation, which no browser would send for that Accept.
    """
    randomized = dict(headers)
    existing_ua = randomized.get("User-Agent", "")
    chosen = profile or _profile_for_user_agent(existing_ua) or pick_profile(rng)
    current_accept = randomized.get("Accept")
    if not current_accept or current_accept == GENERIC_ACCEPT:
        randomized["Accept"] = BROWSER_ACCEPT
    for key in _CLIENT_HINT_KEYS:
        randomized.pop(key, None)
        randomized.pop(key.title(), None)
    if chosen.sec_ch_ua:
        randomized["sec-ch-ua"] = chosen.sec_ch_ua
        randomized["sec-ch-ua-mobile"] = "?1" if chosen.mobile else "?0"
        randomized["sec-ch-ua-platform"] = f'"{chosen.platform}"'
    common = {
        "User-Agent": chosen.user_agent,
        "Accept-Language": accept_language or pick_accept_language(rng),
    }
    if _is_api_accept(randomized.get("Accept")):
        origin = _origin_of(site_url or url)
        randomized.pop("Upgrade-Insecure-Requests", None)
        randomized.pop("Sec-Fetch-User", None)
        common.update(
            {
                "Sec-Fetch-Dest": "empty",
                "Sec-Fetch-Mode": "cors",
                "Sec-Fetch-Site": _site_relation(url, site_url),
            }
        )
        if origin:
            randomized["Origin"] = origin
            randomized["Referer"] = referer or (origin + "/")
    else:
        randomized.pop("Origin", None)
        common.update(
            {
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "none",
                "Sec-Fetch-User": "?1",
                "Upgrade-Insecure-Requests": "1",
            }
        )
        if referer:
            randomized["Referer"] = referer
            common["Sec-Fetch-Site"] = "same-origin"
        elif "Referer" in randomized and site_url:
            randomized["Referer"] = site_url
            common["Sec-Fetch-Site"] = _site_relation(url, site_url)
    randomized.update(common)
    return randomized


def delay_seconds(delay_ms: int, jitter_ms: int, rng: random.Random | None = None) -> float:
    """Bounded per-request pacing: fixed delay plus random jitter in milliseconds."""
    fixed = min(max(0, int(delay_ms)), MAX_DELAY_MS)
    jitter = min(max(0, int(jitter_ms)), MAX_DELAY_MS)
    if fixed == 0 and jitter == 0:
        return 0.0
    extra = (rng or random).uniform(0, jitter) if jitter > 0 else 0.0
    return min(fixed + extra, float(MAX_DELAY_MS)) / 1000.0


READING_PAUSE_CHANCE = 0.07
MIN_READING_PAUSE_MS = 400.0
MAX_READING_PAUSE_MS = 2_500.0


def human_pace_seconds(delay_ms: int, jitter_ms: int, rng: random.Random | None = None) -> float:
    """Bounded human-like think time.

    Uniform jitter has a flat histogram that is easy to separate from human
    timing. A log-normal body (median half of ``jitter_ms``, capped at 2x) plus
    a rare reading pause looks like a person skimming pages instead of a timer.
    ``jitter_ms`` is the spread knob here, not a hard maximum.
    """
    r = rng or random
    fixed = min(max(0, int(delay_ms)), MAX_DELAY_MS)
    spread = min(max(0, int(jitter_ms)), MAX_DELAY_MS)
    extra = 0.0
    if spread > 0:
        extra = min(float(spread) * 2.0, float(spread) * 0.5 * r.lognormvariate(0.0, 0.6))
        if r.random() < READING_PAUSE_CHANCE:
            extra += r.uniform(MIN_READING_PAUSE_MS, MAX_READING_PAUSE_MS)
    if fixed == 0 and extra == 0.0:
        return 0.0
    return min(fixed + extra, float(MAX_DELAY_MS)) / 1000.0
