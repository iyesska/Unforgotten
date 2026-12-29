from __future__ import annotations

import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from unforgotten.api.server import serve_graph_api
from unforgotten.core.graph import Entity, EntityType
from unforgotten.storage.graph import LAYOUT_SCHEMA, GraphStore


def _server(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]

    def request(method: str, path: str, body=None, content_type: str | None = "application/json"):
        data = None
        headers = {}
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            if content_type is not None:
                headers["Content-Type"] = content_type
        req = Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=method)
        t = threading.Thread(target=server.handle_request, daemon=True)
        t.start()
        try:
            with urlopen(req, timeout=3) as resp:
                result = (resp.status, json.loads(resp.read().decode("utf-8")))
        except HTTPError as exc:
            result = (exc.code, json.loads(exc.read().decode("utf-8")))
        t.join(timeout=2)
        return result

    return alice, server, request


def test_layout_api_save_list_load_delete(tmp_path):
    alice, server, request = _server(tmp_path)
    try:
        layout = {
            "schema": LAYOUT_SCHEMA,
            "root_id": alice.id,
            "positions": {"username:alice": {"x": 100, "y": 200}},
            "view": {"x": 0, "y": 0, "k": 1},
        }
        status, payload = request("POST", "/api/layouts", {"name": "Desk", "layout": layout})
        assert status == 201
        saved = payload["layout"]
        assert saved["name"] == "Desk"
        assert saved["positions"] == {"username:alice": {"x": 100, "y": 200}}
        assert saved["schema"] == LAYOUT_SCHEMA
        assert saved["savedAt"]

        status, payload = request("GET", f"/api/layouts?root={alice.id}")
        assert status == 200
        assert payload["items"][0]["name"] == "Desk"
        assert payload["items"][0]["node_count"] == 1

        status, payload = request("GET", "/api/layouts?root=username%3Amissing")
        assert status == 200
        assert payload["items"] == []

        status, payload = request("GET", "/api/layout?name=Desk")
        assert status == 200
        assert payload == saved

        status, payload = request("POST", "/api/layouts", {"name": "Flat", **layout})
        assert status == 201
        assert payload["layout"]["name"] == "Flat"

        status, payload = request("GET", "/api/layouts")
        assert status == 200
        assert {item["name"] for item in payload["items"]} == {"Desk", "Flat"}

        status, payload = request("POST", "/api/layout/delete", {"name": "Desk"})
        assert status == 200
        assert payload == {"ok": True, "name": "Desk", "deleted": True}

        status, payload = request("GET", "/api/layout?name=Desk")
        assert status == 404
        status, payload = request("POST", "/api/layout/delete", {"name": "Desk"})
        assert status == 404
    finally:
        server.server_close()


def test_layout_api_validation_errors_and_root_listing(tmp_path):
    alice, server, request = _server(tmp_path)
    try:
        status, payload = request("GET", "/")
        assert status == 200
        assert any("/api/layouts" in item for item in payload["endpoints"])
        assert any("POST /api/layouts" in item for item in payload["mutations"])

        base = {"root_id": alice.id, "positions": {"username:alice": {"x": 1, "y": 2}}}
        status, payload = request("POST", "/api/layouts", {"layout": base})
        assert status == 400
        status, payload = request("POST", "/api/layouts", {"name": " ", "layout": base})
        assert status == 400
        status, payload = request("POST", "/api/layouts", {"name": "Bad", "layout": [1]})
        assert status == 400
        status, payload = request("POST", "/api/layouts", {"name": "Empty"})
        assert status == 400
        status, payload = request(
            "POST",
            "/api/layouts",
            {"name": "Orphan", "layout": {**base, "root_id": "username:missing"}},
        )
        assert status == 404
        status, payload = request(
            "POST",
            "/api/layouts",
            {"name": "Bad", "layout": {**base, "schema": "other/1"}},
        )
        assert status == 400
        status, payload = request(
            "POST", "/api/layouts", {"name": "Bad", "layout": base}, content_type="text/plain"
        )
        assert status == 400

        status, payload = request("GET", "/api/layout")
        assert status == 400
        status, payload = request("GET", "/api/layout?name=Missing")
        assert status == 404
        status, payload = request("POST", "/api/layout/delete", {})
        assert status == 400
    finally:
        server.server_close()
