from __future__ import annotations

import json
import threading
from urllib.request import urlopen

from unforgotten.api.server import GraphApi, serve_graph_api
from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType
from unforgotten.storage.graph import GraphStore


def test_graph_api_reads_graph(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    api = GraphApi(store=store)
    stats = api.stats()
    assert stats["nodes"] == 1
    assert stats["by_type"]["username"] == 1
    entities = api.entities(entity_type="username")
    assert entities[0]["value"] == "alice"
    sg = api.subgraph(username="alice", depth=1)
    assert any(n["value"] == "alice" for n in sg["nodes"])


def test_graph_api_server_health_and_subgraph(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    assert payload["ok"] is True
    t2 = threading.Thread(target=server.handle_request, daemon=True)
    t2.start()
    with urlopen(f"http://127.0.0.1:{port}/api/subgraph?username=alice&depth=1", timeout=3) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    assert any(n["value"] == "alice" for n in payload["nodes"])
    server.server_close()


def test_graph_api_serves_ui(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    with urlopen(f"http://127.0.0.1:{port}/ui", timeout=3) as resp:
        body = resp.read().decode("utf-8")
        content_type = resp.headers.get("Content-Type", "")
    assert "Unforgotten graph" in body
    assert "Node detail" in body
    assert "Cross-platform correlation" in body
    assert "text/html" in content_type
    server.server_close()


def test_graph_ui_interactive_controls_and_ids():
    import re

    from unforgotten.api.ui import GRAPH_UI_HTML

    for marker in (
        'id="nodeSearch"',
        'id="edgeFilter"',
        'id="typeFilter"',
        'id="toggleEdgeLabels"',
        'id="zoomIn"',
        'id="zoomOut"',
        'id="zoomReset"',
        'id="exportSvgBtn"',
        'id="exportJsonBtn"',
        'id="pivotBtn"',
        'id="clearSelBtn"',
        'id="transformsBody"',
        'id="pathFrom"',
        'id="pathTo"',
        'id="findPathBtn"',
        "async function findPath",
        "function renderPath",
        "onNodePointerDown",
        "onSvgPointerDown",
        "function exportSvg",
        "addEventListener('wheel'",
        "loadTransforms",
    ):
        assert marker in GRAPH_UI_HTML
    used = set(re.findall(r"\$\('([A-Za-z0-9_-]+)'\)", GRAPH_UI_HTML))
    defined = set(re.findall(r'id="([A-Za-z0-9_-]+)"', GRAPH_UI_HTML))
    assert used <= defined
    assert {"svg", "viewport", "graphWrap", "nodeSearch", "zoomIn"} <= defined


def test_graph_api_correlate(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    profile = store.upsert_entity(
        Entity.create(
            EntityType.PROFILE,
            "https://github.com/alice",
            label="GitHub/alice",
            properties={"provider_id": "github", "category": "development"},
        )
    )
    store.upsert_edge(
        Edge.create(alice.id, profile.id, EdgeType.HAS_PROFILE, confidence=Confidence.HIGH)
    )
    api = GraphApi(store=store)
    rows = api.correlate(username="alice")
    assert len(rows) == 1
    assert rows[0]["username"] == "alice"
    assert rows[0]["score"] > 0
    assert api.correlate(min_score=100) == []

    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    with urlopen(f"http://127.0.0.1:{port}/api/correlate?username=alice", timeout=3) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    assert payload["items"][0]["username"] == "alice"
    server.server_close()


def test_graph_api_case_members(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Case A")
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "github.com", label="github.com"))
    store.add_entity_to_case(case.id, domain.id)
    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    with urlopen(f"http://127.0.0.1:{port}/api/case-members?case={case.id}", timeout=3) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    assert payload["case_id"] == case.id
    assert any(item["id"] == domain.id for item in payload["items"])
    server.server_close()

    # cases list includes member_count
    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    with urlopen(f"http://127.0.0.1:{port}/api/cases", timeout=3) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    row = next(item for item in payload["items"] if item["id"] == case.id)
    assert row["member_count"] == 1
    server.server_close()


def test_graph_api_entity_search(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="alice"))
    store.upsert_entity(Entity.create(EntityType.DOMAIN, "github.com", label="github.com"))
    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    with urlopen(f"http://127.0.0.1:{port}/api/entities?search=git&limit=10", timeout=3) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    assert len(payload["items"]) == 1
    assert payload["items"][0]["value"] == "github.com"
    server.server_close()


def test_graph_api_path_finding(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    profile = store.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "github.com"))
    store.upsert_edge(Edge.create(alice.id, profile.id, EdgeType.HAS_PROFILE))
    store.upsert_edge(Edge.create(profile.id, domain.id, EdgeType.LINKS_TO))
    api = GraphApi(store=store)
    result = api.path(source_username="alice", target_id="github.com")
    assert result is not None and result["found"] is True and result["hops"] == 2
    assert api.path(source_id=alice.id, target_id=domain.id, max_depth=1)["found"] is False
    assert api.path(source_id=alice.id, target_id="domain:missing") is None
    try:
        api.path(source_id=None, target_id=domain.id)
    except ValueError as exc:
        assert "required" in str(exc)
    else:
        raise AssertionError("expected ValueError")

    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]

    def _get(path: str):
        from urllib.error import HTTPError

        t = threading.Thread(target=server.handle_request, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            return json.loads(exc.read().decode("utf-8"))

    payload = _get("/api/path?from=alice&to=github.com&max_depth=5")
    assert payload["found"] is True
    assert payload["hops"] == 2
    payload = _get(f"/api/path?from={domain.id}&to={alice.id}&directed=1")
    assert payload["found"] is False
    payload = _get("/api/path?from=username:ghost&to=username:alice")
    assert payload["error"] == "not_found"
    payload = _get("/api/path?from=alice")
    assert payload["error"] == "bad_request"
    server.server_close()


def test_graph_api_case_member_remove(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Case A")
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "github.com", label="github.com"))
    store.add_entity_to_case(case.id, domain.id)
    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    with urlopen(
        f"http://127.0.0.1:{port}/api/case-members/remove?case={case.id}&entity={domain.id}",
        timeout=3,
    ) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    assert payload["ok"] is True
    t2 = threading.Thread(target=server.handle_request, daemon=True)
    t2.start()
    with urlopen(f"http://127.0.0.1:{port}/api/case-members?case={case.id}", timeout=3) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    assert payload["items"] == []
    server.server_close()
