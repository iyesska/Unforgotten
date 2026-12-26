from __future__ import annotations

import pytest

from unforgotten.core.models import MatchStatus
from unforgotten.providers.catalog import (
    AboutMeProvider,
    AniListProvider,
    AtCoderProvider,
    CodecademyProvider,
    CodeChefProvider,
    CodeforcesProvider,
    DiscourseMetaProvider,
    DribbbleProvider,
    GiphyProvider,
    GiteeProvider,
    HackerEarthProvider,
    HashnodeProvider,
    KitsuProvider,
    LeetCodeProvider,
    MinecraftProvider,
    MyAnimeListProvider,
    OpenAIDevCommunityProvider,
    PatreonProvider,
    PythonDiscourseProvider,
    RustUsersForumProvider,
    StackOverflowProvider,
    TryHackMeProvider,
    VimeoProvider,
    YouTubeProvider,
)
from unforgotten.providers.registry import ProviderRegistry, builtin_providers


@pytest.mark.parametrize(
    "provider_cls",
    [
        AboutMeProvider,
        AtCoderProvider,
        DribbbleProvider,
        GiteeProvider,
        HackerEarthProvider,
        MyAnimeListProvider,
        PatreonProvider,
        VimeoProvider,
        YouTubeProvider,
    ],
)
def test_status_provider_found_missing_and_ambiguous(provider_cls):
    provider = provider_cls()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="profile page",
        url="https://example.test/alice",
    )
    assert found.status == MatchStatus.FOUND

    missing = provider.evaluate(
        username="alice",
        status_code=404,
        headers={},
        body="missing",
        url="https://example.test/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND

    ambiguous = provider.evaluate(
        username="alice",
        status_code=429,
        headers={},
        body="slow down",
        url="https://example.test/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_vimeo_treats_410_as_not_found():
    outcome = VimeoProvider().evaluate(
        username="alice",
        status_code=410,
        headers={},
        body="gone",
        url="https://vimeo.com/alice",
    )
    assert outcome.status == MatchStatus.NOT_FOUND


def test_youtube_consent_page_is_unknown_not_found():
    outcome = YouTubeProvider().evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html>Before you continue to YouTube</html>",
        url="https://www.youtube.com/@alice",
    )
    assert outcome.status == MatchStatus.UNKNOWN


def test_codecademy_missing_marker():
    provider = CodecademyProvider()
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>Profile Not Found | Codecademy</title>",
        url="https://www.codecademy.com/profiles/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>alice's profile | Codecademy</title>",
        url="https://www.codecademy.com/profiles/alice",
    )
    assert found.status == MatchStatus.FOUND


