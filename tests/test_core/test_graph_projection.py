from __future__ import annotations

from unforgotten.core.graph_projection import GraphProjection
from unforgotten.core.models import (
    Confidence,
    Investigation,
    MatchStatus,
    QueryMethod,
    ScanResult,
    UsernameScan,
)
from unforgotten.storage.graph import GraphStore


def _investigation() -> Investigation:
    inv = Investigation(id="inv1", usernames=["alice"], started_at="2026-01-01T00:00:00+00:00")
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
                    confidence=Confidence.HIGH,
                    reason="HTTP 200",
                    evidence="login=alice",
                    method=QueryMethod.JSON_MARKERS,
                    http_status=200,
                    elapsed_ms=10,
                    checked_at="2026-01-01T00:00:00+00:00",
                    final_url="https://github.com/alice",
                ),
                ScanResult(
                    username="alice",
                    provider_id="gitlab",
                    provider_name="GitLab",
                    category="development",
                    site_url="https://gitlab.com",
                    profile_url=None,
                    status=MatchStatus.NOT_FOUND,
                    confidence=Confidence.HIGH,
                    reason="HTTP 404",
                    evidence="",
                    method=QueryMethod.JSON_MARKERS,
                    http_status=404,
                    elapsed_ms=11,
                    checked_at="2026-01-01T00:00:00+00:00",
                ),
            ],
        )
    )
    return inv


def test_graph_projection_projects_investigation(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    projection = GraphProjection(store=store)

    counts = projection.project_investigation(_investigation())

    assert counts["entities"] > 0
    assert counts["edges"] > 0
    assert counts["evidence"] > 0

    usernames = store.list_entities(entity_type="username")
    profiles = store.list_entities(entity_type="profile")
    providers = store.list_entities(entity_type="provider")
    assert len(usernames) == 1
    assert usernames[0].value == "alice"
    assert len(profiles) == 1
    assert profiles[0].properties["provider_id"] == "github"
    assert {p.value for p in providers} >= {"github", "gitlab"}

    graph = store.subgraph(usernames[0].id, depth=2)
    edge_types = {e["type"] for e in graph["edges"]}
    node_types = {n["type"] for n in graph["nodes"]}
    assert "has_profile" in edge_types
    assert "found_on" in edge_types
    assert "links_to" in edge_types
    assert "domain" in node_types


def test_graph_projection_links_username_to_case(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("Case A")
    projection = GraphProjection(store=store)
    inv = _investigation()
    inv.options["case_id"] = case.id

    projection.project_investigation(inv)

    usernames = store.list_entities(entity_type="username")
    graph = store.subgraph(usernames[0].id, depth=2)
    edge_types = {e["type"] for e in graph["edges"]}
    node_types = {n["type"] for n in graph["nodes"]}
    assert "part_of_case" in edge_types
    assert "case" in node_types
