from __future__ import annotations

import pytest

from unforgotten.core.graph import Confidence, Entity, EntityType, Evidence
from unforgotten.storage.graph import GraphStore


def _store(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    record = store.add_evidence(
        Evidence.create(
            alice.id,
            kind="note",
            summary="first look",
            source="analyst",
            observed_at="2026-05-01T00:00:00+00:00",
            confidence=Confidence.LOW,
            raw_ref="notes.md",
            data={"n": 1},
        )
    )
    return store, alice, record


def test_store_update_evidence_moves_id_and_preserves_fields(tmp_path):
    store, alice, record = _store(tmp_path)
    assert store.get_evidence(record.id) == record

    updated = store.update_evidence(record.id, summary="  second   look ")
    assert updated.summary == "second look"
    assert updated.id != record.id
    assert updated.subject_id == alice.id
    assert updated.kind == "note"
    assert updated.source == "analyst"
    assert updated.observed_at == "2026-05-01T00:00:00+00:00"
    assert updated.confidence == Confidence.LOW
    assert updated.raw_ref == "notes.md"
    assert updated.data == {"n": 1}
    assert store.get_evidence(record.id) is None
    assert store.get_evidence(updated.id) == updated
    assert [item.id for item in store.list_evidence(subject_id=alice.id)] == [updated.id]


def test_store_update_evidence_all_fields_and_noop(tmp_path):
    store, _, record = _store(tmp_path)
    same = store.update_evidence(record.id)
    assert same.id == record.id
    assert store.get_evidence(record.id).summary == "first look"

    edited = store.update_evidence(
        record.id,
        kind="image",
        summary="screenshot",
        source="tool",
        observed_at="2026-06-02T03:04:05+00:00",
        confidence=Confidence.HIGH,
        raw_ref="shot.png",
        data={"w": 1920},
    )
    assert edited.kind == "image"
    assert edited.summary == "screenshot"
    assert edited.source == "tool"
    assert edited.observed_at == "2026-06-02T03:04:05+00:00"
    assert edited.confidence == Confidence.HIGH
    assert edited.raw_ref == "shot.png"
    assert edited.data == {"w": 1920}
    assert store.get_evidence(record.id) is None
    assert store.get_evidence(edited.id) == edited


def test_store_update_evidence_validation(tmp_path):
    store, _, record = _store(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        store.update_evidence("ev:missing", summary="x")
    with pytest.raises(ValueError, match="summary"):
        store.update_evidence(record.id, summary="   ")
    with pytest.raises(ValueError, match="kind"):
        store.update_evidence(record.id, kind="  ")
    with pytest.raises(ValueError, match="source"):
        store.update_evidence(record.id, source="")
    assert store.get_evidence(record.id) == record


def test_store_delete_evidence(tmp_path):
    store, _, record = _store(tmp_path)
    assert store.delete_evidence("ev:missing") is False
    assert store.delete_evidence(record.id) is True
    assert store.get_evidence(record.id) is None
    assert store.delete_evidence(record.id) is False
    assert store.list_evidence() == []
