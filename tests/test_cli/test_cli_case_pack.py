from __future__ import annotations

import json
import zipfile

import unforgotten.core.app as app_module
from unforgotten.cli.app import main
from unforgotten.core.graph import Edge, EdgeType, Entity, EntityType, Evidence
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.history import HistoryStore


def _setup(monkeypatch, tmp_path):
    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)
    case = graph.create_case("Case Pack", description="CLI pack case")
    alice = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    domain = graph.upsert_entity(Entity.create(EntityType.DOMAIN, "example.com"))
    graph.upsert_edge(Edge.create(alice.id, case.id, EdgeType.PART_OF_CASE))
    graph.upsert_edge(Edge.create(domain.id, case.id, EdgeType.PART_OF_CASE))
    graph.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
            observed_at="2026-05-01T00:00:00+00:00",
        )
    )
    graph.add_evidence(
        Evidence.create(
            domain.id,
            kind="domain_dns",
            summary="dns records",
            source="dns",
            observed_at="2026-05-02T00:00:00+00:00",
        )
    )
    return graph, case, alice, domain


def test_graph_case_pack_cli_json_and_text(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "240")
    graph, case, alice, domain = _setup(monkeypatch, tmp_path)
    out = tmp_path / "pack" / "case.zip"

    code = main(["--no-color", "graph", "case-pack", case.id, "--output", str(out), "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["path"] == str(out)
    assert payload["schema"] == "unforgotten.case-pack/1"
    assert payload["case_id"] == case.id
    assert payload["member_count"] == 2
    assert payload["evidence_count"] == 2
    assert {entry["path"] for entry in payload["files"]} == {
        "case.json",
        "case.html",
        "case.md",
        "graph.json",
        "graph.graphml",
    }
    with zipfile.ZipFile(out) as archive:
        assert "manifest.json" in archive.namelist()
        assert "github: found" in archive.read("case.html").decode("utf-8")

    # Resolves a case by label too, and honours --formats / --depth / --limit.
    out2 = tmp_path / "case-md.zip"
    code = main(
        [
            "--no-color",
            "graph",
            "case-pack",
            "Case Pack",
            "--output",
            str(out2),
            "--formats",
            "md",
            "--depth",
            "1",
            "--limit",
            "100",
        ]
    )
    assert code == 0
    text = capsys.readouterr().out
    assert f"Case pack created: {out2}" in text
    assert "2 member(s)" in text
    assert "2 evidence item(s)" in text
    with zipfile.ZipFile(out2) as archive:
        names = set(archive.namelist())
        assert "case.md" in names
        assert "case.html" not in names


def test_graph_case_pack_cli_output_dir_retention(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "240")
    graph, case, alice, domain = _setup(monkeypatch, tmp_path)
    folder = tmp_path / "retained"

    paths = []
    for index in range(3):
        code = main(
            [
                "--no-color",
                "graph",
                "case-pack",
                case.id,
                "--output-dir",
                str(folder),
                "--keep",
                "2",
                "--json",
            ]
        )
        assert code == 0
        payload = json.loads(capsys.readouterr().out)
        paths.append(payload["path"])
        assert payload["keep"] == 2
        assert [entry["path"] for entry in payload["files"]] == sorted(
            entry["path"] for entry in payload["files"]
        )
        if index == 0:
            assert payload["pruned"] == []
        elif index == 1:
            assert payload["pruned"] == []
        else:
            assert payload["pruned"] == [paths[0]]

    remaining = sorted(p.name for p in folder.iterdir())
    assert len(remaining) == 2
    assert all(name.endswith(".zip") and name.startswith("case-pack-") for name in remaining)

    code = main(
        [
            "--no-color",
            "graph",
            "case-pack",
            case.id,
            "--output-dir",
            str(folder),
            "--keep",
            "2",
        ]
    )
    assert code == 0
    text = capsys.readouterr().out
    assert "Case pack created:" in text
    assert "Pruned 1 old case pack(s) for Case Pack." in text
    assert len(list(folder.iterdir())) == 2

    code = main(
        [
            "--no-color",
            "graph",
            "case-pack",
            case.id,
            "--output-dir",
            str(folder),
            "--keep",
            "0",
        ]
    )
    assert code == 2
    assert "keep must be a positive integer" in capsys.readouterr().out


def test_graph_case_pack_cli_errors(monkeypatch, tmp_path, capsys):
    graph, case, alice, domain = _setup(monkeypatch, tmp_path)
    out = tmp_path / "bad.zip"

    code = main(["--no-color", "graph", "case-pack", "missing-case", "--output", str(out)])
    assert code == 2
    assert "Graph case not found: missing-case" in capsys.readouterr().out
    assert not out.exists()

    # Username entities are not cases.
    code = main(["--no-color", "graph", "case-pack", "alice", "--output", str(out)])
    assert code == 2
    assert "Graph case not found: alice" in capsys.readouterr().out

    code = main(
        [
            "--no-color",
            "graph",
            "case-pack",
            case.id,
            "--output",
            str(out),
            "--formats",
            "docx",
        ]
    )
    assert code == 2
    assert "Unsupported case pack format: docx" in capsys.readouterr().out
    assert not out.exists()
