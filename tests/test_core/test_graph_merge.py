from __future__ import annotations

import pytest

from unforgotten.core.graph import (
    Confidence,
    Edge,
    EdgeType,
    Entity,
    EntityType,
    Evidence,
)
from unforgotten.storage.graph import GraphStore


def test_merge_entities_rewrites_edges_and_deletes_duplicate(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    primary = store.upsert_entity(
        Entity.create(EntityType.USERNAME, "alice", properties={"note": "keep"})
    )
    duplicate = store.upsert_entity(
        Entity.create(
            EntityType.USERNAME,
            "alice_old",
            label="Alice Old",
            properties={"note": "old", "legacy": True},
        )
    )
    profile = store.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    case = store.create_case("Case A")
    store.upsert_edge(
        Edge.create(
            duplicate.id,
            profile.id,
            EdgeType.HAS_PROFILE,
            confidence=Confidence.HIGH,
            properties={"src": "dup"},
        )
    )
    store.upsert_edge(Edge.create(duplicate.id, case.id, EdgeType.PART_OF_CASE))
    store.upsert_edge(Edge.create(primary.id, duplicate.id, EdgeType.SAME_HANDLE_AS))
    store.upsert_edge(Edge.create(duplicate.id, duplicate.id, EdgeType.SAME_HANDLE_AS))
    store.upsert_edge(
        Edge.create(primary.id, profile.id, EdgeType.HAS_PROFILE, confidence=Confidence.MEDIUM)
    )
    store.add_evidence(
        Evidence.create(
            duplicate.id,
            kind="profile",
            summary="seeded",
            source="test",
        )
    )

    result = store.merge_entities(primary.id, duplicate.id)

    assert result["primary"]["id"] == primary.id
    assert result["merged_id"] == duplicate.id
    assert result["edges_moved"] == 2
    assert result["edges_dropped"] == 2
    assert result["evidence_moved"] == 1
    assert result["properties_added"] == ["legacy"]
    assert result["primary"]["label"] == "Alice Old"
    props = result["primary"]["properties"]
    assert props["note"] == "keep"
    assert props["legacy"] is True
    assert props["merged_from"] == [duplicate.id]

    assert store.get_entity(duplicate.id) is None
    edges = store.list_edges(limit=100)
    assert all(e.source_id != duplicate.id and e.target_id != duplicate.id for e in edges)
    alice_profile = [e for e in edges if e.source_id == primary.id and e.target_id == profile.id]
    assert len(alice_profile) == 1
    assert alice_profile[0].confidence == Confidence.HIGH
    assert alice_profile[0].properties == {"src": "dup"}
    members = store.case_members(case.id)
    assert [member.id for member in members] == [primary.id]
    assert store.list_evidence(subject_id=duplicate.id) == []
    moved_evidence = store.list_evidence(subject_id=primary.id)
    assert len(moved_evidence) == 1
    assert moved_evidence[0].summary == "seeded"


def test_merge_entities_rejects_invalid_inputs(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    primary = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    with pytest.raises(ValueError, match="itself"):
        store.merge_entities(primary.id, primary.id)
    with pytest.raises(ValueError, match="Entity not found"):
        store.merge_entities("username:missing", primary.id)
    with pytest.raises(ValueError, match="Entity not found"):
        store.merge_entities(primary.id, "username:missing")
