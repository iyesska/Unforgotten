from __future__ import annotations

import pytest

from unforgotten.core.graph import Edge, EdgeType, Entity, EntityType, Evidence
from unforgotten.storage.graph import GraphStore


def _seed(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Metrics Case", description="metrics body")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "example.com"))
    profile = store.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    store.add_entity_to_case(case.id, alice.id)
    store.add_entity_to_case(case.id, domain.id)
    store.upsert_edge(Edge.create(alice.id, profile.id, EdgeType.HAS_PROFILE))
    store.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
            observed_at="2026-04-01T00:00:00+00:00",
        )
    )
    store.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="gitlab: found",
            source="provider:gitlab",
            observed_at="2026-04-04T00:00:00+00:00",
        )
    )
    store.add_evidence(
        Evidence.create(
            domain.id,
            kind="domain_dns",
            summary="dns records",
            source="dns",
            observed_at="2026-04-02T00:00:00+00:00",
        )
    )
    store.add_evidence(
        Evidence.create(
            case.id,
            kind="case_note",
            summary="case opened",
            source="analyst",
            observed_at="2026-04-03T00:00:00+00:00",
        )
    )
    return store, case, alice, domain, profile


def test_case_metrics_aggregates_members_edges_evidence(tmp_path):
    store, case, alice, domain, profile = _seed(tmp_path)
    summary = store.case_metrics(case.id)
    assert summary["case_id"] == case.id
    assert summary["label"] == "Metrics Case"
    assert summary["description"] == "metrics body"
    assert summary["member_count"] == 2
    assert summary["member_types"] == {"domain": 1, "username": 1}
    assert summary["edge_count"] == 3
    assert summary["edge_types"] == {"has_profile": 1, "part_of_case": 2}
    assert summary["evidence_count"] == 4
    assert summary["evidence_kinds"] == {
        "case_note": 1,
        "domain_dns": 1,
        "username_probe": 2,
    }
    assert summary["first_observed"] == "2026-04-01T00:00:00+00:00"
    assert summary["last_observed"] == "2026-04-04T00:00:00+00:00"

    top = summary["top_members"]
    assert [item["id"] for item in top] == [alice.id, domain.id]
    assert top[0] == {
        "id": alice.id,
        "type": "username",
        "label": "Alice",
        "value": "alice",
        "edges": 2,
        "evidence": 2,
    }
    assert top[1]["edges"] == 1
    assert top[1]["evidence"] == 1
    assert profile.id not in {item["id"] for item in top}


def test_case_metrics_empty_case_and_errors(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Empty Case")
    summary = store.case_metrics(case.id)
    assert summary["member_count"] == 0
    assert summary["member_types"] == {}
    assert summary["edge_count"] == 0
    assert summary["edge_types"] == {}
    assert summary["evidence_count"] == 0
    assert summary["evidence_kinds"] == {}
    assert summary["first_observed"] is None
    assert summary["last_observed"] is None
    assert summary["top_members"] == []

    user = store.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))
    with pytest.raises(ValueError, match="Case not found"):
        store.case_metrics(user.id)
    with pytest.raises(ValueError, match="Case not found"):
        store.case_metrics("case:missing")
