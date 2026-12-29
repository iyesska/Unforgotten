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
    assert len(rows) >= 747

    providers = builtin_providers()
    ids = [provider.metadata.id for provider in providers]
    assert len(ids) == len(set(ids))
    assert len(providers) >= 1319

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


def test_expansion_catalog_covers_major_platforms_and_communities():
    registry = ProviderRegistry(builtin_providers())
    expected = {
        "facebook",
        "linkedin",
        "snapchat",
        "quora",
        "etsy",
        "ebay",
        "fiverr",
        "untappd",
        "pixabay",
        "shadertoy",
        "nuget",
        "hackadayio",
        "habr",
        "zhihu",
        "douban",
        "v2ex",
        "velog",
        "envato",
        "shutterstock",
        "anime-planet",
        "inaturalist",
        "postcrossing",
        "hugo-discuss",
        "babylonjs-forum",
        "level1techs",
        "truenas-forum",
        "ansible-forum",
        "nextcloud-forum",
        "mewe",
        "weibo",
        "subscribestar",
        "rosalind",
        "ctflearn",
        "pathofexile",
        "privacyguides-forum",
        "docker-forum",
        "suricata-forum",
        "mastodon-fr",
        "beehaw",
        "peer-tube",
        "pixelfed-de",
        "shopify-community",
        "gitlab-forum",
        "ravelry",
        "kolektiva-social",
        "hachyderm",
        "mastodon-sdf",
        "signal-community",
        "grapheneos-discuss",
        "obsidian-forum",
        "letsencrypt-community",
        "krita-artists",
        "unity-discussions",
        "tailscale-forum",
        "wappler-community",
        "discourse-meta",
        "monday-community",
        "brave-community",
        "prusa-forum",
        "makertube",
        "spectra-video",
        "pixelfed-it",
        "pagure",
        "gitlab-pleroma",
    }
    for provider_id in expected:
        provider = registry.get(provider_id)
        assert provider.metadata.profile_url_template.startswith("https://")
        assert "{username}" in provider.metadata.profile_url_template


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

    empty = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        url=request.url,
    )
    assert empty.status == MatchStatus.UNKNOWN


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

    probed = _row_to_provider(
        "demo3|Demo 3|tech|https://demo3.test|https://demo3.test/u/{username}|b|"
        "https://demo3.test/u/{username}.json"
    )
    assert probed.profile_url("bob") == "https://demo3.test/u/bob"
    assert probed.build_request("bob").url == "https://demo3.test/u/bob.json"
