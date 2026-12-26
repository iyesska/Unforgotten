from __future__ import annotations

import json

from unforgotten.cli.app import _resolve_format, main
from unforgotten.core.models import (
    Confidence,
    Investigation,
    MatchStatus,
    QueryMethod,
    ScanResult,
    UsernameScan,
)


def _result(username: str = "alice") -> ScanResult:
    return ScanResult(
        username=username,
        provider_id="github",
        provider_name="GitHub",
        category="development",
        site_url="https://github.com",
        profile_url=f"https://github.com/{username}",
        status=MatchStatus.FOUND,
        confidence=Confidence.HIGH,
        reason="mock",
        evidence="",
        method=QueryMethod.JSON_MARKERS,
        http_status=200,
        elapsed_ms=10,
    )


def test_cli_json_lines_streams_results_then_summary(monkeypatch, capsys):
    from unforgotten.core.app import UnforgottenApp

    def fake_scan(self, usernames, **kwargs):
        result = _result(usernames[0])
        callback = kwargs["progress_callback"]
        callback(1, 1, result)
        inv = Investigation(
            id="inv_lines",
            usernames=usernames,
            started_at="2026-01-01T00:00:00+00:00",
            finished_at="2026-01-01T00:00:01+00:00",
            duration_ms=10,
            scans=[UsernameScan(username=usernames[0], results=[result])],
        )
        return inv, {"total_found": 1, "total_checks": 1, "status_counts": {"found": 1}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    code = main(["--no-color", "scan", "alice", "--json-lines", "--no-history"])
    assert code == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    result_lines = [line for line in lines if line.get("type") == "result"]
    summary_lines = [line for line in lines if line.get("type") == "summary"]
    assert len(result_lines) == 1
    assert result_lines[0]["status"] == "found"
    assert result_lines[0]["profile_url"] == "https://github.com/alice"
    assert len(summary_lines) == 1
    assert summary_lines[0]["investigation_id"] == "inv_lines"
    assert summary_lines[0]["summary"]["total_found"] == 1


def test_cli_json_and_json_lines_are_mutually_exclusive(monkeypatch, capsys):
    code = main(["--no-color", "scan", "alice", "--json", "--json-lines", "--no-history"])
    out = capsys.readouterr().out
    assert code == 2
    assert "--json" in out or "json-lines" in out


def test_resolve_format_uses_default_format_when_extension_unknown():
    assert _resolve_format("report.unknown", None, default="md") == "md"
    assert _resolve_format("report.json", None, default="md") == "json"
    assert _resolve_format("report.unknown", "html", default="md") == "html"
