from __future__ import annotations

import hashlib
import io
import json
import zipfile

import pytest

from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import Edge, EdgeType, Entity, EntityType, Evidence
from unforgotten.export.case_pack import (
    CASE_PACK_SCHEMA,
    build_case_pack_bytes,
    case_pack_filename,
    normalize_case_pack_formats,
    write_case_pack,
)
from unforgotten.export.report_pack import verify_report_pack
from unforgotten.storage.graph import GraphStore


def _seed(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("My Case", description='<b>bold</b> & "quoted"')
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "example.com"))
    profile = store.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    store.upsert_edge(Edge.create(alice.id, case.id, EdgeType.PART_OF_CASE))
    store.upsert_edge(Edge.create(domain.id, case.id, EdgeType.PART_OF_CASE))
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


def test_case_pack_builds_html_md_json_graph_and_manifest(tmp_path):
    store, case, alice, domain, profile = _seed(tmp_path)
    out = tmp_path / "nested" / "case.zip"
    path, manifest = write_case_pack(store, case.id, output=out, formats="html,md")
    assert path == out
    assert out.exists()
    assert manifest["schema"] == CASE_PACK_SCHEMA
    assert manifest["case_id"] == case.id
    assert manifest["case_label"] == "My Case"
    assert manifest["formats"] == ["html", "md"]
    assert manifest["member_count"] == 2
    assert manifest["evidence_count"] == 3

    with zipfile.ZipFile(out) as archive:
        names = set(archive.namelist())
        assert names == {
            "manifest.json",
            "case.json",
            "case.html",
            "case.md",
            "graph.json",
            "graph.graphml",
        }
        disk_manifest = json.loads(archive.read("manifest.json"))
        assert disk_manifest == manifest
        listed = {entry["path"]: entry for entry in manifest["files"]}
        assert set(listed) == names - {"manifest.json"}
        for name, entry in listed.items():
            data = archive.read(name)
            assert entry["size"] == len(data)
            assert entry["sha256"] == hashlib.sha256(data).hexdigest()

        payload = json.loads(archive.read("case.json"))
        assert payload["schema"] == CASE_PACK_SCHEMA
        assert payload["description"] == '<b>bold</b> & "quoted"'
        assert payload["member_count"] == 2
        assert {m["value"] for m in payload["members"]} == {"alice", "example.com"}
        assert payload["evidence_count"] == 3
        assert [row["summary"] for row in payload["evidence"]] == [
            "case opened",
            "dns records",
            "github: found",
        ]
        assert payload["evidence"][2]["subject_label"] == "Alice"
        assert payload["evidence"][2]["subject_type"] == "username"
        assert payload["kinds"] == {
            "case_note": 1,
            "domain_dns": 1,
            "username_probe": 1,
        }
        assert payload["summary"]["case_id"] == case.id
        assert payload["summary"]["member_count"] == 2
        assert payload["summary"]["member_types"] == {"domain": 1, "username": 1}
        assert payload["summary"]["edge_types"] == {
            "has_profile": 1,
            "part_of_case": 2,
        }
        assert payload["summary"]["evidence_kinds"] == {
            "case_note": 1,
            "domain_dns": 1,
            "username_probe": 1,
        }
        assert payload["summary"]["top_members"][0]["label"] == "Alice"
        edge_types = {edge["type"] for edge in payload["edges"]}
        assert {"part_of_case", "has_profile"} <= edge_types
        has_profile = next(edge for edge in payload["edges"] if edge["type"] == "has_profile")
        assert has_profile["source_label"] == "Alice"
        assert has_profile["target_label"] == "GitHub/alice"
        assert has_profile["source_type"] == "username"
        assert has_profile["target_type"] == "profile"
        assert "subgraph" not in payload

        markdown = archive.read("case.md").decode("utf-8")
        assert "# Case: My Case" in markdown
        assert f"- Case id: `{case.id}`" in markdown
        assert "- Members by type: domain=1, username=1" in markdown
        assert "- Relationships by type: has_profile=1, part_of_case=2" in markdown
        assert "- Observed window: 2026-04-01 00:00:00 -> 2026-04-03 00:00:00" in markdown
        assert "- Top connected members: Alice (2 edges, 1 evidence)" in markdown
        assert "## Description" in markdown
        assert "<b>bold</b>" in markdown
        assert "## Members (2)" in markdown
        assert "| Alice | username | alice |" in markdown
        assert "## Relationships (" in markdown
        assert "| Alice | has_profile | GitHub/alice |" in markdown
        assert "## Evidence (3 of 3)" in markdown
        assert "| 2026-04-03 00:00:00 | My Case | case_note | case opened | analyst |" in markdown
        assert "| 2026-04-02 00:00:00 | example.com | domain_dns | dns records | dns |" in markdown

        page = archive.read("case.html").decode("utf-8")
        assert page.startswith("<!doctype html>")
        assert "<h1>My Case</h1>" in page
        assert "&lt;b&gt;bold&lt;/b&gt; &amp; &quot;quoted&quot;" in page
        assert "<b>bold</b>" not in page
        assert "Alice" in page
        assert "Dashboard" in page
        assert "Members by type: domain: 1, username: 1" in page
        assert "Top connected members:" in page
        assert "GitHub/alice" in page
        assert "github: found" in page
        assert "username_probe: 1" in page
        assert "<script>" not in page

        graph = json.loads(archive.read("graph.json"))
        assert graph["root_id"] == case.id
        assert {node["id"] for node in graph["nodes"]} >= {case.id, alice.id, domain.id}
        graphml = archive.read("graph.graphml").decode("utf-8")
        assert "<graphml" in graphml
        assert "GitHub/alice" in graphml or profile.id in graphml

    assert verify_report_pack(out)["ok"] is True


