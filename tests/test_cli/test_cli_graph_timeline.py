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
    case = graph.create_case("Case T")
    alice = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    bob = graph.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))
    domain = graph.upsert_entity(Entity.create(EntityType.DOMAIN, "example.com"))
    graph.upsert_edge(Edge.create(alice.id, case.id, EdgeType.PART_OF_CASE, label="part of case"))
    graph.upsert_edge(Edge.create(domain.id, case.id, EdgeType.PART_OF_CASE, label="part of case"))
    graph.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
            observed_at="2026-02-01T10:00:00+00:00",
        )
    )
    graph.add_evidence(
        Evidence.create(
            domain.id,
            kind="domain_dns",
            summary="dns records",
            source="dns",
            observed_at="2026-02-02T10:00:00+00:00",
        )
    )
    graph.add_evidence(
        Evidence.create(
            bob.id,
            kind="username_probe",
            summary="bob outside case",
            source="provider:gitlab",
            observed_at="2026-02-03T10:00:00+00:00",
        )
    )
    return graph, case, alice, bob, domain


def test_graph_timeline_cli_table_and_json(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "220")
    graph, case, alice, bob, domain = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "timeline"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Evidence timeline (3 of 3)" in out
    assert "bob outside case" in out
    assert "dns records" in out
    # newest first
    assert out.index("bob outside case") < out.index("dns records") < out.index("github: found")

    code = main(
        [
            "--no-color",
            "graph",
            "timeline",
            "--username",
            "alice",
            "--kind",
            "username_probe",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 1
    assert payload["username"] == "alice"
    assert payload["kind"] == "username_probe"
    assert payload["items"][0]["summary"] == "github: found"
    assert payload["items"][0]["subject_label"] == "Alice"
    assert payload["items"][0]["subject_type"] == "username"

    code = main(["--no-color", "graph", "timeline", "--case", case.id, "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    summaries = [item["summary"] for item in payload["items"]]
    assert summaries == ["dns records", "github: found"]
    assert payload["case_id"] == case.id

    code = main(["--no-color", "graph", "timeline", "--kind", "nope"])
    assert code == 0
    assert "No evidence timeline entries found." in capsys.readouterr().out


def test_graph_timeline_cli_errors(monkeypatch, tmp_path, capsys):
    graph, case, alice, bob, domain = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "timeline", "--username", "ghost"])
    assert code == 2
    assert "Graph entity not found: ghost" in capsys.readouterr().out

    code = main(["--no-color", "graph", "timeline", "--case", "case:missing"])
    assert code == 2
    assert "Graph case not found: case:missing" in capsys.readouterr().out

    code = main(
        [
            "--no-color",
            "graph",
            "timeline",
            "--since",
            "2030-01-01T00:00:00+00:00",
            "--limit",
            "5",
        ]
    )
    assert code == 0
    assert "No evidence timeline entries found." in capsys.readouterr().out
