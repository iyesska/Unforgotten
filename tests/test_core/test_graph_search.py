from __future__ import annotations

import pytest

from unforgotten.core.graph import Edge, EdgeType, Entity, EntityType, Evidence
from unforgotten.storage.graph import GraphStore


def _seed(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case_a = store.create_case("Case A")
    case_b = store.create_case("Case B")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    bob = store.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))
    profile = store.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    provider = store.upsert_entity(Entity.create(EntityType.PROVIDER, "github", label="GitHub"))
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "example.com"))
    store.upsert_edge(Edge.create(alice.id, case_a.id, EdgeType.PART_OF_CASE))
    store.upsert_edge(Edge.create(bob.id, case_b.id, EdgeType.PART_OF_CASE))
    store.upsert_edge(Edge.create(profile.id, case_a.id, EdgeType.PART_OF_CASE))
    store.upsert_edge(
        Edge.create(alice.id, profile.id, EdgeType.HAS_PROFILE, label="github profile")
    )
    store.upsert_edge(
        Edge.create(profile.id, provider.id, EdgeType.FOUND_ON, label="checked on github")
    )
    store.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
            observed_at="2026-06-01T00:00:00+00:00",
        )
    )
    store.add_evidence(
        Evidence.create(
            bob.id,
            kind="username_probe",
            summary="gitlab: found",
            source="provider:gitlab",
            observed_at="2026-06-02T00:00:00+00:00",
        )
    )
    store.add_evidence(
        Evidence.create(
            domain.id,
            kind="domain_dns",
            summary="dns records",
            source="dns",
            observed_at="2026-06-03T00:00:00+00:00",
        )
    )
    store.add_evidence(
        Evidence.create(
            profile.id,
            kind="note",
            summary="profile saved",
            source="analyst",
            observed_at="2026-06-04T00:00:00+00:00",
        )
    )
    return store, case_a, case_b, alice, bob, profile, provider, domain


def test_search_matches_entities_evidence_and_edges(tmp_path):
    store, case_a, case_b, alice, bob, profile, provider, domain = _seed(tmp_path)

    result = store.search("GitHub")
    assert result["query"] == "GitHub"
    assert result["type"] is None
    assert result["case_id"] is None
    assert {e["id"] for e in result["entities"]} == {profile.id, provider.id}
    assert [item["summary"] for item in result["evidence"]] == ["github: found"]
    assert result["evidence"][0]["subject_label"] == "Alice"
    assert result["evidence"][0]["subject_type"] == "username"
    assert {edge["label"] for edge in result["edges"]} == {
        "github profile",
        "checked on github",
    }
    first_edge = next(e for e in result["edges"] if e["label"] == "github profile")
    assert first_edge["source_label"] == "Alice"
    assert first_edge["target_label"] == "GitHub/alice"
    assert first_edge["source_type"] == "username"
    assert first_edge["target_type"] == "profile"
    assert result["counts"] == {"entities": 2, "evidence": 1, "edges": 2}

    found = store.search("found")
    assert found["entities"] == []
    assert {item["summary"] for item in found["evidence"]} == {
        "github: found",
        "gitlab: found",
    }
    assert [item["summary"] for item in found["evidence"]] == [
        "gitlab: found",
        "github: found",
    ]
    # Edge type `found_on` also contains the query.
    assert {edge["type"] for edge in found["edges"]} == {"found_on"}


def test_search_scopes_to_case_and_type(tmp_path):
    store, case_a, case_b, alice, bob, profile, provider, domain = _seed(tmp_path)

    scoped = store.search("github", case_id=case_a.id)
    assert scoped["case_id"] == case_a.id
    assert {e["id"] for e in scoped["entities"]} == {profile.id}
    assert [item["summary"] for item in scoped["evidence"]] == ["github: found"]
    assert {edge["label"] for edge in scoped["edges"]} == {
        "github profile",
        "checked on github",
    }

    found_a = store.search("found", case_id=case_a.id)
    assert [item["summary"] for item in found_a["evidence"]] == ["github: found"]
    found_b = store.search("found", case_id=case_b.id)
    assert [item["summary"] for item in found_b["evidence"]] == ["gitlab: found"]
    assert store.search("github", case_id="case:missing")["counts"] == {
        "entities": 0,
        "evidence": 0,
        "edges": 0,
    }

    typed = store.search("github", entity_type="username")
    assert typed["type"] == "username"
    assert typed["entities"] == []
    assert [item["summary"] for item in typed["evidence"]] == ["github: found"]
    assert [edge["label"] for edge in typed["edges"]] == ["github profile"]

    typed_profile = store.search("github", entity_type="profile")
    assert {e["id"] for e in typed_profile["entities"]} == {profile.id}
    assert typed_profile["evidence"] == []

    limited = store.search("github", limit=1)
    assert limited["counts"] == {"entities": 1, "evidence": 1, "edges": 1}
    assert store.search("github", limit=0)["limit"] == 1
    assert store.search("github", limit=9999)["limit"] == 200

    with pytest.raises(ValueError, match="query is required"):
        store.search("   ")
    with pytest.raises(ValueError):
        store.search("github", entity_type="bogus")


def test_search_no_matches(tmp_path):
    store, case_a, case_b, alice, bob, profile, provider, domain = _seed(tmp_path)
    empty = store.search("zzzz-nothing")
    assert empty["entities"] == []
    assert empty["evidence"] == []
    assert empty["edges"] == []
    assert empty["counts"] == {"entities": 0, "evidence": 0, "edges": 0}
