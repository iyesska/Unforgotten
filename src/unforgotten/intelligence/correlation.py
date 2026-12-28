from __future__ import annotations

from collections import defaultdict
from typing import Any
from urllib.parse import urlsplit

from unforgotten.core.graph import Confidence, EdgeType, Entity, EntityType, entity_id
from unforgotten.storage.graph import GraphStore

_CONFIDENCE_WEIGHTS = {
    Confidence.HIGH: 12,
    Confidence.MEDIUM: 6,
    Confidence.LOW: 2,
    Confidence.NONE: 0,
}


def _domain_from_url(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    try:
        return (urlsplit(raw).hostname or "").strip().lower()
    except Exception:  # noqa: BLE001
        return ""


def _level_for(score: int) -> str:
    if score >= 60:
        return "high"
    if score >= 30:
        return "medium"
    if score > 0:
        return "low"
    return "none"


def score_username(store: GraphStore, username_entity: Entity) -> dict[str, Any]:
    """Score cross-platform corroboration for one username entity in the graph."""
    edges = store.list_edges(source_id=username_entity.id, limit=1000)
    profile_links: dict[str, Confidence] = {}
    for edge in edges:
        if edge.type != EdgeType.HAS_PROFILE:
            continue
        existing = profile_links.get(edge.target_id)
        if existing is None or _CONFIDENCE_WEIGHTS[edge.confidence] > _CONFIDENCE_WEIGHTS[existing]:
            profile_links[edge.target_id] = edge.confidence

    profiles: list[tuple[Entity, Confidence]] = []
    for profile_id, confidence in profile_links.items():
        profile = store.get_entity(profile_id)
        if profile is not None and profile.type == EntityType.PROFILE:
            profiles.append((profile, confidence))

    domains: set[str] = set()
    categories: set[str] = set()
    providers: set[str] = set()
    for profile, _confidence in profiles:
        props = profile.properties
        category = str(props.get("category") or "").strip().lower()
        if category:
            categories.add(category)
        provider = str(props.get("provider_id") or props.get("provider_name") or "").strip()
        if provider:
            providers.add(provider)
        host = _domain_from_url(str(props.get("profile_url") or profile.value))
        if host:
            domains.add(host)
        profile_edges = store.list_edges(source_id=profile.id, limit=200)
        for edge in profile_edges:
            if edge.type != EdgeType.LINKS_TO:
                continue
            target = store.get_entity(edge.target_id)
            if target is not None and target.type == EntityType.DOMAIN and target.value:
                domains.add(target.value.strip().lower())

    base_points = sum(_CONFIDENCE_WEIGHTS[conf] for _profile, conf in profiles)
    profile_points = min(base_points, 48)
    category_points = min(len(categories) * 6, 24)
    domain_points = min(len(domains) * 4, 16)
    if len(providers) >= 4:
        provider_points = 12
    elif len(providers) >= 2:
        provider_points = 8
    else:
        provider_points = 0
    score = min(profile_points + category_points + domain_points + provider_points, 100)

    high_confidence = sum(1 for _p, conf in profiles if conf == Confidence.HIGH)
    reasons: list[str] = []
    if profiles:
        reasons.append(f"{len(profiles)} linked profile(s) across {len(providers)} provider(s)")
    else:
        reasons.append("no linked profiles in graph")
    if high_confidence:
        reasons.append(f"{high_confidence} high-confidence link(s)")
    if categories:
        reasons.append("categories: " + ", ".join(sorted(categories)))
    if domains:
        reasons.append("domains: " + ", ".join(sorted(domains)))

    return {
        "username": username_entity.value,
        "username_id": username_entity.id,
        "score": score,
        "level": _level_for(score),
        "profiles": len(profiles),
        "providers": len(providers),
        "high_confidence_profiles": high_confidence,
        "categories": sorted(categories),
        "domains": sorted(domains),
        "reasons": reasons,
        "breakdown": {
            "profiles": profile_points,
            "categories": category_points,
            "domains": domain_points,
            "providers": provider_points,
        },
    }


def correlate_graph(
    store: GraphStore,
    *,
    username: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Rank username entities by cross-platform graph corroboration score."""
    if username:
        target = store.get_entity(entity_id(EntityType.USERNAME, username))
        if target is None or target.type != EntityType.USERNAME:
            return []
        return [score_username(store, target)]

    entities = store.list_entities(entity_type=EntityType.USERNAME, limit=max(1, limit))
    rows = [score_username(store, entity) for entity in entities]
    ranked = [row for row in rows if row["profiles"] > 0]
    ranked.sort(key=lambda row: (-int(row["score"]), str(row["username"]).lower()))
    return ranked


def correlation_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate counts by correlation level for reporting."""
    by_level: dict[str, int] = defaultdict(int)
    for row in rows:
        by_level[str(row.get("level", "none"))] += 1
    return {
        "total": len(rows),
        "by_level": dict(sorted(by_level.items())),
        "top_score": max((int(row.get("score", 0)) for row in rows), default=0),
    }
