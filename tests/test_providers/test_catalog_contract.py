from __future__ import annotations

import pytest

from unforgotten.providers.registry import builtin_providers


@pytest.mark.parametrize("provider", builtin_providers(), ids=lambda p: p.metadata.id)
def test_provider_contract(provider):
    meta = provider.metadata
    assert meta.id == meta.id.strip().lower()
    assert meta.name.strip()
    assert meta.category.strip()
    assert meta.profile_url_template.startswith("https://")
    assert "{username}" in meta.profile_url_template

    request = provider.build_request("alice")
    assert request.method in {"GET", "POST", "HEAD"}
    assert request.url.startswith("https://")
    assert "{username}" not in request.url

    fallbacks = provider.build_fallback_requests("alice")
    assert isinstance(fallbacks, list)
    for extra in fallbacks:
        assert extra.method in {"GET", "POST", "HEAD"}
        assert extra.url.startswith("https://")
