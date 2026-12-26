from __future__ import annotations

from urllib.parse import urlsplit

# Markers that identify an anti-bot interstitial or edge block page. Shared by
# providers (evaluation) and the scan engine (retry/fallback decisions) so both
# layers agree on what counts as "blocked, not absent".
CHALLENGE_BODY_MARKERS: tuple[str, ...] = (
    "client challenge",
    "cf-challenge",
    "cf_chl_opt",
    "challenge-platform",
    "just a moment",
    "attention required",
    "verify you are human",
    "are you a robot",
    "enable javascript and cookies",
    "checking your browser",
    "ddos-guard",
    "/_sec/verify",
    "access denied",
    "cf-turnstile",
    "h-captcha",
    "g-recaptcha",
    "recaptcha",
    "request blocked",
    "bot detection",
    "captcha",
    "unusual traffic",
    "automated access",
    "press & hold",
    "press and hold",
    "incapsula",
    "sucuri_cloudproxy",
    "datadome",
    "px-captcha",
    "perimeterx",
    "akamai",
    "awswaf",
    "waf-js",
    "request unsuccessful",
    "sorry, you have been blocked",
    "pardon our interruption",
    "security check",
    "error 1020",
    "error 1015",
    "error 1012",
    "ray id",
    "please wait while we check your browser",
    "you have been rate limited",
    "temporarily blocked",
    "too many requests",
)

# Redirect destinations that mean the probe never reached a profile page.
_BLOCK_REDIRECT_PATH_MARKERS: tuple[str, ...] = (
    "/login",
    "/signin",
    "/sign-in",
    "/auth",
    "/oauth",
    "/session",
    "/challenge",
    "/captcha",
    "/cdn-cgi/challenge",
)


def find_body_challenge_marker(body: str) -> str | None:
    """Return the first anti-bot marker found in the response body, if any."""
    if not body:
        return None
    lower = body.lower()
    for marker in CHALLENGE_BODY_MARKERS:
        if marker in lower:
            return marker
    return None


def find_block_redirect_marker(request_url: str, final_url: str | None) -> str | None:
    """Return a marker when the probe was redirected away to auth/challenge."""
    if not final_url:
        return None
    requested = urlsplit(request_url)
    final = urlsplit(final_url)
    requested_norm = (
        requested.scheme.lower(),
        requested.netloc.lower(),
        requested.path.rstrip("/"),
    )
    final_norm = (final.scheme.lower(), final.netloc.lower(), final.path.rstrip("/"))
    if requested_norm == final_norm:
        return None
    path = final.path.lower()
    for marker in _BLOCK_REDIRECT_PATH_MARKERS:
        if marker in path:
            return marker
    return None