def test_giphy_profile_and_explore_redirect():
    provider = GiphyProvider()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>Alice GIFs on GIPHY - Be Animated</title>",
        url="https://giphy.com/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>Alice GIFs - Find &amp; Share on GIPHY</title>",
        url="https://giphy.com/explore/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_tryhackme_title_markers():
    provider = TryHackMeProvider()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><head><title>TryHackMe | alice</title></head></html>",
        url="https://tryhackme.com/p/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><head><title>TryHackMe | Cyber Security Training</title></head></html>",
        url="https://tryhackme.com/p/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate(
        username="alice",
        status_code=403,
        headers={},
        body="denied",
        url="https://tryhackme.com/p/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_codechef_profile_and_homepage_redirect():
    provider = CodeChefProvider()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>alice | CodeChef User Profile for Alice | CodeChef</title>",
        url="https://www.codechef.com/users/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>CodeChef - Learn and Practice Coding with Problems</title>",
        url="https://www.codechef.com/",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_hashnode_ignores_generic_404_text_in_bundles():
    provider = HashnodeProvider()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<script>const code = 404; // page not found strings in bundle</script>"
        "<title>Alice (@alice) | Hashnode</title>",
        url="https://hashnode.com/@alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>User not found | Hashnode</title>",
        url="https://hashnode.com/@alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_codeforces_ok_mismatch_and_missing():
    provider = CodeforcesProvider()
    found = provider.evaluate_json(
        username="tourist",
        status_code=200,
        data={"status": "OK", "result": [{"handle": "tourist"}]},
        profile_url="https://codeforces.com/profile/tourist",
    )
    assert found.status == MatchStatus.FOUND
    mismatch = provider.evaluate_json(
        username="google",
        status_code=200,
        data={"status": "OK", "result": [{"handle": "sebinechita"}]},
        profile_url="https://codeforces.com/profile/google",
    )
    assert mismatch.status == MatchStatus.UNKNOWN
    missing = provider.evaluate_json(
        username="nouser",
        status_code=400,
        data={"status": "FAILED", "comment": "handles: User with handle nouser not found"},
        profile_url="https://codeforces.com/profile/nouser",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_leetcode_graphql_post_request_and_outcomes():
    provider = LeetCodeProvider()
    request = provider.build_request("alice")
    assert request.method == "POST"
    assert request.url == "https://leetcode.com/graphql"
    assert request.json_body["variables"] == {"username": "alice"}

    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"matchedUser": {"username": "Alice"}}},
        profile_url="https://leetcode.com/alice/",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={
            "errors": [{"message": "That user does not exist."}],
            "data": {"matchedUser": None},
        },
        profile_url="https://leetcode.com/alice/",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"matchedUser": None}},
        profile_url="https://leetcode.com/alice/",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_stackoverflow_requires_exact_display_name():
    provider = StackOverflowProvider()
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={
            "items": [
                {
                    "display_name": "Alice Smith",
                    "link": "https://stackoverflow.com/users/2/alice-smith",
                },
                {"display_name": "Alice", "link": "https://stackoverflow.com/users/1/alice"},
            ]
        },
        profile_url="https://stackoverflow.com/users/alice",
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://stackoverflow.com/users/1/alice"
    missing = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"items": []},
        profile_url="https://stackoverflow.com/users/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"items": [{"display_name": "Alice Smith"}]},
        profile_url="https://stackoverflow.com/users/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_minecraft_mojang_outcomes():
    provider = MinecraftProvider()
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"id": "abc123", "name": "Alice"},
        profile_url="https://namemc.com/profile/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data={"errorMessage": "Couldn't find any profile with that name"},
        profile_url="https://namemc.com/profile/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_kitsu_exact_name_match():
    provider = KitsuProvider()
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": [{"attributes": {"name": "Alice"}}]},
        profile_url="https://kitsu.app/users/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": []},
        profile_url="https://kitsu.app/users/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    fuzzy = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": [{"attributes": {"name": "Alice Smith"}}]},
        profile_url="https://kitsu.app/users/alice",
    )
    assert fuzzy.status == MatchStatus.NOT_FOUND


def test_anilist_graphql_outcomes():
    provider = AniListProvider()
    request = provider.build_request("alice")
    assert request.method == "POST"
    assert request.url == "https://graphql.anilist.co"
    assert request.json_body["variables"] == {"name": "alice"}
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"User": {"id": 1, "name": "Alice"}}},
        profile_url="https://anilist.co/user/alice/",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data={"errors": [{"message": "Not Found."}], "data": {"User": None}},
        profile_url="https://anilist.co/user/alice/",
    )
    assert missing.status == MatchStatus.NOT_FOUND


@pytest.mark.parametrize(
    "provider_cls,host",
    [
        (RustUsersForumProvider, "users.rust-lang.org"),
        (OpenAIDevCommunityProvider, "community.openai.com"),
        (DiscourseMetaProvider, "meta.discourse.org"),
        (PythonDiscourseProvider, "discuss.python.org"),
    ],
)
def test_discourse_forum_providers(provider_cls, host):
    provider = provider_cls()
    assert host in provider.metadata.profile_url_template
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"user": {"username": "alice"}},
        profile_url=f"https://{host}/u/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data=None,
        profile_url=f"https://{host}/u/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={},
        profile_url=f"https://{host}/u/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_builtin_catalog_includes_new_platforms_unique():
    providers = builtin_providers()
    ids = [p.metadata.id for p in providers]
    assert len(providers) == len(set(ids))
    assert len(providers) == 133
    expected = {
        "aboutme",
        "anilist",
        "atcoder",
        "codechef",
        "codecademy",
        "codeforces",
        "discourse-meta",
        "dribbble",
        "giphy",
        "gitee",
        "hackerearth",
        "kitsu",
        "leetcode",
        "minecraft",
        "myanimelist",
        "openai-community",
        "patreon",
        "python-discourse",
        "rust-forum",
        "stackoverflow",
        "tryhackme",
        "vimeo",
        "youtube",
    }
    assert expected <= set(ids)


def test_registry_search_matches_id_name_category_and_notes():
    registry = ProviderRegistry()
    discourse_ids = {p.metadata.id for p in registry.list(search="discourse")}
    assert {"discourse-meta", "python-discourse", "rust-forum", "openai-community"} <= discourse_ids
    graphql_ids = {p.metadata.id for p in registry.list(search="graphql")}
    assert {"leetcode", "anilist"} <= graphql_ids
    category_search = registry.list(category="video", search="youtube")
    assert [p.metadata.id for p in category_search] == ["youtube"]
