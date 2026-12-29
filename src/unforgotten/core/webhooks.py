from __future__ import annotations

import hashlib
import hmac
import json
import math
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from unforgotten import __version__
from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import utc_now_iso

WEBHOOK_EVENTS = ("change", "always")
DEFAULT_WEBHOOK_TIMEOUT = 5.0
SIGNATURE_HEADER = "X-Unforgotten-Signature"
SIGNATURE_PREFIX = "sha256="
_MIN_WEBHOOK_TIMEOUT = 0.5
_MAX_WEBHOOK_TIMEOUT = 60.0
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


def should_notify(results: list[dict[str, Any]], event: str = "change") -> bool:
    """Decide whether a watch batch should trigger webhook delivery."""
    if event not in WEBHOOK_EVENTS:
        raise ValidationError(f"Unknown webhook event: {event}")
    if event == "always":
        return True
    return any(result.get("has_changes") or result.get("error") for result in results)


def build_webhook_payload(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Build the JSON payload sent to webhook endpoints after a watch run."""
    return {
        "event": "watch.run",
        "version": __version__,
        "generated_at": utc_now_iso(),
        "changed": any(result.get("has_changes") for result in results),
        "failed": any(result.get("error") for result in results),
        "total": len(results),
        "results": results,
    }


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


def deliver_webhook(
    url: str,
    payload: dict[str, Any],
    *,
    timeout: float = DEFAULT_WEBHOOK_TIMEOUT,
    secret: str | None = None,
) -> dict[str, Any]:
    """POST one JSON payload to a URL and return a delivery record (never raises)."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json, text/plain, */*",
        "User-Agent": f"Unforgotten/{__version__}",
    }
    normalized_secret = normalize_webhook_secret(secret)
    if normalized_secret is not None:
        headers[SIGNATURE_HEADER] = sign_webhook_payload(body, normalized_secret)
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
    ok = 200 <= status < 300
    return {
        "url": url,
        "ok": ok,
        "status": status,
        "error": None if ok else f"HTTP {status}",
    }


def deliver_webhooks(
    urls: list[str] | tuple[str, ...],
    payload: dict[str, Any],
    *,
    timeout: float = DEFAULT_WEBHOOK_TIMEOUT,
    secret: str | None = None,
) -> list[dict[str, Any]]:
    """POST a payload to every URL and return one delivery record per target."""
    return [deliver_webhook(url, payload, timeout=timeout, secret=secret) for url in urls]
