from __future__ import annotations

from unforgotten.core.graph import (
    Confidence,
    Edge,
    EdgeType,
    Entity,
    EntityType,
    Evidence,
    entity_id,
    normalize_entity_value,
)
from unforgotten.storage.graph import GraphStore


def test_normalize_entity_value_username_and_domain():
    assert normalize_entity_value(EntityType.USERNAME, "  Alice_Dev  ") == "alice_dev"
    assert normalize_entity_value(EntityType.DOMAIN, "Example.COM ") == "example.com"
    assert (
        normalize_entity_value(EntityType.URL, "https://example.com/path/")
        == "https://example.com/path"
    )


def test_entity_id_is_deterministic():
    a = entity_id(EntityType.USERNAME, "alice")
    b = entity_id(EntityType.USERNAME, "  ALICE ")
    c = entity_id(EntityType.USERNAME, "bob")
    assert a == b
    assert a != c
    assert a.startswith("username:")


def test_graph_store_upsert_and_subgraph(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    root = Entity.create(EntityType.USERNAME, "alice", label="alice")
    profile = Entity.create(
        EntityType.PROFILE,
        "https://github.com/alice",
        label="GitHub/alice",
        properties={"provider_id": "github", "username": "alice"},
    )
    provider = Entity.create(EntityType.PROVIDER, "github", label="GitHub")

    store.upsert_entity(root)
    store.upsert_entity(profile)
    store.upsert_entity(provider)

    edge = Edge.create(
        root.id, profile.id, EdgeType.HAS_PROFILE, label="has profile", confidence=Confidence.HIGH
    )
    edge2 = Edge.create(profile.id, provider.id, EdgeType.FOUND_ON, label="found on")
    store.upsert_edge(edge)
    store.upsert_edge(edge2)

    ev = Evidence.create(
        profile.id,
        kind="http_probe",
        summary="GitHub profile returned 200",
        source="provider:github",
        confidence=Confidence.HIGH,
        data={"status_code": 200, "url": "https://github.com/alice"},
    )
    store.add_evidence(ev)

    got = store.get_entity(root.id)
    assert got is not None
    assert got.value == "alice"

    graph = store.subgraph(root.id, depth=2)
    node_ids = {n["id"] for n in graph["nodes"]}
    edge_types = {e["type"] for e in graph["edges"]}
    assert root.id in node_ids
    assert profile.id in node_ids
    assert provider.id in node_ids
    assert "has_profile" in edge_types
    assert "found_on" in edge_types
    assert len(graph["evidence"]) == 1
    assert graph["evidence"][0]["subject_id"] == profile.id

    evidence = store.list_evidence(subject_id=profile.id)
    assert len(evidence) == 1
    assert evidence[0].data["status_code"] == 200

    deleted = store.clear()
    assert deleted["nodes"] == 3
    assert store.list_entities(limit=10) == []
    assert store.list_edges(limit=10) == []
    assert store.list_evidence(limit=10) == []


def test_graph_store_cases(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Investigation Alpha", description="test case")
    assert case.type.value == "case"
    assert case.label == "Investigation Alpha"
    got = store.get_case(case.id)
    assert got is not None
    assert got.id == case.id
    cases = store.list_cases()
    assert len(cases) == 1
    assert cases[0].id == case.id


def test_graph_store_attach_entity_to_case(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Case A")
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "github.com", label="github.com"))
    edge = store.add_entity_to_case(case.id, domain.id, run_id="run-1")
    assert edge.type.value == "part_of_case"
    assert edge.source_id == domain.id
    assert edge.target_id == case.id
    sg = store.subgraph(case.id, depth=1)
    ids = {n["id"] for n in sg["nodes"]}
    assert case.id in ids
    assert domain.id in ids

    members = store.case_members(case.id)
    assert [m.id for m in members] == [domain.id]
    assert store.case_member_count(case.id) == 1

    removed = store.remove_entity_from_case(case.id, domain.id)
    assert removed == 1
    assert store.case_members(case.id) == []
    assert store.case_member_count(case.id) == 0
    sg2 = store.subgraph(case.id, depth=1)
    assert not any(
        e["type"] == "part_of_case" and e["source_id"] == domain.id for e in sg2["edges"]
    )


def test_graph_store_search_entities(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="alice"))
    store.upsert_entity(Entity.create(EntityType.DOMAIN, "github.com", label="github.com"))
    hits = store.list_entities(search="git")
    assert len(hits) == 1
    assert hits[0].type == EntityType.DOMAIN
