from __future__ import annotations

from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType
from unforgotten.intelligence.correlation import (
    correlate_graph,
    correlation_summary,
    score_username,
)
from unforgotten.storage.graph import GraphStore


def _add_profile(
    store: GraphStore,
    username: Entity,
    *,
    provider_id: str,
    category: str,
    url: str,
    confidence: Confidence = Confidence.HIGH,
) -> Entity:
    profile = store.upsert_entity(
        Entity.create(
            EntityType.PROFILE,
            url,
            label=f"{provider_id}/x",
            properties={
                "provider_id": provider_id,
                "category": category,
                "profile_url": url,
            },
        )
    )
    store.upsert_edge(
        Edge.create(username.id, profile.id, EdgeType.HAS_PROFILE, confidence=confidence)
    )
    return profile


def test_correlation_score_high_with_multiple_providers(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    _add_profile(
        store, alice, provider_id="github", category="development", url="https://github.com/alice"
    )
    _add_profile(
        store, alice, provider_id="gitlab", category="development", url="https://gitlab.com/alice"
    )
    _add_profile(
        store, alice, provider_id="reddit", category="social", url="https://reddit.com/u/alice"
    )
    _add_profile(
        store,
        alice,
        provider_id="medium",
        category="blogging",
        url="https://medium.com/@alice",
        confidence=Confidence.MEDIUM,
    )

    row = score_username(store, alice)
    # Profiles: 12+12+12+6 = 42; categories: 3*6 = 18; domains: 4*4 = 16;
    # providers: 4 providers -> 12. Total = 88.
    assert row["score"] == 88
    assert row["level"] == "high"
    assert row["profiles"] == 4
    assert row["providers"] == 4
    assert row["high_confidence_profiles"] == 3
    assert row["categories"] == ["blogging", "development", "social"]
    assert "github.com" in row["domains"]
    assert row["breakdown"] == {"profiles": 42, "categories": 18, "domains": 16, "providers": 12}
    assert any("4 linked profile(s)" in reason for reason in row["reasons"])


def test_correlation_score_low_for_single_profile(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    bob = store.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))
    _add_profile(
        store,
        bob,
        provider_id="github",
        category="development",
        url="https://github.com/bob",
        confidence=Confidence.LOW,
    )
    row = score_username(store, bob)
    # Profiles: 2; categories: 6; domains: 4; providers: 0. Total = 12.
    assert row["score"] == 12
    assert row["level"] == "low"
    assert row["providers"] == 1


def test_correlation_uses_linked_domain_entities(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    carol = store.upsert_entity(Entity.create(EntityType.USERNAME, "carol"))
    profile = _add_profile(
        store,
        carol,
        provider_id="mastodon",
        category="social",
        url="https://example.social/@carol",
    )
    domain = store.upsert_entity(Entity.create(EntityType.DOMAIN, "cdn.example.org"))
    store.upsert_edge(Edge.create(profile.id, domain.id, EdgeType.LINKS_TO))

    row = score_username(store, carol)
    assert "cdn.example.org" in row["domains"]
    assert "example.social" in row["domains"]


def test_correlate_graph_ranks_and_filters(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    alice = store.upsert_entity(Entity.create(EntityType.USERNAME, "alice"))
    bob = store.upsert_entity(Entity.create(EntityType.USERNAME, "bob"))
    store.upsert_entity(Entity.create(EntityType.USERNAME, "ghost"))
    _add_profile(
        store, alice, provider_id="github", category="development", url="https://github.com/alice"
    )
    _add_profile(
        store, bob, provider_id="github", category="development", url="https://github.com/bob"
    )
    _add_profile(
        store, bob, provider_id="reddit", category="social", url="https://reddit.com/u/bob"
    )

    ranked = correlate_graph(store)
    assert [row["username"] for row in ranked] == ["bob", "alice"]
    assert ranked[0]["score"] > ranked[1]["score"]

    single = correlate_graph(store, username="alice")
    assert len(single) == 1
    assert single[0]["username"] == "alice"

    ghost = correlate_graph(store, username="ghost")
    assert len(ghost) == 1
    assert ghost[0]["score"] == 0
    assert ghost[0]["level"] == "none"

    assert correlate_graph(store, username="nobody") == []
    summary = correlation_summary(ranked)
    assert summary["total"] == 2
    assert summary["top_score"] == ranked[0]["score"]
