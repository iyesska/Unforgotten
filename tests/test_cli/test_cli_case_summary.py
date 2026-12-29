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
    case = graph.create_case("Summary Case", description="summary desc")
    alice = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    domain = graph.upsert_entity(Entity.create(EntityType.DOMAIN, "example.com"))
    graph.add_entity_to_case(case.id, alice.id)
    graph.add_entity_to_case(case.id, domain.id)
    graph.upsert_edge(Edge.create(alice.id, domain.id, EdgeType.LINKS_TO))
    graph.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
            observed_at="2026-05-01T00:00:00+00:00",
        )
    )
    graph.add_evidence(
        Evidence.create(
            domain.id,
            kind="domain_dns",
            summary="dns records",
            source="dns",
            observed_at="2026-05-02T00:00:00+00:00",
        )
    )
    return graph, case, alice, domain


def test_graph_case_summary_cli_json_and_text(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "240")
    graph, case, alice, domain = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "case-summary", case.id, "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["case_id"] == case.id
    assert payload["label"] == "Summary Case"
    assert payload["description"] == "summary desc"
    assert payload["member_count"] == 2
    assert payload["member_types"] == {"domain": 1, "username": 1}
    assert payload["edge_count"] == 3
    assert payload["edge_types"] == {"links_to": 1, "part_of_case": 2}
    assert payload["evidence_count"] == 2
    assert payload["evidence_kinds"] == {"domain_dns": 1, "username_probe": 1}
    assert payload["first_observed"] == "2026-05-01T00:00:00+00:00"
    assert payload["last_observed"] == "2026-05-02T00:00:00+00:00"
    assert [item["id"] for item in payload["top_members"]] == [alice.id, domain.id]

    # Resolves a case by label too.
    code = main(["--no-color", "graph", "case-summary", "Summary Case"])
    assert code == 0
    text = capsys.readouterr().out
    assert f"Case Summary Case ({case.id}): 2 member(s), 3 edge(s), 2 evidence item(s)." in text
    assert "summary desc" in text
    assert "Observed: 2026-05-01T00:00:00+00:00 -> 2026-05-02T00:00:00+00:00" in text
    assert "Members by type" in text
    assert "Evidence by kind" in text
    assert "Top members" in text
    assert "Alice" in text


def test_graph_case_summary_cli_errors(monkeypatch, tmp_path, capsys):
    graph, case, alice, domain = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "graph", "case-summary", "missing-case"])
    assert code == 2
    assert "Graph case not found: missing-case" in capsys.readouterr().out

    code = main(["--no-color", "graph", "case-summary", "alice"])
    assert code == 2
    assert "Graph case not found: alice" in capsys.readouterr().out
