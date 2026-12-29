from __future__ import annotations

import json

import unforgotten.core.app as app_module
from unforgotten.cli.app import main
from unforgotten.core.graph import Edge, EdgeType, Entity, EntityType, Evidence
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
    case = graph.create_case("Search Pack", description="search cli case")
    alice = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    profile = graph.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    graph.add_entity_to_case(case.id, alice.id)
    graph.upsert_edge(
        Edge.create(alice.id, profile.id, EdgeType.HAS_PROFILE, label="github profile")
    )
    graph.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
        )
    )
    return graph, case, alice, profile


def test_graph_search_cli_json_and_text(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "240")
    graph, case, alice, profile = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "search", "github", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["query"] == "github"
    assert payload["counts"] == {"entities": 1, "evidence": 1, "edges": 1}
    assert payload["entities"][0]["id"] == profile.id
    assert payload["evidence"][0]["subject_label"] == "Alice"
    assert payload["edges"][0]["source_label"] == "Alice"
    assert payload["edges"][0]["target_label"] == "GitHub/alice"

    code = main(["--no-color", "graph", "search", "github"])
    assert code == 0
    text = capsys.readouterr().out
    assert "Search 'github': 1 entity(ies), 1 evidence item(s), 1 edge(s)." in text
    assert "Entities" in text
    assert "Evidence" in text
    assert "Edges" in text
    assert "GitHub/alice" in text
    assert "github: found" in text

    code = main(
        [
            "--no-color",
            "graph",
            "search",
            "github",
            "--case",
            "Search Pack",
            "--type",
            "username",
            "--limit",
            "10",
            "--json",
        ]
    )
    assert code == 0
    scoped = json.loads(capsys.readouterr().out)
    assert scoped["case_id"] == case.id
    assert scoped["type"] == "username"
    assert scoped["limit"] == 10
    assert scoped["entities"] == []
    assert scoped["counts"] == {"entities": 0, "evidence": 1, "edges": 1}
    assert [item["summary"] for item in scoped["evidence"]] == ["github: found"]


def test_graph_search_cli_no_matches_and_errors(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "240")
    _graph, case, _alice, _profile = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "search", "zzzz-nothing"])
    assert code == 0
    text = capsys.readouterr().out
    assert "0 entity(ies), 0 evidence item(s), 0 edge(s)" in text
    assert "No search matches." in text

    code = main(["--no-color", "graph", "search", "github", "--type", "bogus"])
    assert code == 2
    assert "Unknown entity type: bogus" in capsys.readouterr().out

    code = main(["--no-color", "graph", "search", "github", "--case", "missing-case"])
    assert code == 2
    assert "Graph case not found: missing-case" in capsys.readouterr().out

    code = main(["--no-color", "graph", "search", "   "])
    assert code == 2
    assert "query is required" in capsys.readouterr().out