def test_case_pack_formats_depth_and_errors(tmp_path):
    store, case, alice, _domain, _profile = _seed(tmp_path)

    assert normalize_case_pack_formats(None) == ["html", "md"]
    assert normalize_case_pack_formats("markdown,HTML,json") == ["md", "html"]
    assert normalize_case_pack_formats([]) == ["html", "md"]
    assert normalize_case_pack_formats("json") == []
    with pytest.raises(ValidationError):
        normalize_case_pack_formats("md,docx")

    payload, manifest = build_case_pack_bytes(store, case.id, formats="md", depth=1, limit=500)
    assert manifest["formats"] == ["md"]
    assert {entry["path"] for entry in manifest["files"]} == {
        "case.json",
        "case.md",
        "graph.json",
        "graph.graphml",
    }

    payload, manifest = build_case_pack_bytes(store, case.id, formats="json", depth=0, limit=500)
    assert manifest["formats"] == []
    assert {entry["path"] for entry in manifest["files"]} == {
        "case.json",
        "graph.json",
        "graph.graphml",
    }

    with pytest.raises(ValidationError):
        build_case_pack_bytes(store, case.id, formats="nope")
    with pytest.raises(ValueError, match="Case not found"):
        build_case_pack_bytes(store, "case:missing")
    with pytest.raises(ValueError, match="Case not found"):
        build_case_pack_bytes(store, alice.id)

    # depth 0 walks only edges incident to the case (members present as edge endpoints).
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        graph = json.loads(archive.read("graph.json"))
        assert graph["root_id"] == case.id
        assert graph["depth"] == 0
        assert {node["id"] for node in graph["nodes"]} == {case.id}
        assert {edge["type"] for edge in graph["edges"]} == {"part_of_case"}


def test_case_pack_filename_slug():
    class _Case:
        label = "My Case / 2026!"
        value = "x"

    assert case_pack_filename(_Case()) == "my-case-2026-case-pack.zip"

    class _Blank:
        label = ""
        value = ""

    assert case_pack_filename(_Blank()) == "case-case-pack.zip"
