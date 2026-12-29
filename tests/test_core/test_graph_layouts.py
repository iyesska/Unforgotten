from __future__ import annotations

import pytest

from unforgotten.core.graph import Entity, EntityType
from unforgotten.storage.graph import (
    LAYOUT_SCHEMA,
    MAX_LAYOUT_NAME_LENGTH,
    MAX_LAYOUT_POSITIONS,
    GraphStore,
    _normalize_layout_payload,
)


def _payload(root_id: str, **overrides):
    data = {
        "schema": LAYOUT_SCHEMA,
        "root_id": root_id,
        "positions": {
            "username:alice": {"x": 120.25, "y": 240.75},
            "username:bob": {"x": 900, "y": 80},
        },
        "view": {"x": 10, "y": -20, "k": 1.5},
    }
    data.update(overrides)
    return data


def test_layout_store_round_trip_and_overwrite(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    store.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))

    saved = store.save_layout("  Team Layout  ", _payload(alice.id))
    assert saved["name"] == "Team Layout"
    assert saved["schema"] == LAYOUT_SCHEMA
    assert saved["root_id"] == alice.id
    assert saved["positions"]["username:alice"] == {"x": 120.2, "y": 240.8}
    assert saved["positions"]["username:bob"] == {"x": 900, "y": 80}
    assert saved["view"] == {"x": 10, "y": -20, "k": 1.5}
    assert saved["savedAt"]

    fetched = store.get_layout("Team Layout")
    assert fetched == saved
    assert store.get_layout("missing") is None

    updated = store.save_layout(
        "Team Layout",
        {
            "root_id": alice.id,
            "positions": {
                "username:alice": {"x": 5, "y": 7},
                "bad": {"x": "not-a-number", "y": 1},
            },
            "view": {"k": 2},
        },
    )
    assert updated["positions"] == {"username:alice": {"x": 5, "y": 7}}
    assert updated["view"] == {"k": 2}
    listed = store.list_layouts()
    assert len(listed) == 1
    assert listed[0]["name"] == "Team Layout"
    assert listed[0]["node_count"] == 1
    assert listed[0]["schema"] == LAYOUT_SCHEMA


def test_layout_store_lists_filters_and_deletes(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    bob = store.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))
    store.save_layout("Alice A", _payload(alice.id))
    store.save_layout("Alice B", _payload(alice.id))
    store.save_layout("Bob A", _payload(bob.id))

    assert {item["name"] for item in store.list_layouts(root_id=alice.id)} == {
        "Alice A",
        "Alice B",
    }
    assert store.list_layouts(root_id=bob.id)[0]["name"] == "Bob A"
    assert len(store.list_layouts(limit=1)) == 1
    assert store.list_layouts(root_id="username:missing") == []

    assert store.delete_layout("Bob A") is True
    assert store.delete_layout("Bob A") is False
    assert store.get_layout("Bob A") is None
    assert store.list_layouts()

    counts = store.clear()
    assert counts["layouts"] == 2
    assert store.list_layouts() == []


def test_layout_store_validation_errors(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))

    with pytest.raises(KeyError):
        store.save_layout("Orphan", _payload("username:missing"))
    with pytest.raises(ValueError):
        store.save_layout("   ", _payload(alice.id))
    with pytest.raises(ValueError):
        store.save_layout("x" * (MAX_LAYOUT_NAME_LENGTH + 1), _payload(alice.id))
    with pytest.raises(ValueError):
        store.save_layout("bad\nname", _payload(alice.id))
    with pytest.raises(ValueError):
        store.get_layout("")
    with pytest.raises(ValueError):
        store.delete_layout("")

    bad_schema = _payload(alice.id, schema="other/1")
    with pytest.raises(ValueError, match="schema"):
        store.save_layout("Bad schema", bad_schema)

    for bad_root in (None, "", "   ", 7):
        with pytest.raises(ValueError, match="root_id"):
            store.save_layout("Bad root", _payload(bad_root))

    with pytest.raises(ValueError, match="positions"):
        store.save_layout("Empty", _payload(alice.id, positions={}))
    with pytest.raises(ValueError, match="positions"):
        store.save_layout("Bad positions", _payload(alice.id, positions=[]))
    with pytest.raises(ValueError, match="finite"):
        store.save_layout(
            "Infinite", _payload(alice.id, positions={"n": {"x": float("nan"), "y": 1}})
        )
    with pytest.raises(ValueError, match="positions"):
        store.save_layout(
            "Too many",
            _payload(
                alice.id,
                positions={f"n{i}": {"x": 1, "y": 2} for i in range(MAX_LAYOUT_POSITIONS + 1)},
            ),
        )
    with pytest.raises(ValueError, match="view"):
        store.save_layout("Bad view", _payload(alice.id, view=[1, 2]))


def test_normalize_layout_payload_clamps_and_filters():
    normalized = _normalize_layout_payload(
        {
            "root_id": " username:alice ",
            "positions": {
                "a": {"x": 10**12, "y": -(10**12)},
                "b": {"x": True, "y": 2},
                "": {"x": 1, "y": 1},
                "c": "not-a-point",
            },
            "view": {"x": 10**9, "y": "bad", "k": 0},
        }
    )
    assert normalized["root_id"] == "username:alice"
    assert normalized["positions"] == {"a": {"x": 100000.0, "y": -100000.0}}
    assert normalized["view"] == {"x": 100000.0, "k": 0.0}
