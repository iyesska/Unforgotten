from __future__ import annotations

from unforgotten.core.models import (
    Confidence,
    Investigation,
    MatchStatus,
    QueryMethod,
    ScanResult,
    UsernameScan,
)
from unforgotten.intelligence.analysis import rank_results, summarize_investigation


def _result(status: MatchStatus, confidence: Confidence, name: str = "Example") -> ScanResult:
    return ScanResult(
        username="alice",
        provider_id=name.lower(),
        provider_name=name,
        category="social",
        site_url="https://example.com",
        profile_url="https://example.com/alice" if status == MatchStatus.FOUND else None,
        status=status,
        confidence=confidence,
        reason="test",
        evidence="",
        method=QueryMethod.STATUS_CODE,
    )


def test_rank_results_prefers_found_high_confidence():
    results = [
        _result(MatchStatus.NOT_FOUND, Confidence.HIGH, "A"),
        _result(MatchStatus.FOUND, Confidence.MEDIUM, "B"),
        _result(MatchStatus.FOUND, Confidence.HIGH, "C"),
    ]
    ranked = rank_results(results)
    assert [r.provider_name for r in ranked[:2]] == ["C", "B"]


def test_summarize_investigation_counts_found():
    inv = Investigation(id="1", usernames=["alice"], started_at="now")
    inv.scans.append(
        UsernameScan(
            username="alice",
            results=[
                _result(MatchStatus.FOUND, Confidence.HIGH, "GitHub"),
                _result(MatchStatus.NOT_FOUND, Confidence.HIGH, "GitLab"),
            ],
        )
    )
    summary = summarize_investigation(inv)
    assert summary["total_found"] == 1
    assert summary["status_counts"]["found"] == 1
