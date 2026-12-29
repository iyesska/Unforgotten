from __future__ import annotations

import json
import threading
from urllib.request import urlopen

import pytest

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
        'id="createCaseBtn"',
        'id="createEntityBtn"',
        'id="attachCaseBtn"',
        'id="attachCaseSelect"',
        'id="mergeBtn"',
        'id="mergeDuplicate"',
        'id="editMeta"',
        'id="timelineUser"',
        'id="timelineCase"',
        'id="timelineKind"',
        'id="timelineBtn"',
        'id="timelineBody"',
        'id="casePackBtn"',
        'id="caseSummary"',
        'id="evSubject"',
        'id="evKind"',
        'id="evSummary"',
        'id="evSource"',
        'id="addEvidenceBtn"',
        "async function addEvidence",
        'id="editEvidenceBox"',
        'id="editEvId"',
        'id="editEvKind"',
        'id="editEvSource"',
        'id="editEvSummary"',
        'id="saveEvidenceBtn"',
        'id="cancelEvidenceBtn"',
        "function beginEditEvidence",
        "async function saveEvidenceEdit",
        "async function deleteEvidence",
        'id="saveLayoutBtn"',
        'id="clearLayoutBtn"',
        'id="exportLayoutBtn"',
        'id="importLayoutBtn"',
        'id="layoutFile"',
        'id="layoutName"',
        'id="saveSharedLayoutBtn"',
        'id="sharedLayoutSelect"',
        'id="loadSharedLayoutBtn"',
        'id="deleteSharedLayoutBtn"',
        "function saveLayout",
        "function restoreLayout",
        "function clearSavedLayout",
        "function exportLayout",
        "async function importLayoutFile",
        "function applyLayoutObject",
        "async function refreshSharedLayouts",
        "async function saveSharedLayout",
        "async function loadSharedLayout",
        "async function deleteSharedLayout",
        'id="searchBody"',
        "async function searchEntities",
        "async function loadTimeline",
        "function renderTimeline",
        "function downloadCasePack",
        'id="newCaseName"',
        'id="newEntityValue"',
        "async function findPath",
        "function renderPath",
        "async function postJson",
        "async function createCase",
        "async function createEntity",
        "async function attachSelectedToCase",
        "async function mergeDuplicate",
        "function syncEditButtons",
        "onNodePointerDown",
        "onSvgPointerDown",
        "function exportSvg",
        "addEventListener('wheel'",
        "loadTransforms",
        'id="watchUser"',
        'id="watchPlatforms"',
        'id="watchHours"',
        'id="watchAddBtn"',
        'id="watchRefreshBtn"',
        'id="watchBody"',
        'id="watchHistoryBody"',
        'id="watchMeta"',
        'id="watchError"',
        "async function loadWatches",
        "async function addWatch",
        "async function removeWatch",
        "function fmtInterval",
        "function watchStatus",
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


