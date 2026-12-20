from __future__ import annotations

from collections import Counter, defaultdict

from unforgotten.core.models import Confidence, Investigation, MatchStatus, ScanResult


def confidence_score(confidence: Confidence) -> int:
    return {
        Confidence.HIGH: 3,
        Confidence.MEDIUM: 2,
        Confidence.LOW: 1,
        Confidence.NONE: 0,
    }[confidence]


def summarize_investigation(investigation: Investigation) -> dict[str, object]:
    all_results = [result for scan in investigation.scans for result in scan.results]
    found = [r for r in all_results if r.status == MatchStatus.FOUND]
    by_status = Counter(r.status.value for r in all_results)
    by_category = Counter(r.category for r in found)
    by_confidence = Counter(r.confidence.value for r in found)

    per_username: dict[str, dict[str, object]] = {}
    for scan in investigation.scans:
        scan_found = [r for r in scan.results if r.status == MatchStatus.FOUND]
        per_username[scan.username] = {
            "total": len(scan.results),
            "found": len(scan_found),
            "found_high_confidence": sum(1 for r in scan_found if r.confidence == Confidence.HIGH),
            "categories": sorted({r.category for r in scan_found}),
            "platforms": [r.provider_name for r in scan_found],
        }

    # Group exact same username occurrences across the scanned inputs (normalized by lower-case).
    # This is not identity resolution; it's just a convenience grouping.
    normalized_groups: dict[str, list[str]] = defaultdict(list)
    for username in investigation.usernames:
        normalized_groups[username.lower()].append(username)

    duplicates = {key: names for key, names in normalized_groups.items() if len(names) > 1}

    reliability = {
        "high": sum(1 for r in found if r.confidence == Confidence.HIGH),
        "medium": sum(1 for r in found if r.confidence == Confidence.MEDIUM),
        "low": sum(1 for r in found if r.confidence == Confidence.LOW),
    }

    return {
        "total_checks": len(all_results),
        "total_found": len(found),
        "status_counts": dict(by_status),
        "found_by_category": dict(by_category),
        "found_by_confidence": dict(by_confidence),
        "reliability": reliability,
        "per_username": per_username,
        "duplicate_inputs": duplicates,
        "notes": [
            "Matches indicate public profiles using the same username on different platforms.",
            "A username match does not confirm the same real-world person.",
        ],
    }


def rank_results(results: list[ScanResult]) -> list[ScanResult]:
    status_order = {
        MatchStatus.FOUND: 0,
        MatchStatus.UNKNOWN: 1,
        MatchStatus.ERROR: 2,
        MatchStatus.INVALID: 3,
        MatchStatus.NOT_FOUND: 4,
    }
    return sorted(
        results,
        key=lambda r: (
            status_order.get(r.status, 99),
            -confidence_score(r.confidence),
            r.provider_name.lower(),
        ),
    )


def filter_results(
    results: list[ScanResult],
    *,
    status: str | None = None,
    category: str | None = None,
    found_only: bool = False,
    min_confidence: str | None = None,
) -> list[ScanResult]:
    filtered = list(results)
    if found_only:
        filtered = [r for r in filtered if r.status == MatchStatus.FOUND]
    if status:
        wanted = status.strip().lower()
        filtered = [r for r in filtered if r.status.value == wanted]
    if category:
        needle = category.strip().lower()
        filtered = [r for r in filtered if r.category.lower() == needle]
    if min_confidence:
        wanted_score = confidence_score(Confidence(min_confidence.strip().lower()))
        filtered = [r for r in filtered if confidence_score(r.confidence) >= wanted_score]
    return filtered
