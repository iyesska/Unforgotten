from __future__ import annotations

import json
import zipfile

from unforgotten.cli.app import main
from unforgotten.core.graph import Entity, EntityType
from unforgotten.core.models import (
    Confidence,
    Investigation,
    MatchStatus,
    QueryMethod,
    ScanResult,
    UsernameScan,
)


def _setup_stores(monkeypatch, tmp_path):
    import unforgotten.core.app as app_module
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    inv = Investigation(
        id="inv_pack",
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
                    reason="mock",
                    evidence="ok",
                    method=QueryMethod.JSON_MARKERS,
                    http_status=200,
                    elapsed_ms=1,
                    checked_at="2026-01-01T00:00:00+00:00",
                )
            ],
        )
    )
    history.save(inv)
    graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    return history, graph


def test_cli_report_pack_and_verify(monkeypatch, tmp_path, capsys):
    _history, _graph = _setup_stores(monkeypatch, tmp_path)
    out = tmp_path / "pack.zip"

    code = main(
        [
            "--no-color",
            "report",
            "pack",
            "--output",
            str(out),
            "--formats",
            "html,md,json",
            "--username",
            "alice",
            "--depth",
            "1",
        ]
    )
    assert code == 0
    msg = capsys.readouterr().out
    assert "Report pack created" in msg

    with zipfile.ZipFile(out) as archive:
        names = set(archive.namelist())
        assert {"manifest.json", "investigation.json", "report.html", "report.md"} <= names
        assert {"graph.json", "graph.graphml"} <= names
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["investigation_id"] == "inv_pack"

    code = main(["--no-color", "report", "verify", str(out)])
    assert code == 0
    verified = capsys.readouterr().out
    assert "Report pack OK" in verified
    assert "5 files verified" in verified

    code = main(["--no-color", "report", "verify", str(out), "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["files"] == 5

    # Tamper with the pack and ensure verify fails with exit code 1.
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(out) as source, zipfile.ZipFile(tampered, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "report.md":
                data = data + b"\n<!-- tampered -->"
            target.writestr(item, data)
    code = main(["--no-color", "report", "verify", str(tampered)])
    assert code == 1
    failed = capsys.readouterr().out
    assert "Report pack FAILED" in failed
    assert "report.md" in failed

    code = main(["--no-color", "report", "verify", str(tampered), "--json"])
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False


def test_cli_report_pack_rejects_bad_inputs(monkeypatch, tmp_path, capsys):
    _history, _graph = _setup_stores(monkeypatch, tmp_path)
    out = tmp_path / "pack.zip"

    code = main(
        [
            "--no-color",
            "report",
            "pack",
            "--output",
            str(out),
            "--formats",
            "docx",
        ]
    )
    assert code == 2

    code = main(
        [
            "--no-color",
            "report",
            "pack",
            "--output",
            str(out),
            "--username",
            "nobody",
        ]
    )
    assert code == 2

    code = main(["--no-color", "report", "verify", str(tmp_path / "missing.zip")])
    assert code == 2
