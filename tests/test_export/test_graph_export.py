from __future__ import annotations

from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType, Evidence
from unforgotten.export.graph_export import (
    export_graph_csv_rows,
    export_graph_graphml,
    export_graph_json,
)
from unforgotten.storage.graph import GraphStore


def _store(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    root = Entity.create(EntityType.USERNAME, "alice")
    profile = Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    store.upsert_entity(root)
    store.upsert_entity(profile)
    store.upsert_edge(
        Edge.create(root.id, profile.id, EdgeType.HAS_PROFILE, confidence=Confidence.HIGH)
    )
    store.add_evidence(
        Evidence.create(
            root.id,
            kind="username_probe",
            summary="ok",
            source="provider:github",
            confidence=Confidence.HIGH,
        )
    )
    return store, root


def test_export_graph_json_full(tmp_path):
    store, _root = _store(tmp_path)
    data = export_graph_json(store=store)
    assert len(data["nodes"]) == 2
    assert len(data["edges"]) == 1
    assert len(data["evidence"]) == 1


def test_export_graph_json_subgraph(tmp_path):
    store, root = _store(tmp_path)
    data = export_graph_json(store=store, root_id=root.id, depth=1)
    assert data["root_id"] == root.id
    assert len(data["nodes"]) >= 2


def test_export_graph_graphml(tmp_path):
    store, _root = _store(tmp_path)
    xml = export_graph_graphml(store=store)
    assert '<?xml version="1.0" encoding="UTF-8"?>' in xml
    assert "<graphml " in xml
    assert "username" in xml
    assert "has_profile" in xml
    assert 'attr.name="properties"' in xml
    assert 'attr.name="first_seen"' in xml


def test_export_graph_csv_rows(tmp_path):
    store, _root = _store(tmp_path)
    rows = export_graph_csv_rows(store=store)
    assert set(rows.keys()) == {"nodes", "edges", "evidence"}
    assert len(rows["nodes"]) == 2
