from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass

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

_CHROME_131_HINTS = '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"'
_EDGE_131_HINTS = '"Microsoft Edge";v="131", "Chromium";v="131", "Not_A Brand";v="24"'
_ANDROID_CHROME_HINTS = '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"'


BROWSER_PROFILES: tuple[BrowserProfile, ...] = (
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        platform=_WIN_PLATFORM,
        mobile=False,
        sec_ch_ua=_CHROME_131_HINTS,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
        ),
        platform=_WIN_PLATFORM,
        mobile=False,
        sec_ch_ua=_EDGE_131_HINTS,
    ),
    BrowserProfile(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
        platform=_WIN_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.1 Safari/605.1.15"
        ),
        platform=_MAC_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        platform=_MAC_PLATFORM,
        mobile=False,
        sec_ch_ua=_CHROME_131_HINTS,
    ),
    BrowserProfile(
        user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:133.0) Gecko/20100101 Firefox/133.0",
        platform=_MAC_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        platform=_LINUX_PLATFORM,
        mobile=False,
        sec_ch_ua=_CHROME_131_HINTS,
    ),
    BrowserProfile(
        user_agent="Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
        platform=_LINUX_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        user_agent="Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
        platform=_LINUX_PLATFORM,
        mobile=False,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
        ),
        platform=_IOS_PLATFORM,
        mobile=True,
    ),
    BrowserProfile(
        user_agent=(
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
        ),
        platform=_ANDROID_PLATFORM,
        mobile=True,
        sec_ch_ua=_ANDROID_CHROME_HINTS,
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


def randomize_request_headers(
    headers: Mapping[str, str],
    rng: random.Random,
    *,
    profile: BrowserProfile | None = None,
) -> dict[str, str]:
    """Return request headers with a coherent rotating browser profile.

    Provider-specific Accept values (for example application/json) are preserved;
    the generic BaseProvider Accept is swapped for a realistic browser value.
    Client Hints are emitted only for Chromium-based profiles and stripped for
    Safari/Firefox so the header set never contradicts the User-Agent.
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
    randomized.update(
        {
            "User-Agent": chosen.user_agent,
            "Accept-Language": pick_accept_language(rng),
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
        }
    )
    return randomized


def delay_seconds(delay_ms: int, jitter_ms: int, rng: random.Random | None = None) -> float:
    """Bounded per-request pacing: fixed delay plus random jitter in milliseconds."""
    fixed = min(max(0, int(delay_ms)), MAX_DELAY_MS)
    jitter = min(max(0, int(jitter_ms)), MAX_DELAY_MS)
    if fixed == 0 and jitter == 0:
        return 0.0
    extra = (rng or random).uniform(0, jitter) if jitter > 0 else 0.0
    return min(fixed + extra, float(MAX_DELAY_MS)) / 1000.0
