from __future__ import annotations

import random
from collections.abc import Mapping

# Rotating realistic browser profiles for stealth scans. The project User-Agent
# is intentionally never used here; an explicit --user-agent still wins.
BROWSER_USER_AGENTS: tuple[str, ...] = (
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
    ),
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/18.1 Safari/605.1.15"
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:133.0) Gecko/20100101 Firefox/133.0",
    (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
    (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
    ),
    (
        "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
    ),
)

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
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "image/avif,image/webp,*/*;q=0.8"
)
MAX_DELAY_MS = 60_000


def pick_user_agent(rng: random.Random | None = None) -> str:
    return (rng or random).choice(BROWSER_USER_AGENTS)


def pick_accept_language(rng: random.Random | None = None) -> str:
    return (rng or random).choice(ACCEPT_LANGUAGES)


def randomize_request_headers(
    headers: Mapping[str, str], rng: random.Random
) -> dict[str, str]:
    """Return request headers with rotating browser UA, language, and fetch hints.

    Provider-specific Accept values (for example application/json) are preserved;
    the generic BaseProvider Accept is swapped for a realistic browser value.
    """
    randomized = dict(headers)
    current_accept = randomized.get("Accept")
    if not current_accept or current_accept == GENERIC_ACCEPT:
        randomized["Accept"] = BROWSER_ACCEPT
    randomized.update(
        {
            "User-Agent": pick_user_agent(rng),
            "Accept-Language": pick_accept_language(rng),
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
        }
    )
    return randomized


def delay_seconds(
    delay_ms: int, jitter_ms: int, rng: random.Random | None = None
) -> float:
    """Bounded per-request pacing: fixed delay plus random jitter in milliseconds."""
    fixed = min(max(0, int(delay_ms)), MAX_DELAY_MS)
    jitter = min(max(0, int(jitter_ms)), MAX_DELAY_MS)
    if fixed == 0 and jitter == 0:
        return 0.0
    extra = (rng or random).uniform(0, jitter) if jitter > 0 else 0.0
    return min(fixed + extra, float(MAX_DELAY_MS)) / 1000.0
