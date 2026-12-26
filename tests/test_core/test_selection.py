from __future__ import annotations

from unforgotten.core.selection import select_providers
from unforgotten.providers.registry import ProviderRegistry


def _ids(providers):
    return [p.metadata.id for p in providers]


def test_selection_filters_case_insensitively():
    registry = ProviderRegistry()
    assert _ids(select_providers(registry, platforms=["GITHUB"])) == ["github"]
    video = select_providers(registry, categories=["Video"])
    assert {"peertube-blender", "tilvids", "vimeo", "youtube"} <= set(_ids(video))
    assert all(p.metadata.category == "video" for p in video)


def test_selection_category_filter_only_returns_category():
    registry = ProviderRegistry()
    selected = select_providers(registry, categories=["video"])
    assert selected
    assert all(p.metadata.category == "video" for p in selected)


def test_selection_excludes_platforms_and_categories():
    registry = ProviderRegistry()
    selected = select_providers(
        registry,
        categories=["development"],
        exclude_platforms=["github"],
        max_platforms=3,
    )
    assert len(selected) == 3
    assert all(p.metadata.id != "github" for p in selected)
    assert all(p.metadata.category == "development" for p in selected)


def test_selection_uses_favorites_only_without_explicit_filters():
    registry = ProviderRegistry()
    favorites = ["github", "reddit"]
    with_favorites = select_providers(registry, favorites=favorites)
    assert sorted(_ids(with_favorites)) == ["github", "reddit"]
    explicit = select_providers(registry, platforms=["pypi"], favorites=favorites)
    assert _ids(explicit) == ["pypi"]


def test_selection_dedupes_and_limits():
    registry = ProviderRegistry()
    selected = select_providers(registry, max_platforms=5)
    assert len(selected) == 5
    assert len(_ids(selected)) == len(set(_ids(selected)))
