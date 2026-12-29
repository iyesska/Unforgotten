from __future__ import annotations

import json

import unforgotten.core.app as app_module
from unforgotten.cli.app import main
from unforgotten.core.graph import (
    Edge,
    EdgeType,
    Entity,
    EntityType,
    Evidence,
)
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
    alice = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    old = graph.upsert_entity(
        Entity.create(
            EntityType.USERNAME,
            "alice_old",
            label="Alice Old",
            properties={"legacy": True},
        )
    )
    profile = graph.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    case = graph.create_case("Case A")
    graph.upsert_edge(Edge.create(old.id, profile.id, EdgeType.HAS_PROFILE))
    graph.upsert_edge(Edge.create(old.id, case.id, EdgeType.PART_OF_CASE))
    graph.add_evidence(Evidence.create(old.id, kind="profile", summary="seeded", source="test"))
    return graph, alice, old, profile, case


def test_graph_merge_cli_table_and_effects(monkeypatch, tmp_path, capsys):
    graph, alice, old, profile, case = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "merge", "alice", "alice_old"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Merged" in out
    assert "2 edge(s) moved" in out
    assert graph.get_entity(old.id) is None
    primary = graph.get_entity(alice.id)
    assert primary is not None
    assert primary.label == "Alice Old"
    assert primary.properties["legacy"] is True
    assert primary.properties["merged_from"] == [old.id]
    assert [member.id for member in graph.case_members(case.id)] == [alice.id]
    assert len(graph.list_evidence(subject_id=alice.id)) == 1
    assert graph.list_edges(source_id=alice.id, limit=50)


def test_graph_merge_cli_json_and_errors(monkeypatch, tmp_path, capsys):
    graph, alice, old, profile, case = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "merge", alice.id, old.id, "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["primary"]["id"] == alice.id
    assert payload["merged_id"] == old.id
    assert payload["edges_moved"] == 2
    assert payload["evidence_moved"] == 1

    code = main(["--no-color", "graph", "merge", "alice", "ghost"])
    assert code == 2
    assert "Graph entity not found" in capsys.readouterr().out

    code = main(["--no-color", "graph", "merge", "alice", "ALICE"])
    assert code == 2
    assert "same entity" in capsys.readouterr().out

    # Second merge of the same duplicate fails because it was deleted.
    code = main(["--no-color", "graph", "merge", "alice", "alice_old"])
    assert code == 2
    assert "Graph entity not found" in capsys.readouterr().out
    assert graph.get_entity(old.id) is None
