from __future__ import annotations

import pytest

from unforgotten.core.models import MatchStatus
from unforgotten.providers.catalog import (
    AskDifferentProvider,
    BlenderArtistsProvider,
    DgraphDiscussProvider,
    ElmDiscourseProvider,
    ExercismProvider,
    FlyCommunityProvider,
    FramagitProvider,
    GamingStackExchangeProvider,
    GodotForumProvider,
    GravatarProvider,
    HackerRankProvider,
    HomeAssistantCommunityProvider,
    IFTTTProvider,
    InventKdeGitLabProvider,
    JuliaLangDiscourseProvider,
    KiCadForumProvider,
    KickProvider,
    KritaArtistsProvider,
    LemmyCaProvider,
    LemmyDbzer0Provider,
    LinktreeProvider,
    LLVMDiscourseProvider,
    MathStackExchangeProvider,
    MixcloudProvider,
    NixOSDiscourseProvider,
    ObservableHQProvider,
    ObsidianForumProvider,
    PostmanCommunityProvider,
    RailsForumProvider,
    SalsaDebianGitLabProvider,
    SecurityStackExchangeProvider,
    ServerFaultProvider,
    ShItJustWorksProvider,
    TailscaleForumProvider,
    TwitchProvider,
    UnityDiscussionsProvider,
    WriteAsProvider,
)


@pytest.mark.parametrize("provider_cls", [WriteAsProvider, LinktreeProvider])
def test_new_status_providers(provider_cls):
    provider = provider_cls()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><title>alice</title></html>",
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
        status_code=403,
        headers={},
        body="denied",
        url="https://example.test/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_observable_provider_distinguishes_not_found_title():
    provider = ObservableHQProvider()
    request = provider.build_request("alice")
    assert request.url == "https://observablehq.com/@alice"
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><title>Observable’s notebooks | Observable</title></html>",
        url=str(request.url),
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><title>Page not found | Observable</title></html>",
        url=str(request.url),
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_twitch_provider_reads_channel_title():
    provider = TwitchProvider()
    assert provider.build_request("alice").url == "https://www.twitch.tv/alice"
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><head><title>Alice - Twitch</title></head></html>",
        url="https://www.twitch.tv/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><head><title>Twitch</title></head></html>",
        url="https://www.twitch.tv/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    deleted = provider.evaluate(
        username="alice",
        status_code=404,
        headers={},
        body="missing",
        url="https://www.twitch.tv/alice",
    )
    assert deleted.status == MatchStatus.NOT_FOUND
    not_found_title = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><head><title>Page not found - Twitch</title></head></html>",
        url="https://www.twitch.tv/alice",
    )
    assert not_found_title.status == MatchStatus.NOT_FOUND


def test_hackerrank_provider():
    provider = HackerRankProvider()
    request = provider.build_request("alice")
    assert request.url == ("https://www.hackerrank.com/rest/contests/master/hackers/alice/profile")
    assert request.headers["Accept"] == "application/json"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"model": {"username": "alice"}},
        profile_url="https://www.hackerrank.com/profile/alice",
    )
    assert found.status == MatchStatus.FOUND
    assert (
        provider.evaluate_json(
            username="alice", status_code=404, data=None, profile_url="https://x.test/a"
        ).status
        == MatchStatus.NOT_FOUND
    )
    different = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"model": {"username": "bob"}},
        profile_url="https://www.hackerrank.com/profile/alice",
    )
    assert different.status == MatchStatus.UNKNOWN
    empty = provider.evaluate_json(
        username="alice", status_code=200, data={}, profile_url="https://x.test/a"
    )
    assert empty.status == MatchStatus.UNKNOWN


def test_exercism_provider():
    provider = ExercismProvider()
    request = provider.build_request("alice")
    assert request.url == "https://exercism.org/api/v2/users/alice"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"handle": "alice"},
        profile_url="https://exercism.org/profiles/alice",
    )
    assert found.status == MatchStatus.FOUND
    assert (
        provider.evaluate_json(
            username="alice", status_code=404, data=None, profile_url="https://x.test/a"
        ).status
        == MatchStatus.NOT_FOUND
    )
    assert (
        provider.evaluate_json(
            username="alice",
            status_code=200,
            data={"handle": "bob"},
            profile_url="https://x.test/a",
        ).status
        == MatchStatus.UNKNOWN
    )