def test_graph_api_edit_methods_and_post_endpoints(tmp_path):
    from urllib.error import HTTPError
    from urllib.request import Request

    store = GraphStore(tmp_path / "graph.db")
    api = GraphApi(store=store)
    created = api.create_entity(
        entity_type="username", value="  Alice ", label="Alice", properties={"k": 1}
    )
    assert created["value"] == "alice"
    assert created["label"] == "Alice"
    assert created["properties"] == {"k": 1}
    with pytest.raises(ValueError):
        api.create_entity(entity_type="username", value="   ")
    with pytest.raises(ValueError):
        api.create_entity(entity_type="bogus", value="x")
    case = api.create_case(name="Case One", description="desc")
    assert case["label"] == "Case One"
    assert case["member_count"] == 0
    attached = api.attach_case_member(case_id=case["id"], entity_id="alice")
    assert attached["entity_id"] == created["id"]
    assert attached["edge"]["type"] == "part_of_case"
    dup = api.create_entity(entity_type="username", value="alice_dup", properties={"extra": True})
    api.attach_case_member(case_id=case["id"], entity_id=dup["id"])
    merged = api.merge_entities(primary_id="alice", duplicate_id="alice_dup")
    assert merged["primary"]["id"] == created["id"]
    assert merged["merged_id"] == dup["id"]
    assert merged["edges_moved"] == 1
    assert merged["primary"]["properties"]["extra"] is True
    assert api.entity(dup["id"]) is None

    store2 = GraphStore(tmp_path / "graph2.db")
    server = serve_graph_api(host="127.0.0.1", port=0, store=store2)
    port = server.server_address[1]

    def _request(method: str, path: str, body=None, content_type: str | None = "application/json"):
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

    status, payload = _request("GET", "/")
    assert status == 200
    assert any("POST /api/merge" in item for item in payload["mutations"])

    status, payload = _request(
        "POST",
        "/api/entities",
        {"type": "domain", "value": "Example.com", "properties": {"source": "ui"}},
    )
    assert status == 201
    domain = payload["entity"]
    assert domain["value"] == "example.com"
    assert domain["properties"] == {"source": "ui"}

    status, payload = _request("POST", "/api/entities", {"type": "domain", "value": "   "})
    assert status == 400
    status, payload = _request("POST", "/api/entities", {"type": "bogus", "value": "x"})
    assert status == 400
    status, payload = _request(
        "POST", "/api/entities", {"type": "domain", "value": "x", "properties": [1]}
    )
    assert status == 400
    status, payload = _request(
        "POST", "/api/entities", {"type": "domain", "value": "x"}, content_type="text/plain"
    )
    assert status == 400
    assert "Content-Type" in payload["detail"]
    status, payload = _request("POST", "/api/entities", b"{not json")
    assert status == 400
    status, payload = _request("POST", "/api/entities", b"[1, 2]")
    assert status == 400
    status, payload = _request("POST", "/api/entities", None)
    assert status == 400

    status, payload = _request(
        "POST", "/api/cases", {"name": "HTTP Case", "description": "via api"}
    )
    assert status == 201
    case = payload["case"]
    assert case["label"] == "HTTP Case"
    assert case["properties"]["description"] == "via api"
    status, payload = _request("POST", "/api/cases", {"name": "   "})
    assert status == 400

    status, payload = _request(
        "POST",
        "/api/case-members",
        {"case_id": case["id"], "entity_id": "example.com"},
    )
    assert status == 201
    assert payload["entity_id"] == domain["id"]
    status, payload = _request("POST", "/api/case-members", {"case_id": case["id"]})
    assert status == 400
    status, payload = _request(
        "POST",
        "/api/case-members",
        {"case_id": "case:missing", "entity_id": domain["id"]},
    )
    assert status == 400
    status, payload = _request(
        "POST",
        "/api/case-members",
        {"case_id": case["id"], "entity_id": "domain:missing"},
    )
    assert status == 400

    status, payload = _request("GET", f"/api/case-members?case={case['id']}")
    assert status == 200
    assert [item["id"] for item in payload["items"]] == [domain["id"]]

    status, payload = _request(
        "POST",
        "/api/entities",
        {"type": "domain", "value": "example.org", "properties": {"alias": True}},
    )
    dup_id = payload["entity"]["id"]
    status, payload = _request(
        "POST", "/api/case-members", {"case_id": case["id"], "entity_id": dup_id}
    )
    assert status == 201

    status, payload = _request(
        "POST",
        "/api/merge",
        {"primary_id": "example.com", "duplicate_id": "example.org"},
    )
    assert status == 200
    assert payload["primary"]["id"] == domain["id"]
    assert payload["merged_id"] == dup_id
    assert payload["edges_moved"] == 1
    assert payload["primary"]["properties"]["alias"] is True
    assert payload["primary"]["properties"]["merged_from"] == [dup_id]

    status, payload = _request("GET", f"/api/entity?id={dup_id}")
    assert status == 404
    status, payload = _request("GET", f"/api/case-members?case={case['id']}")
    assert [item["id"] for item in payload["items"]] == [domain["id"]]

    status, payload = _request("POST", "/api/merge", {"primary_id": "example.com"})
    assert status == 400
    status, payload = _request("POST", "/api/merge", {"primary_id": "a", "duplicate_id": "b"})
    assert status == 400
    status, payload = _request(
        "POST", "/api/merge", {"primary_id": "example.com", "duplicate_id": "example.com"}
    )
    assert status == 400
    direct = api.add_evidence(
        subject_id="alice",
        kind="analyst_note",
        summary="  cross-checked   manually ",
        source="reviewer",
        observed_at="2026-07-01T00:00:00+00:00",
        confidence="high",
        raw_ref="notes.md",
        data={"ticket": 42},
    )
    assert direct["subject_id"] == created["id"]
    assert direct["kind"] == "analyst_note"
    assert direct["summary"] == "cross-checked manually"
    assert direct["source"] == "reviewer"
    assert direct["confidence"] == "high"
    assert direct["raw_ref"] == "notes.md"
    assert direct["data"] == {"ticket": 42}
    assert direct["observed_at"] == "2026-07-01T00:00:00+00:00"
    default = api.add_evidence(subject_id="alice", summary="defaults")
    assert default["kind"] == "note"
    assert default["source"] == "analyst"
    assert default["confidence"] == "medium"
    with pytest.raises(ValueError, match="required"):
        api.add_evidence(subject_id="", summary="x")
    with pytest.raises(ValueError, match="required"):
        api.add_evidence(subject_id="alice", summary="  ")
    with pytest.raises(KeyError):
        api.add_evidence(subject_id="username:ghost", summary="x")
    with pytest.raises(ValueError, match="data"):
        api.add_evidence(subject_id="alice", summary="x", data=[1])
    with pytest.raises(ValueError):
        api.add_evidence(subject_id="alice", summary="x", confidence="bogus")

    status, payload = _request(
        "POST",
        "/api/evidence",
        {
            "subject_id": case["id"],
            "kind": "analyst_note",
            "summary": "case reviewed",
            "source": "reviewer",
            "observed_at": "2026-07-02T00:00:00+00:00",
            "confidence": "low",
            "data": {"ok": True},
        },
    )
    assert status == 201
    assert payload["ok"] is True
    note = payload["evidence"]
    assert note["subject_id"] == case["id"]
    assert note["kind"] == "analyst_note"
    assert note["summary"] == "case reviewed"
    assert note["confidence"] == "low"
    assert note["data"] == {"ok": True}

    status, payload = _request(
        "POST", "/api/evidence", {"subject": "example.com", "summary": "via alias"}
    )
    assert status == 201
    assert payload["evidence"]["subject_id"] == domain["id"]
    assert payload["evidence"]["kind"] == "note"

    status, payload = _request("POST", "/api/evidence", {"summary": "no subject"})
    assert status == 400
    status, payload = _request("POST", "/api/evidence", {"subject_id": "example.com"})
    assert status == 400
    status, payload = _request(
        "POST", "/api/evidence", {"subject_id": "username:ghost", "summary": "x"}
    )
    assert status == 404
    status, payload = _request(
        "POST", "/api/evidence", {"subject_id": "example.com", "summary": "x", "data": [1, 2]}
    )
    assert status == 400
    status, payload = _request(
        "POST",
        "/api/evidence",
        {"subject_id": "example.com", "summary": "x", "confidence": "nope"},
    )
    assert status == 400

    status, payload = _request("GET", f"/api/timeline?case={case['id']}")
    assert status == 200
    assert any(item["summary"] == "case reviewed" for item in payload["items"])
    status, payload = _request("GET", "/")
    assert any("POST /api/evidence" in item for item in payload["mutations"])

    status, payload = _request("POST", "/api/unknown", {"x": 1})
    assert status == 404
    server.server_close()


