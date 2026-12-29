from __future__ import annotations

import re
from html import unescape
from urllib.parse import unquote, urlsplit

# Statuses where edge protection is the most likely explanation.
BLOCKED_CHALLENGE_STATUSES: tuple[int, ...] = (
    401,
    403,
    406,
    409,
    412,
    429,
    503,
    520,
    521,
    522,
    523,
    524,
)

# Unambiguous interstitial strings. These are specific enough to trust under
# any HTTP status, including a 200 or 404 served by an edge challenge.
STRONG_CHALLENGE_BODY_MARKERS: tuple[str, ...] = (
    "client challenge",
    "cf-challenge",
    "cf_chl_opt",
    "verify you are human",
    "are you a robot",
    "checking your browser",
    "please wait while we check your browser",
    "ddos-guard",
    "/_sec/verify",
    "you have been blocked",
    "you have been rate limited",
    "error 1020",
    "error 1015",
    "error 1012",
    "request unsuccessful",
    "gokuprops",
    "awswafcookiedomainlist",
    "px-captcha",
    "incapsula incident",
    "sucuri_cloudproxy",
    "unusual traffic",
    "automated access",
    "making sure you're not a bot",
    "anubis could not load",
    "protected by anubis",
    "verifying you are human",
    "automated crawlers are overloading",
    "sina visitor system",
)

# Phrases that mean an interstitial when they are the page title, appear on a
# blocked status, or sit in a tiny challenge-sized document. They can also
# occur legitimately inside large JS bundles or normal pages.
CONTEXT_CHALLENGE_BODY_MARKERS: tuple[str, ...] = (
    "just a moment",
    "attention required",
    "enable javascript and cookies",
    "pardon our interruption",
    "press & hold",
    "press and hold",
    "bot challenge",
    "tango down!",
)

# Vendor names and generic strings that appear on normal pages (recaptcha
# config keys, Cloudflare bot-management scripts, CDN hostnames, i18n text).
# They only count on a blocked status or on a small page whose title looks
# like a challenge.
WEAK_CHALLENGE_BODY_MARKERS: tuple[str, ...] = (
    "challenge-platform",
    "cf-turnstile",
    "h-captcha",
    "g-recaptcha",
    "recaptcha",
    "captcha",
    "request blocked",
    "bot detection",
    "access denied",
    "incapsula",
    "datadome",
    "perimeterx",
    "akamai",
    "awswaf",
    "waf-js",
    "security check",
    "ray id",
    "temporarily blocked",
    "too many requests",
)

# Backwards-compatible combined tuple. Callers should prefer
# ``find_body_challenge_marker`` so weak markers stay status-aware.
CHALLENGE_BODY_MARKERS: tuple[str, ...] = (
    *STRONG_CHALLENGE_BODY_MARKERS,
    *CONTEXT_CHALLENGE_BODY_MARKERS,
    *WEAK_CHALLENGE_BODY_MARKERS,
)

_INTERSTITIAL_BODY_CHARS = 8_000
_TITLE_SCAN_CHARS = 100_000
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_TITLE_CHALLENGE_HINTS: tuple[str, ...] = (
    "challenge",
    "captcha",
    "robot",
    "verify",
    "blocked",
    "denied",
    "attention required",
    "just a moment",
    "security check",
    "ddos",
    "waf",
    "rate limit",
    "too many requests",
    "checking your browser",
)

# Redirect destinations that mean the probe never reached a profile page.
_BLOCK_REDIRECT_PATH_MARKERS: tuple[str, ...] = (
    "/login",
    "/signin",
    "/sign-in",
    "/sign_in",
    "/auth",
    "/oauth",
    "/session",
    "/challenge",
    "/captcha",
    "/cdn-cgi/challenge",
)


def _extract_title(body: str) -> str:
    match = _TITLE_RE.search(body[:_TITLE_SCAN_CHARS])
    if match is None:
        return ""
    return unescape(match.group(1)).strip().lower()


def _title_looks_like_challenge(title: str) -> bool:
    return any(hint in title for hint in _TITLE_CHALLENGE_HINTS)


def find_body_challenge_marker(
    body: str,
    *,
    status_code: int | None = None,
    title: str | None = None,
) -> str | None:
    """Return an anti-bot marker found in the body/title, if any.

    Strong interstitial strings match under any status. Context phrases match
    as the page title, on blocked statuses, or in tiny challenge-sized bodies.
    Weak vendor markers only match on blocked statuses or on a small page
    whose title itself looks like a challenge, so reCAPTCHA config keys or
    Cloudflare bot-management scripts on normal pages are not false positives.
    """
    if not body and not title:
        return None
    lower = body.lower()
    page_title = (title or _extract_title(body)).lower()
    blocked = status_code in BLOCKED_CHALLENGE_STATUSES
    tiny = 0 < len(body) <= _INTERSTITIAL_BODY_CHARS

    for marker in STRONG_CHALLENGE_BODY_MARKERS:
        if marker in lower or marker in page_title:
            return marker

    for marker in CONTEXT_CHALLENGE_BODY_MARKERS:
        if marker in page_title:
            return marker
    if blocked or tiny:
        for marker in CONTEXT_CHALLENGE_BODY_MARKERS:
            if marker in lower:
                return marker

    if blocked or (tiny and _title_looks_like_challenge(page_title)):
        for marker in WEAK_CHALLENGE_BODY_MARKERS:
            if marker in lower or marker in page_title:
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


_NOT_FOUND_REDIRECT_RE = re.compile(
    r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?"
    r"(?:404|not[-_]?found|page[-_]?not[-_]?found|ooops|oops)(?:\.(?:html?|php|aspx?))?$",
    re.IGNORECASE,
)


def find_not_found_redirect_marker(request_url: str, final_url: str | None) -> str | None:
    """Return a marker when a redirect landed on an explicit not-found page.

    Some platforms answer missing profiles with a 302/301 to ``/404`` (which
    then serves a 200 error page); that is a definite miss, not a match.
    """
    if not final_url:
        return None
    if final_url.rstrip("/") == request_url.rstrip("/"):
        return None
    requested = urlsplit(request_url)
    final = urlsplit(final_url)
    if _site_key(requested.hostname or "") != _site_key(final.hostname or ""):
        return None
    path = final.path.rstrip("/")
    if _NOT_FOUND_REDIRECT_RE.search(path):
        return f"not-found-page:{path}"
    return None


def _site_key(hostname: str) -> str:
    host = hostname.lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def find_off_profile_redirect_marker(
    request_url: str,
    final_url: str | None,
    username: str | None = None,
) -> str | None:
    """Return a marker when a redirect left the requested profile page.

    A found outcome is not trustworthy when the probe landed on the site root,
    moved to a different registrable site, or dropped the username entirely.
    """
    if not final_url:
        return None
    if final_url.rstrip("/") == request_url.rstrip("/"):
        return None
    requested = urlsplit(request_url)
    final = urlsplit(final_url)
    request_path = requested.path.rstrip("/")
    final_path = final.path.rstrip("/")
    if request_path and not final_path:
        return "site-root"
    if _site_key(requested.hostname or "") != _site_key(final.hostname or ""):
        return f"cross-site:{final.hostname or ''}"
    if username:
        target = unquote(final_url).lower()
        cleaned = username.strip()
        candidates = {cleaned.lower(), cleaned.lstrip("@").lower()}
        if not any(candidate and candidate in target for candidate in candidates):
            return "username-dropped"
    return None
