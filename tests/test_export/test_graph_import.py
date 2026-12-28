from __future__ import annotations

import json

import pytest

from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType, Evidence
from unforgotten.export.graph_export import export_graph_graphml, export_graph_json
from unforgotten.export.graph_import import (
    import_graph_file,
    import_graph_graphml,
    import_graph_json,
)
from unforgotten.storage.graph import GraphStore


def _seed_store(tmp_path, name="graph.db"):
    store = GraphStore(tmp_path / name)
    root = Entity.create(EntityType.USERNAME, "alice", properties={"note": "root"})
    profile = Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    domain = Entity.create(EntityType.DOMAIN, "github.com", label="github.com")
    store.upsert_entity(root)
    store.upsert_entity(profile)
    store.upsert_entity(domain)
    store.upsert_edge(
        Edge.create(
            root.id,
            profile.id,
            EdgeType.HAS_PROFILE,
            confidence=Confidence.HIGH,
            properties={"provider": "github"},
        )
    )
    store.upsert_edge(Edge.create(profile.id, domain.id, EdgeType.RESOLVES_TO))
    store.add_evidence(
        Evidence.create(
            root.id,
            kind="username_probe",
            summary="ok",
            source="provider:github",
            confidence=Confidence.HIGH,
            raw_ref="https://github.com/alice",
            data={"provider_id": "github"},
        )
    )
    return store, root


def test_json_round_trip_preserves_records(tmp_path):
    source, root = _seed_store(tmp_path, "source.db")
    bundle = export_graph_json(store=source)

    target = GraphStore(tmp_path / "target.db")
    counts = import_graph_json(target, bundle)
    assert counts == {"nodes": 3, "edges": 2, "evidence": 1, "skipped": 0}

    restored = target.get_entity(root.id)
    assert restored is not None
    assert restored.label == "alice"
    assert restored.properties == {"note": "root"}
    assert restored.first_seen == root.first_seen

    edges = target.list_edges(limit=50)
    assert {e.type for e in edges} == {EdgeType.HAS_PROFILE, EdgeType.RESOLVES_TO}
    assert any(e.properties.get("provider") == "github" for e in edges)
    evidence = target.list_evidence(limit=50)
    assert len(evidence) == 1
    assert evidence[0].data == {"provider_id": "github"}
    assert evidence[0].raw_ref == "https://github.com/alice"


def test_graphml_round_trip_preserves_nodes_and_edges(tmp_path):
    source, root = _seed_store(tmp_path, "source.db")
    xml = export_graph_graphml(store=source)

    target = GraphStore(tmp_path / "target.db")
    counts = import_graph_graphml(target, xml)
    assert counts["nodes"] == 3
    assert counts["edges"] == 2
    assert counts["skipped"] == 0

    restored = target.get_entity(root.id)
    assert restored is not None
    assert restored.type == EntityType.USERNAME
    assert restored.properties == {"note": "root"}
    assert any(
        e.type == EdgeType.HAS_PROFILE and e.properties.get("provider") == "github"
        for e in target.list_edges(limit=50)
    )


def test_json_import_skips_invalid_rows(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    payload = {
        "nodes": [
            {"id": "username:ok", "type": "username", "value": "alice", "label": "alice"},
            {"id": "bad:1", "type": "not-a-type", "value": "x"},
            {"id": "bad:2", "type": "domain", "value": ""},
        ],
        "edges": [
            {
                "source_id": "username:ok",
                "target_id": "missing:node",
                "type": "has_profile",
            },
            {
                "source_id": "username:ok",
                "target_id": "username:ok",
                "type": "not-an-edge",
            },
        ],
        "evidence": [
            {"subject_id": "missing:node", "kind": "k", "summary": "s", "source": "src"},
            {"subject_id": "username:ok", "kind": "k", "summary": "s", "source": "src"},
        ],
    }
    counts = import_graph_json(store, payload)
    assert counts["nodes"] == 1
    assert counts["edges"] == 0
    assert counts["evidence"] == 1
    assert counts["skipped"] == 5


def test_json_import_dedupes_repeated_nodes(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    payload = {
        "nodes": [
            {"type": "username", "value": "alice"},
            {"type": "username", "value": "ALICE"},
        ]
    }
    counts = import_graph_json(store, payload)
    assert counts["nodes"] == 2
    assert len(store.list_entities(limit=10)) == 1


def test_import_dry_run_does_not_write(tmp_path):
    target = GraphStore(tmp_path / "target.db")
    payload = {
        "nodes": [{"type": "username", "value": "alice"}],
        "edges": [],
        "evidence": [],
    }
    counts = import_graph_json(target, payload, dry_run=True)
    assert counts["nodes"] == 1
    assert target.list_entities(limit=10) == []


def test_import_rejects_invalid_json(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    with pytest.raises(ValidationError):
        import_graph_json(store, "{not json")
    with pytest.raises(ValidationError):
        import_graph_json(store, {"edges": []})


def test_import_rejects_invalid_graphml(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    with pytest.raises(ValidationError):
        import_graph_graphml(store, "<graphml><broken")
    with pytest.raises(ValidationError):
        import_graph_graphml(store, "<notgraphml></notgraphml>")


def test_import_external_graphml_attr_names(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<graphml xmlns="http://graphml.graphdrawing.org/xmlns">
  <key id="d0" for="node" attr.name="label" attr.type="string"/>
  <key id="d1" for="node" attr.name="type" attr.type="string"/>
  <key id="d2" for="node" attr.name="value" attr.type="string"/>
  <key id="d3" for="edge" attr.name="type" attr.type="string"/>
  <key id="d4" for="edge" attr.name="label" attr.type="string"/>
  <key id="d5" for="edge" attr.name="confidence" attr.type="string"/>
  <graph id="G" edgedefault="directed">
    <node id="n0">
      <data key="d0">alice</data><data key="d1">username</data><data key="d2">alice</data>
    </node>
    <node id="n1">
      <data key="d0">github.com</data><data key="d1">domain</data>
      <data key="d2">github.com</data>
    </node>
    <edge id="e0" source="n0" target="n1">
      <data key="d3">links_to</data><data key="d4">links to</data>
      <data key="d5">high</data>
    </edge>
  </graph>
</graphml>"""
    counts = import_graph_graphml(store, xml)
    assert counts == {"nodes": 2, "edges": 1, "evidence": 0, "skipped": 0}
    edge = store.list_edges(limit=10)[0]
    assert edge.type == EdgeType.LINKS_TO
    assert edge.confidence == Confidence.HIGH


def test_import_graph_file_infers_format(tmp_path):
    source, _root = _seed_store(tmp_path, "source.db")
    json_path = tmp_path / "bundle.json"
    json_path.write_text(json.dumps(export_graph_json(store=source)), encoding="utf-8")
    graphml_path = tmp_path / "bundle.graphml"
    graphml_path.write_text(export_graph_graphml(store=source), encoding="utf-8")

    store = GraphStore(tmp_path / "target.db")
    json_counts = import_graph_file(json_path, store=store)
    assert json_counts["nodes"] == 3
    graphml_counts = import_graph_file(graphml_path, store=store)
    assert graphml_counts["edges"] == 2

    with pytest.raises(ValidationError):
        import_graph_file(tmp_path / "missing.json", store=store)
