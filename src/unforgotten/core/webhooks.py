from __future__ import annotations

import hashlib
import hmac
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from unforgotten import __version__
from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import utc_now_iso

WEBHOOK_EVENTS = ("change", "always")
DEFAULT_WEBHOOK_TIMEOUT = 5.0
DEFAULT_WEBHOOK_RETRIES = 0
DEFAULT_WEBHOOK_BACKOFF = 0.5
SIGNATURE_HEADER = "X-Unforgotten-Signature"
SIGNATURE_PREFIX = "sha256="
_MIN_WEBHOOK_TIMEOUT = 0.5
_MAX_WEBHOOK_TIMEOUT = 60.0
_MAX_WEBHOOK_RETRIES = 5
_MAX_WEBHOOK_BACKOFF = 5.0
_MAX_RESPONSE_BYTES = 4096


def normalize_webhook_urls(urls: list[str] | tuple[str, ...] | None) -> list[str]:
    """Validate webhook target URLs and drop blanks/duplicates, preserving order."""
    cleaned: list[str] = []
    for raw in urls or []:
        url = str(raw).strip()
        if not url:
            continue
        if any(ch.isspace() or ord(ch) < 32 for ch in url):
            raise ValidationError(f"Webhook URL contains whitespace or control characters: {raw}")
        parts = urllib.parse.urlsplit(url)
        if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            raise ValidationError(f"Webhook URL must start with http:// or https://: {raw}")
        if parts.username or parts.password:
            raise ValidationError(f"Webhook URL must not embed credentials: {raw}")
        if url not in cleaned:
            cleaned.append(url)
    return cleaned


def normalize_webhook_secret(secret: str | None) -> str | None:
    """Return a non-empty signing secret or None when unsigned delivery is requested."""
    if secret is None:
        return None
    value = str(secret)
    if not value:
        return None
    if any(ord(ch) < 32 for ch in value):
        raise ValidationError("Webhook secret must not contain control characters.")
    return value


def clamp_webhook_timeout(value: float | int | str | None) -> float:
    """Clamp a webhook timeout into a safe range; reject non-finite input."""
    if value is None:
        return DEFAULT_WEBHOOK_TIMEOUT
    try:
        timeout = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Invalid webhook timeout: {value}") from exc
    if not math.isfinite(timeout):
        raise ValidationError(f"Invalid webhook timeout: {value}")
    return max(_MIN_WEBHOOK_TIMEOUT, min(_MAX_WEBHOOK_TIMEOUT, timeout))


def clamp_webhook_retries(value: int | str | None) -> int:
    """Clamp retry attempts into 0..5; reject non-integer input."""
    if value is None:
        return DEFAULT_WEBHOOK_RETRIES
    if isinstance(value, bool):
        raise ValidationError(f"Invalid webhook retries: {value}")
    try:
        retries = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Invalid webhook retries: {value}") from exc
    if retries < 0:
        raise ValidationError("Webhook retries must be zero or positive.")
    return min(retries, _MAX_WEBHOOK_RETRIES)


def should_notify(results: list[dict[str, Any]], event: str = "change") -> bool:
    """Decide whether a watch batch should trigger webhook delivery."""
    if event not in WEBHOOK_EVENTS:
        raise ValidationError(f"Unknown webhook event: {event}")
    if event == "always":
        return True
    return any(result.get("has_changes") or result.get("error") for result in results)


def build_webhook_payload(
    results: list[dict[str, Any]],
    *,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the JSON payload sent to webhook endpoints after a watch run.

    ``extra`` can add context such as ``case``/``case_pack`` summaries without
    overriding the core event fields.
    """
    payload: dict[str, Any] = {
        "event": "watch.run",
        "version": __version__,
        "generated_at": utc_now_iso(),
        "changed": any(result.get("has_changes") for result in results),
        "failed": any(result.get("error") for result in results),
        "total": len(results),
        "results": results,
    }
    for key, value in (extra or {}).items():
        payload.setdefault(key, value)
    return payload


def sign_webhook_payload(body: bytes, secret: str) -> str:
    """Return the HMAC-SHA256 signature header value for an encoded webhook body."""
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"{SIGNATURE_PREFIX}{digest}"


def verify_webhook_signature(body: bytes, header_value: str | None, secret: str) -> bool:
    """Constant-time check for a signature header produced by sign_webhook_payload."""
    if not header_value:
        return False
    expected = sign_webhook_payload(body, secret)
    return hmac.compare_digest(expected, header_value.strip())


def _is_retryable(record: dict[str, Any]) -> bool:
    if record["ok"]:
        return False
    status = record.get("status")
    return status is None or status == 429 or status >= 500


def _post_once(
    url: str,
    body: bytes,
    headers: dict[str, str],
    timeout: float,
) -> dict[str, Any]:
    request = urllib.request.Request(url, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200) or 200)
            response.read(_MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as exc:
        return {
            "url": url,
            "ok": False,
            "status": int(exc.code),
            "error": f"HTTP {exc.code}",
        }
    except Exception as exc:  # noqa: BLE001 - a broken endpoint must not crash the run
        message = str(exc) or exc.__class__.__name__
        return {"url": url, "ok": False, "status": None, "error": message}
    ok = status >= 200 and status < 300
    return {
        "url": url,
        "ok": ok,
        "status": status,
        "error": None if ok else f"HTTP {status}",
    }


def deliver_webhook(
    url: str,
    payload: dict[str, Any],
    *,
    timeout: float = DEFAULT_WEBHOOK_TIMEOUT,
    secret: str | None = None,
    retries: int = DEFAULT_WEBHOOK_RETRIES,
    backoff: float = DEFAULT_WEBHOOK_BACKOFF,
) -> dict[str, Any]:
    """POST one JSON payload to a URL and return a delivery record (never raises).

    Network failures, HTTP 429, and 5xx responses are retried up to ``retries``
    times with exponential backoff; 4xx responses (except 429) fail immediately.
    """
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json, text/plain, */*",
        "User-Agent": f"Unforgotten/{__version__}",
    }
    normalized_secret = normalize_webhook_secret(secret)
    if normalized_secret is not None:
        headers[SIGNATURE_HEADER] = sign_webhook_payload(body, normalized_secret)
    attempts = max(1, clamp_webhook_retries(retries) + 1)
    delay = max(0.0, float(backoff))
    record: dict[str, Any] = {}
    for attempt in range(attempts):
        record = _post_once(url, body, headers, timeout)
        if not _is_retryable(record) or attempt == attempts - 1:
            return record
        if delay:
            time.sleep(min(_MAX_WEBHOOK_BACKOFF, delay * (2**attempt)))
    return record


def deliver_webhooks(
    urls: list[str] | tuple[str, ...],
    payload: dict[str, Any],
    *,
    timeout: float = DEFAULT_WEBHOOK_TIMEOUT,
    secret: str | None = None,
    retries: int = DEFAULT_WEBHOOK_RETRIES,
    backoff: float = DEFAULT_WEBHOOK_BACKOFF,
) -> list[dict[str, Any]]:
    """POST a payload to every URL and return one delivery record per target."""
    return [
        deliver_webhook(
            url,
            payload,
            timeout=timeout,
            secret=secret,
            retries=retries,
            backoff=backoff,
        )
        for url in urls
    ]
