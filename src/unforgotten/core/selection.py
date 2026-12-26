from __future__ import annotations

from unforgotten.core.contracts import Provider
from unforgotten.providers.registry import ProviderRegistry


def select_providers(
    registry: ProviderRegistry,
    *,
    platforms: list[str] | None = None,
    categories: list[str] | None = None,
    exclude_platforms: list[str] | None = None,
    exclude_categories: list[str] | None = None,
    include_nsfw: bool = False,
    max_platforms: int | None = None,
    favorites: list[str] | None = None,
) -> list[Provider]:
    """Single selection path shared by the CLI preview and the scan coordinator.

    Keeping this in one place is what guarantees the progress total matches the
    providers the engine actually scans.
    """
    selected = registry.list(include_nsfw=include_nsfw)
    effective_platforms = platforms
    if not platforms and not categories and favorites:
        effective_platforms = favorites
    if effective_platforms:
        wanted = {p.lower() for p in effective_platforms}
        selected = [
            p
            for p in selected
            if p.metadata.id.lower() in wanted or p.metadata.name.lower() in wanted
        ]
    if categories:
        wanted_categories = {c.lower() for c in categories}
        selected = [p for p in selected if p.metadata.category.lower() in wanted_categories]
    if exclude_platforms:
        blocked = {p.lower() for p in exclude_platforms}
        selected = [
            p
            for p in selected
            if p.metadata.id.lower() not in blocked and p.metadata.name.lower() not in blocked
        ]
    if exclude_categories:
        blocked_categories = {c.lower() for c in exclude_categories}
        selected = [p for p in selected if p.metadata.category.lower() not in blocked_categories]
    if max_platforms is not None and max_platforms > 0:
        selected = selected[:max_platforms]

    seen: set[str] = set()
    providers: list[Provider] = []
    for provider in selected:
        pid = provider.metadata.id
        if pid in seen:
            continue
        seen.add(pid)
        providers.append(provider)
    return providers