def test_kick_provider():
    provider = KickProvider()
    request = provider.build_request("alice")
    assert request.url == "https://kick.com/api/v2/channels/alice"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"slug": "alice", "user": {"username": "alice"}},
        profile_url="https://kick.com/alice",
    )
    assert found.status == MatchStatus.FOUND
    assert (
        provider.evaluate_json(
            username="alice", status_code=404, data=None, profile_url="https://x.test/a"
        ).status
        == MatchStatus.NOT_FOUND
    )
    assert (
        provider.evaluate_json(
            username="alice", status_code=200, data={"slug": "bob"}, profile_url="https://x.test/a"
        ).status
        == MatchStatus.UNKNOWN
    )


def test_mixcloud_provider():
    provider = MixcloudProvider()
    request = provider.build_request("alice")
    assert request.url == "https://api.mixcloud.com/alice/"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"username": "alice", "name": "Alice"},
        profile_url="https://www.mixcloud.com/alice/",
    )
    assert found.status == MatchStatus.FOUND
    assert (
        provider.evaluate_json(
            username="alice", status_code=404, data=None, profile_url="https://x.test/a"
        ).status
        == MatchStatus.NOT_FOUND
    )
    assert (
        provider.evaluate_json(
            username="alice", status_code=200, data={}, profile_url="https://x.test/a"
        ).status
        == MatchStatus.UNKNOWN
    )


def test_gravatar_provider():
    provider = GravatarProvider()
    request = provider.build_request("alice")
    assert request.url == "https://en.gravatar.com/alice.json"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"entry": [{"preferredUsername": "alice", "displayName": "Alice"}]},
        profile_url="https://gravatar.com/alice",
    )
    assert found.status == MatchStatus.FOUND
    assert (
        provider.evaluate_json(
            username="alice", status_code=404, data=None, profile_url="https://x.test/a"
        ).status
        == MatchStatus.NOT_FOUND
    )
    empty = provider.evaluate_json(
        username="alice", status_code=200, data={"entry": []}, profile_url="https://x.test/a"
    )
    assert empty.status == MatchStatus.NOT_FOUND
    assert (
        provider.evaluate_json(
            username="alice", status_code=200, data={}, profile_url="https://x.test/a"
        ).status
        == MatchStatus.UNKNOWN
    )


NEW_DISCOURSE = [
    (HomeAssistantCommunityProvider, "community.home-assistant.io"),
    (ObsidianForumProvider, "forum.obsidian.md"),
    (DgraphDiscussProvider, "discuss.dgraph.io"),
    (TailscaleForumProvider, "forum.tailscale.com"),
    (KiCadForumProvider, "forum.kicad.info"),
    (BlenderArtistsProvider, "blenderartists.org"),
    (GodotForumProvider, "forum.godotengine.org"),
    (UnityDiscussionsProvider, "discussions.unity.com"),
    (FlyCommunityProvider, "community.fly.io"),
    (NixOSDiscourseProvider, "discourse.nixos.org"),
    (LLVMDiscourseProvider, "discourse.llvm.org"),
    (JuliaLangDiscourseProvider, "discourse.julialang.org"),
    (RailsForumProvider, "discuss.rubyonrails.org"),
    (ElmDiscourseProvider, "discourse.elm-lang.org"),
    (PostmanCommunityProvider, "community.postman.com"),
    (KritaArtistsProvider, "krita-artists.org"),
]


@pytest.mark.parametrize("provider_cls,host", NEW_DISCOURSE)
def test_new_discourse_instances(provider_cls, host):
    provider = provider_cls()
    request = provider.build_request("alice")
    assert request.url == f"https://{host}/u/alice.json"
    assert request.headers["Accept"] == "application/json"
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


