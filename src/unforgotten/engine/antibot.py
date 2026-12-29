from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlsplit

from unforgotten.core.challenge import (
    BLOCKED_CHALLENGE_STATUSES,
    find_block_redirect_marker,
    find_body_challenge_marker,
    find_not_found_redirect_marker,
    find_off_profile_redirect_marker,
)

# Statuses worth another attempt or a fallback endpoint. 403 is included because
# edge WAFs commonly return it for challenge pages before any origin response.
RETRYABLE_STATUSES: tuple[int, ...] = (
    401,
    403,
    406,
    408,
    409,
    412,
    425,
    429,
    500,
    502,
    503,
    504,
    520,
    521,
    522,
    523,
    524,
)
# Statuses where edge protection is the most likely explanation.
BLOCKED_STATUSES: tuple[int, ...] = BLOCKED_CHALLENGE_STATUSES


def detect_challenge(
    status_code: int,
    headers: Mapping[str, str],
    body: str,
) -> str | None:
    """Return a marker when a response looks like an anti-bot page, else None.

    Header checks (Cloudflare mitigation header) apply to any status. Body
    markers are status-aware: unambiguous interstitials match everywhere, while
    vendor/generic strings only count on blocked statuses or challenge-shaped
    small pages so normal pages carrying reCAPTCHA or bot-management scripts
    are not misclassified.
    """
    lowered = {str(k).lower(): str(v) for k, v in headers.items()}
    mitigated = lowered.get("cf-mitigated")
    if mitigated:
        return f"cf-mitigated:{mitigated}"

    server = (lowered.get("server") or "").lower()
    if "cloudflare" in server and status_code in (403, 429, 503):
        marker = find_body_challenge_marker(body, status_code=status_code)
        return marker or f"cloudflare:{status_code}"

    marker = find_body_challenge_marker(body, status_code=status_code)
    if marker:
        return marker

    if status_code in BLOCKED_STATUSES and lowered.get("cf-ray"):
        return f"cf-ray:{status_code}"

    if status_code in (403, 429) and ("set-cookie" in lowered):
        # Soft block with no body marker: treat as blocked so retry/fallback runs.
        if server and any(
            name in server
            for name in ("cloudflare", "akamai", "ddos-guard", "sucuri", "imperva", "incapsula")
        ):
            return f"edge-block:{server}:{status_code}"

    for header_name in ("x-datadome", "x-sucuri-id", "x-sucuri-block", "x-akamai-transformed"):
        if lowered.get(header_name):
            return f"{header_name}:{status_code}"
    return None


def is_blocked_status(status_code: int) -> bool:
    return status_code in BLOCKED_STATUSES


def is_retryable_status(status_code: int) -> bool:
    return status_code in RETRYABLE_STATUSES


def detect_block_redirect(request_url: str, final_url: str | None) -> str | None:
    """A found outcome after a redirect to login/challenge is not a match."""
    return find_block_redirect_marker(request_url, final_url)


def detect_off_profile_redirect(
    request_url: str,
    final_url: str | None,
    username: str | None = None,
) -> str | None:
    """A found outcome after a redirect away from the profile is not a match."""
    return find_off_profile_redirect_marker(request_url, final_url, username)


def detect_not_found_redirect(request_url: str, final_url: str | None) -> str | None:
    """A redirect to an explicit 404/not-found page means the profile is missing."""
    return find_not_found_redirect_marker(request_url, final_url)


def warmup_url_for(request_url: str) -> str | None:
    """Origin root used to fetch edge cookies before retrying a blocked probe."""
    parts = urlsplit(request_url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}/"


def host_key_for(request_url: str) -> str:
    parts = urlsplit(request_url)
    return parts.netloc.lower() or "unknown"
