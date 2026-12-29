from __future__ import annotations

import io
import json

import unforgotten.core.app as app_module
from unforgotten.cli.app import main
from unforgotten.core.graph import Entity, EntityType
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.graph import LAYOUT_SCHEMA, GraphStore
from unforgotten.storage.history import HistoryStore


def _setup(monkeypatch, tmp_path):
    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)
    alice = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    return graph, alice


def _layout_file(tmp_path, root_id, name="layout.json"):
    path = tmp_path / name
    path.write_text(
        json.dumps(
            {
                "schema": LAYOUT_SCHEMA,
                "root_id": root_id,
                "positions": {
                    "username:alice": {"x": 12.5, "y": 48.25},
                    "username:bob": {"x": 300, "y": 90},
                },
                "view": {"x": 4, "y": -8, "k": 1.25},
            }
        ),
        encoding="utf-8",
    )
    return path


def test_cli_graph_layout_save_show_list_delete(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "240")
    graph, alice = _setup(monkeypatch, tmp_path)
    source = _layout_file(tmp_path, alice.id)

    code = main(
        [
            "--no-color",
            "graph",
            "layout",
            "save",
            "Desk",
            "--file",
            str(source),
            "--json",
        ]
    )
    assert code == 0
    saved = json.loads(capsys.readouterr().out)
    assert saved["name"] == "Desk"
    assert saved["schema"] == LAYOUT_SCHEMA
    assert saved["root_id"] == alice.id
    assert saved["positions"]["username:alice"] == {"x": 12.5, "y": 48.2}
    assert saved["positions"]["username:bob"] == {"x": 300, "y": 90}
    assert saved["view"] == {"x": 4, "y": -8, "k": 1.25}
    assert saved["savedAt"]

    wrapper = tmp_path / "wrapper.json"
    wrapper.write_text(
        json.dumps(
            {
                "name": "ignored",
                "layout": {
                    "root_id": alice.id,
                    "positions": {"username:alice": {"x": 1, "y": 2}},
                },
            }
        ),
        encoding="utf-8",
    )
    code = main(["--no-color", "graph", "layout", "save", "Wrapped", "--file", str(wrapper)])
    assert code == 0
    assert "Layout saved: Wrapped (1 nodes, root " in capsys.readouterr().out

    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO(
            json.dumps({"root_id": alice.id, "positions": {"username:alice": {"x": 5, "y": 6}}})
        ),
    )
    code = main(["--no-color", "graph", "layout", "save", "Piped", "--file", "-"])
    assert code == 0
    assert "Layout saved: Piped (1 nodes" in capsys.readouterr().out

    code = main(["--no-color", "graph", "layout", "show", "Desk"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Name:     Desk" in out
    assert f"Root:     {alice.id}" in out
    assert "Nodes:    2" in out
    assert 'View:     {"x": 4.0, "y": -8.0, "k": 1.25}' in out

    code = main(["--no-color", "graph", "layout", "show", "Desk", "--json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out) == graph.get_layout("Desk")

    code = main(["--no-color", "graph", "layout", "list", "--json"])
    assert code == 0
    items = json.loads(capsys.readouterr().out)
    assert {item["name"] for item in items} == {"Desk", "Wrapped", "Piped"}
    desk = next(item for item in items if item["name"] == "Desk")
    assert desk["node_count"] == 2
    assert desk["schema"] == LAYOUT_SCHEMA

    code = main(["--no-color", "graph", "layout", "list", "--root", alice.id])
    assert code == 0
    out = capsys.readouterr().out
    assert "Desk" in out and "Wrapped" in out and "Total: 3" in out

    code = main(["--no-color", "graph", "layout", "list", "--root", "username:missing"])
    assert code == 0
    assert "No saved layouts found." in capsys.readouterr().out

    code = main(["--no-color", "graph", "layout", "delete", "Wrapped"])
    assert code == 0
    assert "Layout deleted: Wrapped" in capsys.readouterr().out
    assert graph.get_layout("Wrapped") is None

    code = main(["--no-color", "graph", "layout", "delete", "Piped", "--json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out) == {"deleted": True, "name": "Piped"}


def test_cli_graph_layout_errors(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "240")
    _graph, alice = _setup(monkeypatch, tmp_path)

    code = main(
        [
            "--no-color",
            "graph",
            "layout",
            "save",
            "MissingFile",
            "--file",
            str(tmp_path / "nope.json"),
        ]
    )
    assert code == 2
    assert "Could not read layout file" in capsys.readouterr().out

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    code = main(["--no-color", "graph", "layout", "save", "Bad", "--file", str(bad_json)])
    assert code == 2
    assert "Invalid layout JSON" in capsys.readouterr().out

    orphan = _layout_file(tmp_path, "username:missing", name="orphan.json")
    code = main(["--no-color", "graph", "layout", "save", "Orphan", "--file", str(orphan)])
    assert code == 2
    assert "Graph entity not found for layout root: username:missing" in capsys.readouterr().out

    bad_positions = tmp_path / "bad_positions.json"
    bad_positions.write_text(
        json.dumps({"root_id": alice.id, "positions": {"a": {"x": "x", "y": 1}}}),
        encoding="utf-8",
    )
    code = main(
        [
            "--no-color",
            "graph",
            "layout",
            "save",
            "NoPoints",
            "--file",
            str(bad_positions),
        ]
    )
    assert code == 2
    assert "at least one finite point" in capsys.readouterr().out

    code = main(["--no-color", "graph", "layout", "show", "Missing"])
    assert code == 2
    assert "Layout not found: Missing" in capsys.readouterr().out

    code = main(["--no-color", "graph", "layout", "delete", "Missing"])
    assert code == 2
    assert "Layout not found: Missing" in capsys.readouterr().out