def test_graph_api_evidence_update_and_delete(tmp_path):
    from urllib.error import HTTPError
    from urllib.request import Request

    from unforgotten.core.graph import Evidence

    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    record = store.add_evidence(
        Evidence.create(
            alice.id,
            kind="note",
            summary="first look",
            source="analyst",
            observed_at="2026-05-01T00:00:00+00:00",
            data={"n": 1},
        )
    )
    api = GraphApi(store=store)
    edited = api.update_evidence(
        evidence_id=record.id,
        summary="  second   look ",
        confidence="high",
        raw_ref="notes.md",
    )
    assert edited["id"] != record.id
    assert edited["summary"] == "second look"
    assert edited["confidence"] == "high"
    assert edited["raw_ref"] == "notes.md"
    assert edited["kind"] == "note"
    assert edited["data"] == {"n": 1}
    assert store.get_evidence(record.id) is None
    with pytest.raises(ValueError, match="required"):
        api.update_evidence(evidence_id="")
    with pytest.raises(KeyError):
        api.update_evidence(evidence_id="ev:missing", summary="x")
    with pytest.raises(ValueError, match="data"):
        api.update_evidence(evidence_id=edited["id"], data=[1])
    with pytest.raises(ValueError):
        api.update_evidence(evidence_id=edited["id"], confidence="bogus")
    assert api.delete_evidence(evidence_id=edited["id"]) is True
    assert store.list_evidence() == []
    with pytest.raises(ValueError, match="required"):
        api.delete_evidence(evidence_id="")
    with pytest.raises(KeyError):
        api.delete_evidence(evidence_id="ev:missing")

    store2 = GraphStore(tmp_path / "graph2.db")
    server = serve_graph_api(host="127.0.0.1", port=0, store=store2)
    port = server.server_address[1]

    def _request(method: str, path: str, body=None):
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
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

    status, payload = _request("POST", "/api/entities", {"type": "username", "value": "bob"})
    assert status == 201
    bob = payload["entity"]["id"]
    status, payload = _request("POST", "/api/evidence", {"subject_id": bob, "summary": "start"})
    assert status == 201
    first_id = payload["evidence"]["id"]

    status, payload = _request(
        "POST",
        "/api/evidence/update",
        {"id": first_id, "summary": "revised", "source": "reviewer", "confidence": "high"},
    )
    assert status == 200
    assert payload["ok"] is True
    second = payload["evidence"]
    assert second["id"] != first_id
    assert second["summary"] == "revised"
    assert second["source"] == "reviewer"
    assert second["confidence"] == "high"
    assert second["kind"] == "note"

    status, payload = _request("POST", "/api/evidence/update", {"evidence_id": second["id"]})
    assert status == 200
    assert payload["evidence"]["summary"] == "revised"

    status, payload = _request("POST", "/api/evidence/update", {"summary": "no id"})
    assert status == 400
    status, payload = _request("POST", "/api/evidence/update", {"id": "ev:missing"})
    assert status == 404
    status, payload = _request(
        "POST", "/api/evidence/update", {"id": second["id"], "summary": "   "}
    )
    assert status == 400
    status, payload = _request("POST", "/api/evidence/update", {"id": second["id"], "data": [1]})
    assert status == 400
    status, payload = _request(
        "POST", "/api/evidence/update", {"id": second["id"], "confidence": "nope"}
    )
    assert status == 400

    status, payload = _request("POST", "/api/evidence/delete", {"id": "ev:missing"})
    assert status == 404
    status, payload = _request("POST", "/api/evidence/delete", {})
    assert status == 400
    status, payload = _request("POST", "/api/evidence/delete", {"id": second["id"]})
    assert status == 200
    assert payload == {"ok": True, "id": second["id"], "deleted": True}
    status, payload = _request("POST", "/api/evidence/delete", {"evidence_id": second["id"]})
    assert status == 404

    status, payload = _request("GET", "/")
    assert any("POST /api/evidence/update" in item for item in payload["mutations"])
    assert any("POST /api/evidence/delete" in item for item in payload["mutations"])
    server.server_close()