NEW_SE = [
    (SecurityStackExchangeProvider, "security", "security.stackexchange.com"),
    (ServerFaultProvider, "serverfault", "serverfault.com"),
    (AskDifferentProvider, "askdifferent", "apple.stackexchange.com"),
    (MathStackExchangeProvider, "math", "math.stackexchange.com"),
    (GamingStackExchangeProvider, "gaming", "gaming.stackexchange.com"),
]


@pytest.mark.parametrize("provider_cls,site,host", NEW_SE)
def test_new_stack_exchange_sites(provider_cls, site, host):
    provider = provider_cls()
    request = provider.build_request("alice")
    assert request.url == (
        f"https://api.stackexchange.com/2.3/users?inname=alice&site={site}&filter=default"
    )
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"items": [{"display_name": "Alice", "link": f"https://{host}/users/1"}]},
        profile_url=f"https://{host}/users/alice",
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == f"https://{host}/users/1"
    empty = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"items": []},
        profile_url=f"https://{host}/users/alice",
    )
    assert empty.status == MatchStatus.NOT_FOUND
    fuzzy = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"items": [{"display_name": "Alice Smith"}]},
        profile_url=f"https://{host}/users/alice",
    )
    assert fuzzy.status == MatchStatus.UNKNOWN
    error = provider.evaluate_json(
        username="alice",
        status_code=400,
        data={"error_name": "bad_parameter", "error_message": "site is required"},
        profile_url=f"https://{host}/users/alice",
    )
    assert error.status == MatchStatus.UNKNOWN
    assert "site is required" in error.reason


NEW_LEMMY = [
    (LemmyDbzer0Provider, "lemmy.dbzer0.com"),
    (ShItJustWorksProvider, "sh.itjust.works"),
    (LemmyCaProvider, "lemmy.ca"),
]


@pytest.mark.parametrize("provider_cls,host", NEW_LEMMY)
def test_new_lemmy_instances(provider_cls, host):
    provider = provider_cls()
    request = provider.build_request("alice")
    assert request.url == f"https://{host}/api/v3/user?username=alice"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"person_view": {"person": {"id": 1, "name": "alice"}}},
        profile_url=f"https://{host}/u/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data={"error": "couldnt_find_person"},
        profile_url=f"https://{host}/u/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    error = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"error": "couldnt_find_person"},
        profile_url=f"https://{host}/u/alice",
    )
    assert error.status == MatchStatus.NOT_FOUND


NEW_GITLAB = [
    (InventKdeGitLabProvider, "invent.kde.org"),
    (FramagitProvider, "framagit.org"),
    (SalsaDebianGitLabProvider, "salsa.debian.org"),
]


@pytest.mark.parametrize("provider_cls,host", NEW_GITLAB)
def test_new_gitlab_instances(provider_cls, host):
    provider = provider_cls()
    request = provider.build_request("alice")
    assert request.url == f"https://{host}/api/v4/users?username=alice"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data=[{"username": "alice", "web_url": f"https://{host}/alice"}],
        profile_url=f"https://{host}/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=200,
        data=[],
        profile_url=f"https://{host}/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"message": "unexpected"},
        profile_url=f"https://{host}/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_ifttt_profile_with_embedded_404_json_is_found():
    provider = IFTTTProvider()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><title>alice's Applets - IFTTT</title><script>{'status':404}</script></html>",
        url="https://ifttt.com/p/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><title>Page Not Found - IFTTT</title></html>",
        url="https://ifttt.com/p/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_new_provider_categories():
    assert HackerRankProvider().metadata.category == "development"
    assert KickProvider().metadata.category == "video"
    assert MixcloudProvider().metadata.category == "creative"
    assert GravatarProvider().metadata.category == "social"
    assert WriteAsProvider().metadata.category == "blogging"
    assert TwitchProvider().metadata.category == "video"
    assert ObservableHQProvider().metadata.category == "data"
    assert SecurityStackExchangeProvider().metadata.category == "security"
    assert MathStackExchangeProvider().metadata.category == "education"
    assert GamingStackExchangeProvider().metadata.category == "gaming"
    assert BlenderArtistsProvider().metadata.category == "creative"
    assert KritaArtistsProvider().metadata.category == "creative"
