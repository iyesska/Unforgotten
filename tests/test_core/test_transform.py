from __future__ import annotations

import pytest

from unforgotten.core.graph import Entity, EntityType
from unforgotten.core.models import Confidence as ProbeConfidence
from unforgotten.core.models import MatchStatus, QueryMethod, ScanResult
from unforgotten.core.transform import TransformContext
from unforgotten.core.transforms import ProviderTransform
from unforgotten.providers.catalog import GitHubProvider


def _result(
    *, status: MatchStatus, profile_url: str | None, final_url: str | None = None
) -> ScanResult:
    return ScanResult(
        username="alice",
        provider_id="github",
        provider_name="GitHub",
        category="development",
        site_url="https://github.com",
        profile_url=profile_url,
        status=status,
        confidence=ProbeConfidence.HIGH
        if status in {MatchStatus.FOUND, MatchStatus.NOT_FOUND}
        else ProbeConfidence.LOW,
        reason="ok",
        evidence="evidence",
        method=QueryMethod.JSON_MARKERS,
        http_status=200 if status == MatchStatus.FOUND else 404,
        elapsed_ms=12,
        checked_at="2026-01-01T00:00:00+00:00",
        final_url=final_url,
    )


def test_provider_transform_metadata():
    t = ProviderTransform(GitHubProvider())
    assert t.id == "provider:github"
    assert EntityType.USERNAME in t.input_types
    assert t.supports(Entity.create(EntityType.USERNAME, "alice"))
    assert not t.supports(Entity.create(EntityType.DOMAIN, "example.com"))


def test_provider_transform_maps_found_result_to_graph():
    t = ProviderTransform(GitHubProvider())
    source = Entity.create(EntityType.USERNAME, "alice")
    ctx = TransformContext(run_id="run1")
    result = _result(
        status=MatchStatus.FOUND,
        profile_url="https://github.com/alice",
        final_url="https://github.com/alice",
    )

    out = t.result_to_graph(source, result, ctx=ctx)

    types = {e.type for e in out.entities}
    assert EntityType.PROVIDER in types
    assert EntityType.PROFILE in types
    edge_types = {e.type.value for e in out.edges}
    assert "has_profile" in edge_types
    assert "found_on" in edge_types
    assert "derived_from" in edge_types
    assert len(out.evidence) == 1
    assert out.evidence[0].kind == "username_probe"
    assert out.evidence[0].data["status"] == "found"


def test_provider_transform_not_found_has_no_profile_node():
    t = ProviderTransform(GitHubProvider())
    source = Entity.create(EntityType.USERNAME, "alice")
    result = _result(status=MatchStatus.NOT_FOUND, profile_url=None)

    out = t.result_to_graph(source, result)

    assert all(e.type != EntityType.PROFILE for e in out.entities)
    assert len(out.evidence) == 1
    assert out.evidence[0].data["status"] == "not_found"


@pytest.mark.asyncio
async def test_provider_transform_run_not_implemented_directly():
    t = ProviderTransform(GitHubProvider())
    source = Entity.create(EntityType.USERNAME, "alice")
    with pytest.raises(NotImplementedError):
        await t.run(source, TransformContext())
