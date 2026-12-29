from __future__ import annotations

import json

import unforgotten.core.app as app_module
from unforgotten.cli.app import main
from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType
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
    profile = graph.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    domain = graph.upsert_entity(Entity.create(EntityType.DOMAIN, "github.com"))
    isolated = graph.upsert_entity(Entity.create(EntityType.USERNAME, "nobody"))
    graph.upsert_edge(
        Edge.create(alice.id, profile.id, EdgeType.HAS_PROFILE, confidence=Confidence.HIGH)
    )
    graph.upsert_edge(Edge.create(profile.id, domain.id, EdgeType.LINKS_TO))
    return graph, alice, domain, isolated


def test_graph_pathfind_cli_json_and_table(monkeypatch, tmp_path, capsys):
    graph, alice, domain, isolated = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "pathfind", "alice", "github.com", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["found"] is True
    assert payload["hops"] == 2
    assert [node["value"] for node in payload["nodes"]][0] == "alice"
    assert payload["nodes"][-1]["value"] == "github.com"

    # Username lookup resolves to the stored entity id; direction reverses traversal.
    code = main(["--no-color", "graph", "pathfind", "github.com", "alice"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Shortest path (2 hops)" in out
    assert "has_profile" in out

    code = main(["--no-color", "graph", "pathfind", "github.com", "alice", "--directed", "--json"])
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["found"] is False
    assert payload["directed"] is True

    code = main(["--no-color", "graph", "pathfind", "alice", "nobody"])
    assert code == 1
    out = capsys.readouterr().out
    assert "No path found" in out

    code = main(["--no-color", "graph", "pathfind", "alice", "missing-person"])
    assert code == 2
    out = capsys.readouterr().out
    assert "Graph entity not found" in out

    code = main(["--no-color", "graph", "pathfind", alice.id, domain.id, "--max-depth", "1"])
    assert code == 1
    assert "within 1 hop" in capsys.readouterr().out
