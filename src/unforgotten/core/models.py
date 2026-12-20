from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class MatchStatus(str, Enum):
    """Outcome of a username probe on a platform."""

    FOUND = "found"
    NOT_FOUND = "not_found"
    UNKNOWN = "unknown"
    ERROR = "error"
    INVALID = "invalid"


class Confidence(str, Enum):
    """Confidence level for a probe outcome."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


class QueryMethod(str, Enum):
    """How a provider determines account presence."""

    STATUS_CODE = "status_code"
    BODY_MARKERS = "body_markers"
    JSON_MARKERS = "json_markers"
    REDIRECT = "redirect"
    COMPOSITE = "composite"


@dataclass(frozen=True, slots=True)
class ProviderMetadata:
    """Static metadata describing a platform provider."""

    id: str
    name: str
    category: str
    site_url: str
    profile_url_template: str
    method: QueryMethod
    supports_nsfw: bool = False
    notes: str = ""


@dataclass(frozen=True, slots=True)
class ProbeRequest:
    """HTTP request details produced by a provider."""

    url: str
    method: str = "GET"
    headers: Mapping[str, str] = field(default_factory=dict)
    params: Mapping[str, str] = field(default_factory=dict)
    json_body: Mapping[str, Any] | None = None
    data: Mapping[str, Any] | None = None
    allow_redirects: bool = True


@dataclass(slots=True)
class ProbeOutcome:
    """Normalized result of evaluating a provider response."""

    status: MatchStatus
    confidence: Confidence
    profile_url: str | None = None
    reason: str = ""
    evidence: str = ""


@dataclass(slots=True)
class ScanResult:
    """A single provider result for one username."""

    username: str
    provider_id: str
    provider_name: str
    category: str
    site_url: str
    profile_url: str | None
    status: MatchStatus
    confidence: Confidence
    reason: str
    evidence: str
    method: QueryMethod
    http_status: int | None = None
    elapsed_ms: int | None = None
    checked_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    from_cache: bool = False
    error: str | None = None
    final_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "username": self.username,
            "provider_id": self.provider_id,
            "provider_name": self.provider_name,
            "category": self.category,
            "site_url": self.site_url,
            "profile_url": self.profile_url,
            "status": self.status.value,
            "confidence": self.confidence.value,
            "reason": self.reason,
            "evidence": self.evidence,
            "method": self.method.value,
            "http_status": self.http_status,
            "elapsed_ms": self.elapsed_ms,
            "checked_at": self.checked_at,
            "from_cache": self.from_cache,
            "error": self.error,
            "final_url": self.final_url,
        }


@dataclass(slots=True)
class UsernameScan:
    """All provider results for a single username."""

    username: str
    results: list[ScanResult] = field(default_factory=list)

    @property
    def found(self) -> list[ScanResult]:
        return [r for r in self.results if r.status == MatchStatus.FOUND]

    @property
    def counts(self) -> dict[str, int]:
        totals = {status.value: 0 for status in MatchStatus}
        for result in self.results:
            totals[result.status.value] += 1
        return totals


@dataclass(slots=True)
class Investigation:
    """A complete scan run, possibly spanning multiple usernames."""

    id: str
    usernames: list[str]
    started_at: str
    finished_at: str | None = None
    duration_ms: int | None = None
    scans: list[UsernameScan] = field(default_factory=list)
    requested_platforms: list[str] = field(default_factory=list)
    requested_categories: list[str] = field(default_factory=list)
    options: dict[str, Any] = field(default_factory=dict)

    @property
    def total_results(self) -> int:
        return sum(len(scan.results) for scan in self.scans)

    @property
    def found_results(self) -> list[ScanResult]:
        return [r for scan in self.scans for r in scan.found]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "usernames": self.usernames,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "requested_platforms": self.requested_platforms,
            "requested_categories": self.requested_categories,
            "options": self.options,
            "scans": [
                {
                    "username": scan.username,
                    "counts": scan.counts,
                    "results": [r.to_dict() for r in scan.results],
                }
                for scan in self.scans
            ],
        }
