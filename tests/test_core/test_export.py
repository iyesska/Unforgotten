from __future__ import annotations

import json

from unforgotten.core.models import (
    Confidence,
    Investigation,
    MatchStatus,
    QueryMethod,
    ScanResult,
    UsernameScan,
)
from unforgotten.export.engine import ExportEngine


def _investigation() -> Investigation:
    inv = Investigation(
        id="abc123",
        usernames=["alice"],
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
        duration_ms=1000,
    )
    inv.scans.append(
        UsernameScan(
            username="alice",
            results=[
                ScanResult(
                    username="alice",
                    provider_id="github",
                    provider_name="GitHub",
                    category="development",
                    site_url="https://github.com",
                    profile_url="https://github.com/alice",
                    status=MatchStatus.FOUND,
                    confidence=Confidence.HIGH,
                    reason="HTTP 200 response.",
                    evidence="",
                    method=QueryMethod.STATUS_CODE,
                    http_status=200,
                    elapsed_ms=120,
                    checked_at="2026-01-01T00:00:00+00:00",
                )
            ],
        )
    )
    return inv


def test_export_json(tmp_path):
    path = tmp_path / "report.json"
    ExportEngine().export(_investigation(), output=path, fmt="json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["investigation"]["id"] == "abc123"
    assert payload["summary"]["total_found"] == 1


def test_export_csv_html_txt(tmp_path):
    engine = ExportEngine()
    inv = _investigation()
    inv.scans[0].results[0].final_url = "https://github.com/alice"
    csv_path = engine.export(inv, output=tmp_path / "r.csv", fmt="csv")
    html_path = engine.export(inv, output=tmp_path / "r.html", fmt="html")
    txt_path = engine.export(inv, output=tmp_path / "r.txt", fmt="txt")
    csv_text = csv_path.read_text(encoding="utf-8").lower()
    assert "github" in csv_text
    assert "final_url" in csv_text
    assert "https://github.com/alice" in csv_text
    assert "<html" in html_path.read_text(encoding="utf-8").lower()
    assert "UNFORGOTTEN INVESTIGATION REPORT" in txt_path.read_text(encoding="utf-8")


def test_export_txt_uses_real_newlines(tmp_path):
    path = tmp_path / "r.txt"
    ExportEngine().export(_investigation(), output=path, fmt="txt")
    text = path.read_text(encoding="utf-8")
    assert text.startswith("UNFORGOTTEN INVESTIGATION REPORT\n")
    assert "\\n" not in text
    lines = text.splitlines()
    assert len(lines) > 10
    assert any(line.startswith("Username: alice") for line in lines)


def test_export_markdown(tmp_path):
    engine = ExportEngine()
    inv = _investigation()
    inv.scans[0].results[0].final_url = "https://github.com/alice"
    path = engine.export(inv, output=tmp_path / "r.md", fmt="md")
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Unforgotten Investigation Report")
    assert "**Total found:** 1" in text
    assert "| GitHub | development | high | <https://github.com/alice> |" in text
    assert "### alice" in text

    alias_path = engine.export(inv, output=tmp_path / "alias.md", fmt="markdown")
    assert alias_path.read_text(encoding="utf-8") == text
