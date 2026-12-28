from __future__ import annotations

import json
import zipfile

import pytest

from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType
from unforgotten.core.models import (
    Confidence as ScanConfidence,
)
from unforgotten.core.models import (
    Investigation,
    MatchStatus,
    QueryMethod,
    ScanResult,
    UsernameScan,
)
from unforgotten.export.report_pack import (
    REPORT_PACK_SCHEMA,
    build_report_pack,
    normalize_pack_formats,
    verify_report_pack,
)
from unforgotten.storage.graph import GraphStore


def _investigation() -> Investigation:
    inv = Investigation(
        id="pack123",
        usernames=["alice"],
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
        duration_ms=1000,
    )
    inv.scans.append(
        UsernameScan(
            username="alice",
            results=[
                ScanResult(
                    username="alice",
                    provider_id="github",
                    provider_name="GitHub",
                    category="development",
                    site_url="https://github.com",
                    profile_url="https://github.com/alice",
                    status=MatchStatus.FOUND,
                    confidence=ScanConfidence.HIGH,
                    reason="HTTP 200 response.",
                    evidence="",
                    method=QueryMethod.STATUS_CODE,
                    http_status=200,
                    elapsed_ms=120,
                    checked_at="2026-01-01T00:00:00+00:00",
                )
            ],
        )
    )
    return inv


def test_report_pack_build_and_verify(tmp_path):
    out = tmp_path / "pack.zip"
    build_report_pack(_investigation(), output=out, formats="html,md,txt")
    assert out.exists()

    with zipfile.ZipFile(out) as archive:
        names = set(archive.namelist())
        assert {
            "manifest.json",
            "investigation.json",
            "report.html",
            "report.md",
            "report.txt",
        } <= names
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["schema"] == REPORT_PACK_SCHEMA
        assert manifest["investigation_id"] == "pack123"
        assert manifest["formats"] == ["html", "md", "txt"]
        listed = {entry["path"] for entry in manifest["files"]}
        assert listed == names - {"manifest.json"}
        payload = json.loads(archive.read("investigation.json"))
        assert payload["investigation"]["id"] == "pack123"
        assert payload["summary"]["total_found"] == 1

    result = verify_report_pack(out)
    assert result["ok"] is True
    assert result["files"] == 4
    assert result["investigation_id"] == "pack123"
    assert result["mismatches"] == []


def test_report_pack_with_graph_bundle(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    root = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    profile = store.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    store.upsert_edge(
        Edge.create(root.id, profile.id, EdgeType.HAS_PROFILE, confidence=Confidence.HIGH)
    )

    out = tmp_path / "pack.zip"
    build_report_pack(_investigation(), output=out, graph=store, root_id=root.id, depth=1)
    with zipfile.ZipFile(out) as archive:
        assert "graph.json" in archive.namelist()
        assert "graph.graphml" in archive.namelist()
        graph = json.loads(archive.read("graph.json"))
        assert graph["root_id"] == root.id
        assert any(n["value"] == "alice" for n in graph["nodes"])
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["graph_root_id"] == root.id
    assert verify_report_pack(out)["ok"] is True


def test_report_pack_verify_detects_tampering(tmp_path):
    out = tmp_path / "pack.zip"
    build_report_pack(_investigation(), output=out)

    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(out) as source, zipfile.ZipFile(tampered, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "report.html":
                data = data + b"<!-- tampered -->"
            target.writestr(item, data)

    result = verify_report_pack(tampered)
    assert result["ok"] is False
    assert any("report.html" in item for item in result["mismatches"])


def test_report_pack_verify_rejects_bad_archives(tmp_path):
    missing = tmp_path / "missing.zip"
    with pytest.raises(ValidationError):
        verify_report_pack(missing)

    broken = tmp_path / "broken.zip"
    broken.write_bytes(b"not a zip file")
    with pytest.raises(ValidationError):
        verify_report_pack(broken)

    no_manifest = tmp_path / "no_manifest.zip"
    with zipfile.ZipFile(no_manifest, "w") as archive:
        archive.writestr("report.html", "<html></html>")
    with pytest.raises(ValidationError):
        verify_report_pack(no_manifest)

    bad_manifest = tmp_path / "bad_manifest.zip"
    with zipfile.ZipFile(bad_manifest, "w") as archive:
        archive.writestr("manifest.json", "{not json")
    with pytest.raises(ValidationError):
        verify_report_pack(bad_manifest)


def test_normalize_pack_formats():
    assert normalize_pack_formats(None) == ["html", "md"]
    assert normalize_pack_formats("md,html,json,markdown") == ["md", "html"]
    assert normalize_pack_formats([]) == ["html", "md"]
    with pytest.raises(ValidationError):
        normalize_pack_formats("md,docx")
