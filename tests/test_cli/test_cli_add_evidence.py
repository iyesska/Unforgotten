from __future__ import annotations

import json

import unforgotten.core.app as app_module
from unforgotten.cli.app import main
from unforgotten.core.graph import Entity, EntityType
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
    case = graph.create_case("Evidence Case")
    alice = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    graph.add_entity_to_case(case.id, alice.id)
    return graph, case, alice


def test_graph_add_evidence_cli_json_and_text(monkeypatch, tmp_path, capsys):
    graph, case, alice = _setup(monkeypatch, tmp_path)

    code = main(
        [
            "--no-color",
            "graph",
            "add-evidence",
            "alice",
            "--kind",
            "analyst_note",
            "--summary",
            "  manually   verified  ",
            "--source",
            "reviewer",
            "--observed-at",
            "2026-08-01T00:00:00+00:00",
            "--confidence",
            "high",
            "--raw-ref",
            "notes.md",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["subject_id"] == alice.id
    assert payload["kind"] == "analyst_note"
    assert payload["summary"] == "manually verified"
    assert payload["source"] == "reviewer"
    assert payload["confidence"] == "high"
    assert payload["raw_ref"] == "notes.md"
    assert payload["observed_at"] == "2026-08-01T00:00:00+00:00"

    # Case label resolves too; defaults apply.
    code = main(["--no-color", "graph", "add-evidence", "Evidence Case", "--summary", "opened"])
    assert code == 0
    text = capsys.readouterr().out
    assert f"Evidence added to Evidence Case ({case.id}): note - opened" in text
    timeline = graph.timeline(case_id=case.id)
    assert {item["summary"] for item in timeline["items"]} == {"manually verified", "opened"}
    assert timeline["total"] == 2


def test_graph_add_evidence_cli_errors(monkeypatch, tmp_path, capsys):
    graph, case, alice = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "add-evidence", "missing-entity", "--summary", "x"])
    assert code == 2
    assert "Graph subject not found: missing-entity" in capsys.readouterr().out

    code = main(["--no-color", "graph", "add-evidence", "alice", "--summary", "   "])
    assert code == 2
    assert "summary is required" in capsys.readouterr().out

    assert graph.timeline(case_id=case.id)["total"] == 0
