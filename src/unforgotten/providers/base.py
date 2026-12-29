from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import quote

from unforgotten.core.challenge import find_body_challenge_marker
from unforgotten.core.contracts import Provider
from unforgotten.core.models import (
    Confidence,
    MatchStatus,
    ProbeOutcome,
    ProbeRequest,
)
from unforgotten.version import __version__


class BaseProvider(Provider):
    """Shared helpers for HTTP profile providers."""

    default_headers: Mapping[str, str] = {
        "User-Agent": f"Unforgotten/{__version__} (+https://github.com/iyesska/Unforgotten)",
        "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    def profile_url(self, username: str) -> str:
        safe = quote(self.normalize_username(username), safe="._-")
        return self.metadata.profile_url_template.format(username=safe)

    def build_request(self, username: str) -> ProbeRequest:
        return ProbeRequest(
            url=self.profile_url(username),
            method="GET",
            headers=dict(self.default_headers),
            allow_redirects=True,
        )

    def found(
        self,
        *,
        profile_url: str,
        reason: str,
        evidence: str = "",
        confidence: Confidence = Confidence.HIGH,
    ) -> ProbeOutcome:
        return ProbeOutcome(
            status=MatchStatus.FOUND,
            confidence=confidence,
            profile_url=profile_url,
            reason=reason,
            evidence=evidence,
        )

    def not_found(
        self, *, reason: str, evidence: str = "", confidence: Confidence = Confidence.HIGH
    ) -> ProbeOutcome:
        return ProbeOutcome(
            status=MatchStatus.NOT_FOUND,
            confidence=confidence,
            profile_url=None,
            reason=reason,
            evidence=evidence,
        )

    def unknown(self, *, profile_url: str | None, reason: str, evidence: str = "") -> ProbeOutcome:
        return ProbeOutcome(
            status=MatchStatus.UNKNOWN,
            confidence=Confidence.LOW,
            profile_url=profile_url,
            reason=reason,
            evidence=evidence,
        )

    @staticmethod
    def body_contains_any(body: str, markers: Iterable[str]) -> str | None:
        lower = body.lower()
        for marker in markers:
            if marker.lower() in lower:
                return marker
        return None

    @staticmethod
    def parse_json(body: str) -> Any | None:
        try:
            return json.loads(body)
        except (ValueError, TypeError):
            return None


class StatusCodeProvider(BaseProvider):
    """Provider where HTTP status indicates existence."""

    found_statuses: tuple[int, ...] = (200,)
    not_found_statuses: tuple[int, ...] = (404,)
    ambiguous_statuses: tuple[int, ...] = (401, 403, 429, 500, 502, 503, 504)
    # Unambiguous interstitials only. Generic phrases such as "access denied"
    # appear inside legitimate profile pages (VK, for example); the status-aware
    # detector in core/challenge.py still catches them on blocked/tiny pages.
    challenge_markers: tuple[str, ...] = (
        "client challenge",
        "cf-challenge",
        "just a moment",
        "attention required",
        "verify you are human",
        "enable javascript and cookies",
        "ddos-guard",
        "/_sec/verify",
    )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body: Any | None = None,
    ) -> ProbeOutcome:
        profile_url = self.profile_url(username)
        # Challenge/edge-block pages can arrive under any status (including 404),
        # so they must be classified before status-based found/not_found rules.
        # Provider-specific markers are trusted everywhere; shared markers are
        # status-aware so normal pages with captcha config or bot scripts are
        # not mistaken for interstitials.
        challenge = self.body_contains_any(body, getattr(self, "challenge_markers", ()))
        if challenge is None:
            challenge = find_body_challenge_marker(body, status_code=status_code)
        if challenge:
            return self.unknown(
                profile_url=profile_url,
                reason="Blocked by anti-bot challenge page.",
                evidence=challenge,
            )
        if status_code in self.found_statuses:
            if not body.strip():
                # A blank 200 body is not evidence of a profile; hosts under
                # load or behind challenges sometimes return an empty document.
                return self.unknown(
                    profile_url=profile_url,
                    reason="Empty HTTP 200 response body.",
                )
            # Extra guard: some platforms return 200 with a "not found" page.
            marker = self.body_contains_any(body, getattr(self, "not_found_markers", []))
            if marker:
                return self.not_found(
                    reason="Response body indicates missing profile.", evidence=marker
                )
            found_marker = self.body_contains_any(body, getattr(self, "found_markers", []))
            if getattr(self, "found_markers", None):
                if found_marker:
                    return self.found(
                        profile_url=profile_url,
                        reason="Found marker matched.",
                        evidence=found_marker,
                    )
                return self.unknown(
                    profile_url=profile_url, reason="No decisive found marker in 200 response."
                )
            return self.found(profile_url=profile_url, reason=f"HTTP {status_code} response.")
        if status_code in self.not_found_statuses:
            return self.not_found(reason=f"HTTP {status_code} response.")
        if status_code in self.ambiguous_statuses:
            return self.unknown(
                profile_url=profile_url, reason=f"Ambiguous HTTP {status_code} response."
            )
        return self.unknown(
            profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
        )


class BodyMarkerProvider(BaseProvider):
    """Provider that decides based on body markers."""

    found_markers: tuple[str, ...] = ()
    not_found_markers: tuple[str, ...] = ()

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body: Any | None = None,
    ) -> ProbeOutcome:
        profile_url = self.profile_url(username)
        if status_code in (404, 410):
            return self.not_found(reason=f"HTTP {status_code} response.")
        found = self.body_contains_any(body, self.found_markers)
        missing = self.body_contains_any(body, self.not_found_markers)
        if missing and not found:
            return self.not_found(reason="Not-found marker matched.", evidence=missing)
        if found and not missing:
            return self.found(
                profile_url=profile_url, reason="Found marker matched.", evidence=found
            )
        if status_code == 200 and not missing and not found:
            # Avoid false positives: unknown unless we have a positive marker.
            return self.unknown(
                profile_url=profile_url, reason="No decisive marker found in 200 response."
            )
        if status_code in (401, 403, 429, 500, 502, 503):
            return self.unknown(
                profile_url=profile_url, reason=f"Ambiguous HTTP {status_code} response."
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify response."
        )


class JsonProvider(BaseProvider):
    """Provider that checks JSON fields."""

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body: Any | None = None,
    ) -> ProbeOutcome:
        profile_url = self.profile_url(username)
        if status_code == 404:
            return self.not_found(reason=f"HTTP {status_code} response.")
        if status_code in (301, 302, 303, 307, 308):
            return self.unknown(
                profile_url=profile_url,
                reason=f"HTTP {status_code} redirect (possible anti-bot or login gate).",
            )
        if status_code in (401, 403, 429, 500, 502, 503):
            return self.unknown(
                profile_url=profile_url, reason=f"Ambiguous HTTP {status_code} response."
            )
        if json_body is not None:
            data = json_body
        else:
            try:
                # json.loads returns None for a valid literal ``null`` (used by
                # Hacker News for missing users), so parse errors are caught
                # separately instead of conflating them with a null payload.
                data = json.loads(body)
            except (TypeError, ValueError):
                return self.unknown(profile_url=profile_url, reason="Response was not valid JSON.")
        return self.evaluate_json(
            username=username, status_code=status_code, data=data, profile_url=profile_url
        )

    def evaluate_json(
        self, *, username: str, status_code: int, data: Any, profile_url: str
    ) -> ProbeOutcome:
        raise NotImplementedError
