from __future__ import annotations

import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from unforgotten.api.server import serve_graph_api
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.watchlist import WatchStore


def _server(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    watchlist = WatchStore(tmp_path / "watchlist.db")
    server = serve_graph_api(host="127.0.0.1", port=0, store=store, watchlist=watchlist)
    port = server.server_address[1]

    def request(method: str, path: str, body=None):
        data = None
        headers = {}
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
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

    return watchlist, server, request


def test_watch_api_add_list_history_remove(tmp_path):
    watchlist, server, request = _server(tmp_path)
    try:
        status, payload = request(
            "POST",
            "/api/watch/add",
            {
                "username": "alice",
                "platforms": ["github", "gitlab"],
                "categories": ["development"],
                "exclude_platforms": ["x"],
                "exclude_categories": ["news"],
                "interval_seconds": 1800,
            },
        )
        assert status == 201
        watch = payload["watch"]
        assert payload["ok"] is True
        assert watch["username"] == "alice"
        assert watch["platforms"] == ["github", "gitlab"]
        assert watch["categories"] == ["development"]
        assert watch["exclude_platforms"] == ["x"]
        assert watch["exclude_categories"] == ["news"]
        assert watch["interval_seconds"] == 1800

        status, payload = request(
            "POST", "/api/watch/add", {"username": "bob", "platforms": [1, " 2 "]}
        )
        assert status == 201
        assert payload["watch"]["platforms"] == ["1", "2"]
        assert payload["watch"]["interval_seconds"] == 21600

        status, payload = request("GET", "/api/watchlist")
        assert status == 200
        assert [item["username"] for item in payload["items"]] == ["alice", "bob"]

        status, payload = request("GET", "/api/watchlist?limit=1")
        assert status == 200
        assert [item["username"] for item in payload["items"]] == ["alice"]

        alice = watchlist.get("alice")
        watchlist.record_run(
            alice["id"],
            investigation_id="inv-1",
            found_count=2,
            baseline={"github": {"provider_id": "github"}},
            change=None,
            run_at="2026-01-01T00:00:00+00:00",
        )
        watchlist.record_error(alice["id"], "boom")
        status, payload = request("GET", "/api/watch-history")
        assert status == 200
        assert len(payload["items"]) == 2
        assert payload["items"][0]["username"] == "alice"
        assert payload["items"][0]["error"] == "boom"

        status, payload = request("GET", "/api/watch-history?username=alice&limit=1")
        assert status == 200
        assert len(payload["items"]) == 1
        assert payload["items"][0]["error"] == "boom"

        status, payload = request("GET", "/api/watch-history?username=nobody")
        assert status == 200
        assert payload["items"] == []

        status, payload = request("POST", "/api/watch/remove", {"username": "bob"})
        assert status == 200
        assert payload == {"ok": True, "username": "bob", "deleted": True}
        assert [item["username"] for item in request("GET", "/api/watchlist")[1]["items"]] == [
            "alice"
        ]
    finally:
        server.server_close()


def test_watch_api_validates_requests(tmp_path):
    _watchlist, server, request = _server(tmp_path)
    try:
        status, payload = request("POST", "/api/watch/add", {"username": "  "})
        assert status == 400
        assert "username is required" in payload["detail"]

        status, payload = request(
            "POST", "/api/watch/add", {"username": "alice", "interval_seconds": 5}
        )
        assert status == 400
        assert "at least 60 seconds" in payload["detail"]

        status, payload = request(
            "POST", "/api/watch/add", {"username": "alice", "platforms": "github"}
        )
        assert status == 400
        assert "JSON array" in payload["detail"]

        status, payload = request(
            "POST", "/api/watch/add", {"username": "alice", "interval_seconds": True}
        )
        assert status == 400
        assert "integer" in payload["detail"]

        status, payload = request("POST", "/api/watch/remove", {"username": "ghost"})
        assert status == 404
        assert payload["error"] == "not_found"
    finally:
        server.server_close()


def test_root_documents_watch_endpoints(tmp_path):
    _watchlist, server, request = _server(tmp_path)
    try:
        status, payload = request("GET", "/")
        assert status == 200
        assert "/api/watchlist?limit=200" in payload["endpoints"]
        assert any(item.startswith("POST /api/watch/add") for item in payload["mutations"])
        assert "POST /api/watch/remove {username}" in payload["mutations"]
    finally:
        server.server_close()
