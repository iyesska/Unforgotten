from __future__ import annotations

from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType
from unforgotten.storage.graph import GraphStore


def _chain(store: GraphStore):
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    profile = store.upsert_entity(
        Entity.create(EntityType.PROFILE, "https://github.com/alice", label="GitHub/alice")
    )
    provider = store.upsert_entity(Entity.create(EntityType.PROVIDER, "github", label="GitHub"))
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "github.com"))
    bob = store.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))
    store.upsert_edge(
        Edge.create(alice.id, profile.id, EdgeType.HAS_PROFILE, confidence=Confidence.HIGH)
    )
    store.upsert_edge(Edge.create(profile.id, provider.id, EdgeType.FOUND_ON))
    store.upsert_edge(Edge.create(provider.id, domain.id, EdgeType.LINKS_TO))
    # Shortcut: alice -> bob directly, plus bob -> domain (shorter than the 3-hop chain).
    store.upsert_edge(Edge.create(alice.id, bob.id, EdgeType.SAME_HANDLE_AS))
    store.upsert_edge(Edge.create(bob.id, domain.id, EdgeType.LINKS_TO))
    return alice, profile, provider, domain, bob


def test_find_entity_resolves_id_then_value_case_insensitive(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice, profile, provider, domain, bob = _chain(store)
    assert store.find_entity(alice.id).id == alice.id
    assert store.find_entity("ALICE").id == alice.id
    assert store.find_entity("github.com").id == domain.id
    assert store.find_entity("GitHub").id == provider.id
    assert store.find_entity("  ") is None
    assert store.find_entity("does-not-exist") is None


def test_shortest_path_returns_shortest_chain(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice, profile, provider, domain, bob = _chain(store)
    result = store.shortest_path(alice.id, domain.id, max_depth=5)
    assert result is not None
    assert result["found"] is True
    assert result["hops"] == 2
    node_ids = [node["id"] for node in result["nodes"]]
    edge_ids = [edge["id"] for edge in result["edges"]]
    assert node_ids == [alice.id, bob.id, domain.id]
    assert len(edge_ids) == 2
    assert result["source"]["value"] == "alice"
    assert result["target"]["value"] == "github.com"

    long_path = store.shortest_path(alice.id, provider.id, max_depth=5)
    assert long_path is not None and long_path["found"] is True
    assert long_path["hops"] == 2
    assert [n["id"] for n in long_path["nodes"]] == [alice.id, profile.id, provider.id]


def test_shortest_path_respects_depth_direction_and_limits(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice, profile, provider, domain, bob = _chain(store)

    limited = store.shortest_path(alice.id, domain.id, max_depth=1)
    assert limited is not None
    assert limited["found"] is False
    assert limited["nodes"] == []
    assert limited["explored"] >= 2

    forward = store.shortest_path(alice.id, domain.id, max_depth=5, directed=True)
    assert forward is not None and forward["found"] is True
    assert [n["id"] for n in forward["nodes"]] == [alice.id, bob.id, domain.id]

    reverse = store.shortest_path(domain.id, alice.id, max_depth=5, directed=True)
    assert reverse is not None and reverse["found"] is False

    reverse_undirected = store.shortest_path(domain.id, alice.id, max_depth=5)
    assert reverse_undirected is not None and reverse_undirected["found"] is True
    assert reverse_undirected["hops"] == 2

    same = store.shortest_path(alice.id, alice.id)
    assert same is not None and same["found"] is True and same["hops"] == 0

    capped = store.shortest_path(alice.id, domain.id, max_depth=5, max_nodes=2)
    assert capped is not None and capped["found"] is False

    assert store.shortest_path("username:ghost", alice.id) is None