def test_graph_api_timeline(tmp_path):
    from urllib.error import HTTPError

    from unforgotten.core.graph import Evidence

    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Timeline Case")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "example.com"))
    bob = store.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))
    store.add_entity_to_case(case.id, alice.id)
    store.add_entity_to_case(case.id, domain.id)
    store.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
            observed_at="2026-03-01T00:00:00+00:00",
        )
    )
    store.add_evidence(
        Evidence.create(
            domain.id,
            kind="domain_dns",
            summary="dns records",
            source="dns",
            observed_at="2026-03-02T00:00:00+00:00",
        )
    )
    store.add_evidence(
        Evidence.create(
            bob.id,
            kind="username_probe",
            summary="bob row",
            source="provider:gitlab",
            observed_at="2026-03-03T00:00:00+00:00",
        )
    )

    api = GraphApi(store=store)
    result = api.timeline(username="alice", kind="username_probe")
    assert result["total"] == 1
    assert result["username"] == "alice"
    assert result["items"][0]["summary"] == "github: found"
    assert result["items"][0]["subject_label"] == "Alice"
    result = api.timeline(case_id=case.id)
    assert result["total"] == 2
    assert [row["summary"] for row in result["items"]] == ["dns records", "github: found"]
    with pytest.raises(KeyError):
        api.timeline(username="ghost")
    with pytest.raises(KeyError):
        api.timeline(case_id="case:missing")

    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]

    def _get(path: str):
        t = threading.Thread(target=server.handle_request, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    status, payload = _get("/api/timeline?username=alice&kind=username_probe&limit=10")
    assert status == 200
    assert payload["total"] == 1
    assert payload["items"][0]["summary"] == "github: found"

    status, payload = _get(f"/api/timeline?case={case.id}")
    assert status == 200
    assert [row["summary"] for row in payload["items"]] == ["dns records", "github: found"]

    status, payload = _get("/api/timeline?username=ghost")
    assert status == 404
    assert payload["error"] == "not_found"

    status, payload = _get("/api/timeline?case=case:missing")
    assert status == 404
    assert payload["error"] == "not_found"

    status, payload = _get("/api/timeline?limit=1")
    assert status == 200
    assert payload["returned"] == 1
    assert payload["total"] == 3
    server.server_close()


def test_graph_api_search(tmp_path):
    from urllib.error import HTTPError

    from unforgotten.core.graph import Evidence

    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Search Case")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    profile = store.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    store.add_entity_to_case(case.id, alice.id)
    store.upsert_edge(
        Edge.create(alice.id, profile.id, EdgeType.HAS_PROFILE, label="github profile")
    )
    store.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
        )
    )

    api = GraphApi(store=store)
    result = api.search(query="github")
    assert result["query"] == "github"
    assert result["counts"] == {"entities": 1, "evidence": 1, "edges": 1}
    assert result["entities"][0]["id"] == profile.id
    assert result["evidence"][0]["subject_label"] == "Alice"

    scoped = api.search(query="github", case_id="Search Case")
    assert scoped["case_id"] == case.id
    # Only `alice` is a member; the profile entity is outside the case scope.
    assert scoped["counts"] == {"entities": 0, "evidence": 1, "edges": 1}
    assert [item["summary"] for item in scoped["evidence"]] == ["github: found"]
    typed = api.search(query="github", entity_type="username")
    assert typed["entities"] == []
    assert typed["counts"] == {"entities": 0, "evidence": 1, "edges": 1}

    with pytest.raises(ValueError, match="q is required"):
        api.search(query="   ")
    with pytest.raises(ValueError):
        api.search(query="x", entity_type="bogus")
    with pytest.raises(KeyError):
        api.search(query="x", case_id="case:missing")
    with pytest.raises(KeyError):
        api.search(query="x", case_id="alice")

    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]

    def _get(path: str):
        t = threading.Thread(target=server.handle_request, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    status, payload = _get("/api/search?q=github&limit=10")
    assert status == 200
    assert payload["counts"] == {"entities": 1, "evidence": 1, "edges": 1}
    assert payload["entities"][0]["value"] == "https://github.com/alice"

    status, payload = _get("/api/search?q=github&case=Search+Case")
    assert status == 200
    assert payload["case_id"] == case.id

    status, payload = _get("/api/search?q=github&type=profile")
    assert status == 200
    assert payload["type"] == "profile"
    assert payload["entities"][0]["id"] == profile.id
    assert payload["evidence"] == []

    status, payload = _get("/api/search")
    assert status == 400
    status, payload = _get("/api/search?q=github&type=bogus")
    assert status == 400
    status, payload = _get("/api/search?q=github&case=case:missing")
    assert status == 404

    status, payload = _get("/")
    assert status == 200
    assert any("/api/search" in item for item in payload["endpoints"])
    server.server_close()


def test_graph_api_case_summary(tmp_path):
    from urllib.error import HTTPError

    from unforgotten.core.graph import Evidence

    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Summary API", description="api summary")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "example.com"))
    store.add_entity_to_case(case.id, alice.id)
    store.add_entity_to_case(case.id, domain.id)
    store.upsert_edge(Edge.create(alice.id, domain.id, EdgeType.LINKS_TO))
    store.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
            observed_at="2026-06-01T00:00:00+00:00",
        )
    )
    store.add_evidence(
        Evidence.create(
            domain.id,
            kind="domain_dns",
            summary="dns records",
            source="dns",
            observed_at="2026-06-02T00:00:00+00:00",
        )
    )

    api = GraphApi(store=store)
    summary = api.case_summary(case_id=case.id)
    assert summary["case_id"] == case.id
    assert summary["member_count"] == 2
    assert summary["edge_count"] == 3
    assert summary["evidence_count"] == 2
    assert [item["id"] for item in summary["top_members"]] == [alice.id, domain.id]
    assert api.case_summary(case_id="Summary API")["case_id"] == case.id
    with pytest.raises(ValueError, match="case is required"):
        api.case_summary(case_id="   ")
    with pytest.raises(KeyError):
        api.case_summary(case_id="case:missing")
    with pytest.raises(KeyError):
        api.case_summary(case_id="alice")

    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]

    def _get(path: str):
        t = threading.Thread(target=server.handle_request, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        finally:
            t.join(timeout=2)

    status, payload = _get(f"/api/case-summary?case={case.id}")
    assert status == 200
    assert payload["label"] == "Summary API"
    assert payload["description"] == "api summary"
    assert payload["member_types"] == {"domain": 1, "username": 1}
    assert payload["evidence_kinds"] == {"domain_dns": 1, "username_probe": 1}
    status, payload = _get("/api/case-summary?case=Summary+API")
    assert status == 200
    assert payload["case_id"] == case.id
    status, payload = _get("/api/case-summary")
    assert status == 400
    status, payload = _get("/api/case-summary?case=case:missing")
    assert status == 404
    assert payload["error"] == "not_found"
    status, payload = _get("/api/case-summary?case=alice")
    assert status == 404

    status, payload = _get("/")
    assert status == 200
    assert any("/api/case-summary" in item for item in payload["endpoints"])
    server.server_close()


def test_graph_api_case_pack(tmp_path):
    import io
    import zipfile
    from urllib.error import HTTPError

    from unforgotten.core.graph import Evidence
    from unforgotten.export.report_pack import verify_report_pack

    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Pack Case", description="from api")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="Alice"))
    store.add_entity_to_case(case.id, alice.id)
    store.add_evidence(
        Evidence.create(
            alice.id,
            kind="username_probe",
            summary="github: found",
            source="provider:github",
        )
    )
    api = GraphApi(store=store)
    filename, payload = api.case_pack(case_id=case.id)
    assert filename == "pack-case-case-pack.zip"
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert "manifest.json" in archive.namelist()
        assert "case.html" in archive.namelist()
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["case_id"] == case.id
        assert manifest["evidence_count"] == 1
        out = tmp_path / "api-pack.zip"
        out.write_bytes(payload)
        assert verify_report_pack(out)["ok"] is True

    # Resolves by case label too.
    filename, payload = api.case_pack(case_id="Pack Case", formats="md")
    assert filename == "pack-case-case-pack.zip"
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert "case.md" in archive.namelist()
        assert "case.html" not in archive.namelist()
    with pytest.raises(KeyError):
        api.case_pack(case_id="case:missing")
    with pytest.raises(KeyError):
        api.case_pack(case_id="alice")

    server = serve_graph_api(host="127.0.0.1", port=0, store=store)
    port = server.server_address[1]

    def _get(path: str):
        t = threading.Thread(target=server.handle_request, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read()
        finally:
            t.join(timeout=2)

    status, headers, body = _get(f"/api/case-pack?case={case.id}&formats=html,md")
    assert status == 200
    assert headers["Content-Type"] == "application/zip"
    assert "pack-case-case-pack.zip" in headers["Content-Disposition"]
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        assert {"manifest.json", "case.html", "case.md", "case.json"} <= set(archive.namelist())

    status, _headers, body = _get(f"/api/case-pack?case={case.id}&formats=md")
    assert status == 200
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        assert "case.md" in archive.namelist()
        assert "case.html" not in archive.namelist()

    status, _headers, _body = _get("/api/case-pack")
    assert status == 400
    status, _headers, _body = _get("/api/case-pack?case=case:missing")
    assert status == 404
    status, _headers, _body = _get(f"/api/case-pack?case={case.id}&formats=docx")
    assert status == 400

    status, _headers, body = _get("/")
    assert status == 200
    root = json.loads(body)
    assert any("/api/case-pack" in item for item in root["endpoints"])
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
