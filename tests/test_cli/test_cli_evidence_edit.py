from __future__ import annotations

import json

import unforgotten.core.app as app_module
from unforgotten.cli.app import main
from unforgotten.core.graph import Confidence, Entity, EntityType, Evidence
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.history import HistoryStore


def _setup(monkeypatch, tmp_path):
    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)
    alice = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    record = graph.add_evidence(
        Evidence.create(
            alice.id,
            kind="note",
            summary="first look",
            source="analyst",
            observed_at="2026-05-01T00:00:00+00:00",
            confidence=Confidence.LOW,
            data={"n": 1},
        )
    )
    return graph, alice, record


def test_graph_edit_evidence_cli_json_and_text(monkeypatch, tmp_path, capsys):
    graph, _, record = _setup(monkeypatch, tmp_path)

    code = main(
        [
            "--no-color",
            "graph",
            "edit-evidence",
            record.id,
            "--summary",
            "  second   look ",
            "--confidence",
            "high",
            "--source",
            "reviewer",
            "--raw-ref",
            "notes.md",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["id"] != record.id
    assert payload["summary"] == "second look"
    assert payload["confidence"] == "high"
    assert payload["source"] == "reviewer"
    assert payload["raw_ref"] == "notes.md"
    assert payload["kind"] == "note"
    assert payload["data"] == {"n": 1}
    assert payload["observed_at"] == "2026-05-01T00:00:00+00:00"
    assert graph.get_evidence(record.id) is None
    new_id = payload["id"]

    code = main(
        ["--no-color", "graph", "edit-evidence", new_id, "--kind", "image", "--summary", "shot"]
    )
    assert code == 0
    text = capsys.readouterr().out
    assert f"Evidence updated: {new_id}" not in text
    assert "(id changed from " in text
    assert " - image: shot" in text


def test_graph_delete_evidence_cli_text_and_json(monkeypatch, tmp_path, capsys):
    graph, _, first = _setup(monkeypatch, tmp_path)
    second = graph.add_evidence(
        Evidence.create(first.subject_id, kind="note", summary="second", source="analyst")
    )

    code = main(["--no-color", "graph", "delete-evidence", first.id])
    assert code == 0
    assert f"Evidence deleted: {first.id} (note - first look)" in capsys.readouterr().out
    assert graph.get_evidence(first.id) is None

    code = main(["--no-color", "graph", "delete-evidence", second.id, "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"ok": True, "id": second.id, "deleted": True}
    assert graph.list_evidence() == []


def test_graph_evidence_edit_cli_errors(monkeypatch, tmp_path, capsys):
    graph, _, record = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "edit-evidence", "ev:missing", "--summary", "x"])
    assert code == 2
    assert "Evidence not found: ev:missing" in capsys.readouterr().out

    code = main(["--no-color", "graph", "delete-evidence", "ev:missing"])
    assert code == 2
    assert "Evidence not found: ev:missing" in capsys.readouterr().out

    code = main(["--no-color", "graph", "edit-evidence", record.id, "--summary", "   "])
    assert code == 2
    assert "summary is required" in capsys.readouterr().out
    assert graph.get_evidence(record.id) == record
