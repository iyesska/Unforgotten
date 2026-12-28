from __future__ import annotations

import json

import unforgotten.core.app as app_module
from unforgotten.cli.app import main
from unforgotten.core.models import Confidence, MatchStatus, QueryMethod, ScanResult


def test_graph_build_export_and_subgraph(monkeypatch, tmp_path, capsys):
    # Isolate stores to temp dir.
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")

    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    class FakeEngine:
        def __init__(self, *, options, cache):
            pass

        async def scan(self, usernames, providers, progress_callback=None):
            results = []
            for username in usernames:
                results.append(
                    ScanResult(
                        username=username,
                        provider_id="github",
                        provider_name="GitHub",
                        category="development",
                        site_url="https://github.com",
                        profile_url=f"https://github.com/{username}",
                        status=MatchStatus.FOUND,
                        confidence=Confidence.HIGH,
                        reason="mock",
                        evidence="ok",
                        method=QueryMethod.JSON_MARKERS,
                        http_status=200,
                        elapsed_ms=1,
                        checked_at="2026-01-01T00:00:00+00:00",
                    )
                )
            return results

    monkeypatch.setattr(app_module, "SearchEngine", FakeEngine)

    # Run a scan (saves history + projects graph through real app path).
    code = main(["--no-color", "scan", "alice", "--no-banner", "--no-progress"])
    assert code == 0
    _ = capsys.readouterr().out

    # Export graph subgraph by username.
    out = tmp_path / "graph.json"
    code = main(["--no-color", "graph", "export", "--username", "alice", "--output", str(out)])
    assert code == 0
    msg = capsys.readouterr().out
    assert "Graph exported" in msg
    data = json.loads(out.read_text(encoding="utf-8"))
    assert any(n["type"] == "username" and n["value"] == "alice" for n in data["nodes"])

    # Stats should show nodes.
    code = main(["--no-color", "graph", "stats"])
    assert code == 0
    stats = capsys.readouterr().out
    assert "Nodes:" in stats
    assert "username: 1" in stats

    code = main(["--no-color", "graph", "stats", "--json"])
    assert code == 0
    stats_payload = json.loads(capsys.readouterr().out)
    assert stats_payload["nodes"] >= 1
    assert stats_payload["by_type"].get("username") == 1

    code = main(["--no-color", "graph", "entities", "--type", "username", "--json"])
    assert code == 0
    entities_payload = json.loads(capsys.readouterr().out)
    assert any(e["value"] == "alice" for e in entities_payload)

    code = main(["--no-color", "graph", "entities", "--search", "ali", "--json"])
    assert code == 0
    search_payload = json.loads(capsys.readouterr().out)
    assert any(e["value"] == "alice" for e in search_payload)

    # Build-from-history should be idempotent/safe (projects again).
    code = main(["--no-color", "graph", "build-from-history"])
    assert code == 0
    built = capsys.readouterr().out
    assert "Projected 1 investigations into graph" in built

    # Subgraph by username should include evidence.
    code = main(["--no-color", "graph", "subgraph", "--username", "alice", "--depth", "2"])
    assert code == 0
    sg_out = capsys.readouterr().out
    sg = json.loads(sg_out)
    assert any(n["type"] == "username" and n["value"] == "alice" for n in sg["nodes"])
    assert len(sg["evidence"]) >= 1


def test_graph_import_cli_round_trip(monkeypatch, tmp_path, capsys):
    import unforgotten.core.app as app_module
    from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType, Evidence
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")

    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    root = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    profile = graph.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    graph.upsert_edge(
        Edge.create(root.id, profile.id, EdgeType.HAS_PROFILE, confidence=Confidence.HIGH)
    )
    graph.add_evidence(
        Evidence.create(root.id, kind="probe", summary="ok", source="provider:github")
    )

    json_out = tmp_path / "bundle.json"
    code = main(["--no-color", "graph", "export", "--output", str(json_out)])
    assert code == 0
    capsys.readouterr()

    code = main(["--no-color", "graph", "clear", "--yes"])
    assert code == 0
    capsys.readouterr()

    # Dry run validates without writing.
    code = main(["--no-color", "graph", "import", str(json_out), "--dry-run", "--json"])
    assert code == 0
    dry = json.loads(capsys.readouterr().out)
    assert dry["dry_run"] is True
    assert dry["nodes"] == 2
    assert dry["edges"] == 1
    assert dry["evidence"] == 1
    assert graph.list_entities(limit=10) == []

    code = main(["--no-color", "graph", "import", str(json_out)])
    assert code == 0
    msg = capsys.readouterr().out
    assert "Graph imported: nodes=2, edges=1, evidence=1, skipped=0" in msg
    assert graph.get_entity(root.id) is not None
    assert len(graph.list_edges(limit=10)) == 1
    assert len(graph.list_evidence(limit=10)) == 1

    graphml_out = tmp_path / "bundle.graphml"
    code = main(["--no-color", "graph", "export", "--output", str(graphml_out)])
    assert code == 0
    capsys.readouterr()

    code = main(["--no-color", "graph", "clear", "--yes"])
    assert code == 0
    capsys.readouterr()

    code = main(["--no-color", "graph", "import", str(graphml_out)])
    assert code == 0
    gm = capsys.readouterr().out
    assert "nodes=2, edges=1" in gm
    assert graph.get_entity(root.id) is not None

    missing = tmp_path / "nope.json"
    code = main(["--no-color", "graph", "import", str(missing)])
    assert code == 2


