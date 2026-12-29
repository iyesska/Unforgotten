from __future__ import annotations

from unforgotten.core.models import MatchStatus
from unforgotten.providers.extra import (
    TableProvider,
    _row_to_provider,
    build_extra_providers,
    extra_rows,
)
from unforgotten.providers.registry import ProviderRegistry, builtin_providers


def test_extra_rows_unique_and_merged_into_registry():
    rows = extra_rows()
    extra_ids = [row.split("|")[0] for row in rows]
    assert len(rows) == len(set(extra_ids))
    assert len(rows) >= 550

    providers = builtin_providers()
    ids = [provider.metadata.id for provider in providers]
    assert len(ids) == len(set(ids))
    assert len(providers) >= 700

    registry = ProviderRegistry(providers)
    categories = set(registry.categories())
    assert {
        "development",
        "social",
        "tech",
        "creative",
        "gaming",
        "video",
        "blogging",
        "security",
        "education",
        "knowledge",
        "finance",
        "news",
        "data",
    }.issubset(categories)
    for extra in build_extra_providers():
        assert registry.get(extra.metadata.id).metadata == extra.metadata


def test_table_provider_status_and_browser_ua():
    provider = TableProvider(
        provider_id="example",
        name="Example",
        category="tech",
        site_url="https://example.com",
        profile_url_template="https://example.com/u/{username}",
        browser_user_agent=True,
        not_found_markers=("page not found",),
    )
    request = provider.build_request("@alice")
    assert request.url == "https://example.com/u/alice"
    assert "Mozilla/5.0" in request.headers["User-Agent"]

    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html>alice profile</html>",
        url=request.url,
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://example.com/u/alice"

    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html>Page Not Found</html>",
        url=request.url,
    )
    assert missing.status == MatchStatus.NOT_FOUND

    absent = provider.evaluate(
        username="alice",
        status_code=404,
        headers={},
        body="",
        url=request.url,
    )
    assert absent.status == MatchStatus.NOT_FOUND


def test_row_parser_handles_flags_and_not_found_markers():
    plain = _row_to_provider("demo|Demo|social|https://demo.test|https://demo.test/{username}|")
    assert isinstance(plain, TableProvider)
    assert plain.metadata.id == "demo"
    assert plain.metadata.method.value == "status_code"
    assert plain.not_found_markers == ()
    assert "Unforgotten/" in plain.build_request("bob").headers["User-Agent"]

    flagged = _row_to_provider(
        "demo2|Demo 2|social|https://demo2.test|https://demo2.test/{username}|"
        "b!user does not exist;not found"
    )
    assert flagged.not_found_markers == ("user does not exist", "not found")
    assert "Mozilla/5.0" in flagged.build_request("bob").headers["User-Agent"]
