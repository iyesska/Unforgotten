from __future__ import annotations

from unforgotten.core.graph import Edge, EdgeType, Entity, EntityType, Evidence
from unforgotten.storage.graph import GraphStore


def _seed(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Timeline Case")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    bob = store.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "example.com"))
    store.upsert_edge(Edge.create(alice.id, case.id, EdgeType.PART_OF_CASE, label="part of case"))
    store.upsert_edge(Edge.create(domain.id, case.id, EdgeType.PART_OF_CASE, label="part of case"))
    rows = [
        (alice.id, "username_probe", "github: found", "2026-01-01T00:00:00+00:00"),
        (domain.id, "domain_dns", "dns records", "2026-01-02T00:00:00+00:00"),
        (alice.id, "username_probe", "gitlab: found", "2026-01-03T00:00:00+00:00"),
        (bob.id, "username_probe", "outside case", "2026-01-04T00:00:00+00:00"),
        (case.id, "case_note", "case opened", "2026-01-05T00:00:00+00:00"),
    ]
    for subject_id, kind, summary, observed_at in rows:
        store.add_evidence(
            Evidence.create(
                subject_id,
                kind=kind,
                summary=summary,
                source="test",
                observed_at=observed_at,
            )
        )
    return store, case, alice, bob, domain


def test_timeline_orders_desc_and_enriches_subjects(tmp_path):
    store, case, alice, bob, domain = _seed(tmp_path)
    result = store.timeline()
    assert result["total"] == 5
    assert result["returned"] == 5
    assert [item["summary"] for item in result["items"]] == [
        "case opened",
        "outside case",
        "gitlab: found",
        "dns records",
        "github: found",
    ]
    first = result["items"][0]
    assert first["subject_id"] == case.id
    assert first["subject_type"] == "case"
    assert first["subject_label"] == "Timeline Case"
    alice_row = next(item for item in result["items"] if item["summary"] == "gitlab: found")
    assert alice_row["subject_label"] == "Alice"
    assert alice_row["subject_type"] == "username"


def test_timeline_scopes_by_subject_case_kind_and_time(tmp_path):
    store, case, alice, bob, domain = _seed(tmp_path)

    by_subject = store.timeline(subject_id=alice.id)
    assert by_subject["total"] == 2
    assert [item["summary"] for item in by_subject["items"]] == ["gitlab: found", "github: found"]

    by_case = store.timeline(case_id=case.id)
    assert by_case["total"] == 4
    summaries = [item["summary"] for item in by_case["items"]]
    assert summaries == ["case opened", "gitlab: found", "dns records", "github: found"]
    assert "outside case" not in summaries

    by_case_kind = store.timeline(case_id=case.id, kind="username_probe")
    assert by_case_kind["total"] == 2
    assert by_case_kind["kinds"] == {"username_probe": 2}

    window = store.timeline(since="2026-01-03T00:00:00+00:00", until="2026-01-04T00:00:00+00:00")
    assert [item["summary"] for item in window["items"]] == ["outside case", "gitlab: found"]

    capped = store.timeline(limit=2)
    assert capped["returned"] == 2
    assert capped["total"] == 5
    assert capped["limit"] == 2
    assert store.timeline(limit=0)["returned"] == 1
    assert store.timeline(limit=50000)["limit"] == 1000

    empty = store.timeline(kind="does_not_exist")
    assert empty["items"] == []
    assert empty["total"] == 0


def test_timeline_empty_store(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    result = store.timeline()
    assert result["items"] == []
    assert result["total"] == 0
    assert result["kinds"] == {}