def test_graph_correlate_cli(monkeypatch, tmp_path, capsys):
    import unforgotten.core.app as app_module
    from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    alice = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    profile = graph.upsert_entity(
        Entity.create(
            EntityType.PROFILE,
            "https://github.com/alice",
            label="GitHub/alice",
            properties={"provider_id": "github", "category": "development"},
        )
    )
    graph.upsert_edge(
        Edge.create(alice.id, profile.id, EdgeType.HAS_PROFILE, confidence=Confidence.HIGH)
    )

    code = main(["--no-color", "graph", "correlate", "alice", "--json"])
    assert code == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1
    assert rows[0]["username"] == "alice"
    assert rows[0]["score"] > 0
    assert rows[0]["breakdown"]["providers"] == 0

    code = main(["--no-color", "graph", "correlate"])
    assert code == 0
    table_out = capsys.readouterr().out
    assert "Cross-platform correlation" in table_out
    assert "alice" in table_out
    assert "Total: 1" in table_out

    code = main(["--no-color", "graph", "correlate", "alice", "--min-score", "100"])
    assert code == 0
    assert "No username correlation scores found" in capsys.readouterr().out

    code = main(["--no-color", "graph", "correlate", "missing-user"])
    assert code == 2


def test_graph_pivot_runs_single_transform(monkeypatch, tmp_path, capsys):
    import unforgotten.core.app as app_module
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")

    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    class FakeEngine:
        def __init__(self, *, options, cache):
            pass

        async def scan(self, usernames, providers, progress_callback=None):
            assert [p.metadata.id for p in providers] == ["github"]
            return [
                ScanResult(
                    username=usernames[0],
                    provider_id="github",
                    provider_name="GitHub",
                    category="development",
                    site_url="https://github.com",
                    profile_url=f"https://github.com/{usernames[0]}",
                    status=MatchStatus.FOUND,
                    confidence=Confidence.HIGH,
                    reason="mock",
                    evidence="ok",
                    method=QueryMethod.JSON_MARKERS,
                    http_status=200,
                    elapsed_ms=1,
                    checked_at="2026-01-01T00:00:00+00:00",
                )
            ]

    monkeypatch.setattr(app_module, "SearchEngine", FakeEngine)

    code = main(["--no-color", "graph", "pivot", "alice", "--transform", "github", "--no-history"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Pivot complete: provider:github" in out

    nodes = graph.list_entities(limit=100)
    assert any(
        n.type.value == "profile" and n.properties.get("provider_id") == "github" for n in nodes
    )

    code = main(["--no-color", "graph", "evidence", "--username", "alice"])
    assert code == 0
    ev_out = capsys.readouterr().out
    assert "Graph evidence" in ev_out
    assert "Total: 2" in ev_out
    assert "github" in ev_out.lower()


def test_graph_case_commands(monkeypatch, tmp_path, capsys):
    import unforgotten.core.app as app_module
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")

    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    code = main(["--no-color", "graph", "case", "create", "Case Alpha", "--description", "demo"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Case created:" in out
    case_id = (
        [line for line in out.splitlines() if line.startswith("Case created:")][0]
        .split(":", 1)[1]
        .strip()
    )

    code = main(["--no-color", "graph", "case", "list"])
    assert code == 0
    listed = capsys.readouterr().out
    assert "Case Alpha" in listed

    code = main(["--no-color", "graph", "case", "show", case_id])
    assert code == 0
    shown = capsys.readouterr().out
    assert case_id in shown
    assert "demo" in shown

    # attach an existing entity to the case
    from unforgotten.core.graph import Entity, EntityType

    domain = graph.upsert_entity(Entity.create(EntityType.DOMAIN, "github.com", label="github.com"))
    code = main(["--no-color", "graph", "case", "add-entity", case_id, domain.id])
    assert code == 0
    added = capsys.readouterr().out
    assert "Attached entity to case" in added

    code = main(["--no-color", "graph", "subgraph", "--case", case_id, "--depth", "1"])
    assert code == 0
    sg = json.loads(capsys.readouterr().out)
    assert any(n["id"] == domain.id for n in sg["nodes"])
    assert any(e["type"] == "part_of_case" for e in sg["edges"])

    code = main(["--no-color", "graph", "case", "members", case_id])
    assert code == 0
    members_out = capsys.readouterr().out
    assert "github.com" in members_out
    assert domain.id in members_out

    code = main(["--no-color", "graph", "case", "show", case_id, "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["case"]["id"] == case_id
    assert any(m["id"] == domain.id for m in payload["members"])

    code = main(["--no-color", "graph", "case", "list", "--json"])
    assert code == 0
    case_list = json.loads(capsys.readouterr().out)
    row = next(c for c in case_list if c["id"] == case_id)
    assert row["member_count"] == 1

    code = main(["--no-color", "graph", "case", "remove-entity", case_id, domain.id])
    assert code == 0
    removed_out = capsys.readouterr().out
    assert "Detached entity from case" in removed_out

    code = main(["--no-color", "graph", "case", "members", case_id, "--json"])
    assert code == 0
    members_payload = json.loads(capsys.readouterr().out)
    assert members_payload["members"] == []


def test_scan_can_attach_to_case(monkeypatch, tmp_path, capsys):
    import unforgotten.core.app as app_module
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")

    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    class FakeEngine:
        def __init__(self, *, options, cache):
            pass

        async def scan(self, usernames, providers, progress_callback=None):
            return [
                ScanResult(
                    username=usernames[0],
                    provider_id="github",
                    provider_name="GitHub",
                    category="development",
                    site_url="https://github.com",
                    profile_url=f"https://github.com/{usernames[0]}",
                    status=MatchStatus.FOUND,
                    confidence=Confidence.HIGH,
                    reason="mock",
                    evidence="ok",
                    method=QueryMethod.JSON_MARKERS,
                    http_status=200,
                    elapsed_ms=1,
                    checked_at="2026-01-01T00:00:00+00:00",
                )
            ]

    monkeypatch.setattr(app_module, "SearchEngine", FakeEngine)

    code = main(["--no-color", "graph", "case", "create", "Case B"])
    assert code == 0
    out = capsys.readouterr().out
    case_id = (
        [line for line in out.splitlines() if line.startswith("Case created:")][0]
        .split(":", 1)[1]
        .strip()
    )

    code = main(["--no-color", "scan", "alice", "--case", case_id, "--no-banner", "--no-progress"])
    assert code == 0
    _ = capsys.readouterr().out

    username = [n for n in graph.list_entities(entity_type="username", limit=10)][0]
    sg = graph.subgraph(username.id, depth=2)
    assert any(n["type"] == "case" and n["id"] == case_id for n in sg["nodes"])
    assert any(e["type"] == "part_of_case" for e in sg["edges"])


def test_graph_local_pivot_domain_from_profile(monkeypatch, tmp_path, capsys):
    import unforgotten.core.app as app_module
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")

    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    # Seed a profile entity.
    from unforgotten.core.graph import Entity, EntityType

    profile = graph.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )

    code = main(
        ["--no-color", "graph", "local-pivot", profile.id, "--transform", "builtin:domain-from-url"]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Local pivot complete" in out

    domains = graph.list_entities(entity_type="domain")
    assert any(d.value == "github.com" for d in domains)
    sg = graph.subgraph(profile.id, depth=1)
    assert any(n["type"] == "domain" and n["value"] == "github.com" for n in sg["nodes"])


def test_graph_local_pivot_all_matching(monkeypatch, tmp_path, capsys):
    import unforgotten.core.app as app_module
    from unforgotten.core.graph import Entity, EntityType
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")

    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    graph.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    graph.upsert_entity(
        Entity.create(EntityType.URL, "https://gitlab.com/alice", label="gitlab url")
    )

    code = main(
        [
            "--no-color",
            "graph",
            "local-pivot",
            "--all-matching",
            "--transform",
            "builtin:domain-from-url",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Local pivot complete" in out
    assert "sources=2" in out

    domains = {d.value for d in graph.list_entities(entity_type="domain", limit=100)}
    assert "github.com" in domains
    assert "gitlab.com" in domains


def test_graph_run_transform_local_and_provider(monkeypatch, tmp_path, capsys):
    import unforgotten.core.app as app_module
    from unforgotten.core.graph import Entity, EntityType
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")

    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)

    # local transform run
    profile = graph.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    code = main(
        ["--no-color", "graph", "run", profile.id, "--transform", "builtin:domain-from-url"]
    )
    assert code == 0
    _ = capsys.readouterr().out
    assert any(
        d.value == "github.com" for d in graph.list_entities(entity_type="domain", limit=100)
    )

    # provider transform run on username entity
    username = graph.upsert_entity(Entity.create(EntityType.USERNAME, "alice", label="alice"))

    class FakeEngine:
        def __init__(self, *, options, cache):
            pass

        async def scan(self, usernames, providers, progress_callback=None):
            return [
                ScanResult(
                    username=usernames[0],
                    provider_id="github",
                    provider_name="GitHub",
                    category="development",
                    site_url="https://github.com",
                    profile_url=f"https://github.com/{usernames[0]}",
                    status=MatchStatus.FOUND,
                    confidence=Confidence.HIGH,
                    reason="mock",
                    evidence="ok",
                    method=QueryMethod.JSON_MARKERS,
                    http_status=200,
                    elapsed_ms=1,
                    checked_at="2026-01-01T00:00:00+00:00",
                )
            ]

    monkeypatch.setattr(app_module, "SearchEngine", FakeEngine)
    code = main(
        [
            "--no-color",
            "graph",
            "run",
            username.id,
            "--transform",
            "provider:github",
            "--no-history",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Transform complete: provider:github" in out
