from __future__ import annotations

from unforgotten.core.models import MatchStatus
from unforgotten.providers.catalog import (
    BlueskyProvider,
    CodewarsProvider,
    FreelancerProvider,
    GitHubProvider,
    OpenBuildServiceProvider,
    RedditProvider,
    RobloxProvider,
    StackOverflowProvider,
    SteamProvider,
    WikipediaProvider,
)


def test_github_found_on_200():
    provider = GitHubProvider()
    outcome = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="profile",
        url="https://github.com/alice",
    )
    assert outcome.status == MatchStatus.FOUND


def test_github_not_found_on_404():
    provider = GitHubProvider()
    outcome = provider.evaluate(
        username="alice",
        status_code=404,
        headers={},
        body="not found",
        url="https://github.com/alice",
    )
    assert outcome.status == MatchStatus.NOT_FOUND


def test_reddit_json_found():
    provider = RedditProvider()
    outcome = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"kind": "t2", "data": {"name": "t2_123"}},
        profile_url="https://www.reddit.com/user/alice/",
    )
    assert outcome.status == MatchStatus.FOUND


def test_wikipedia_ambiguous_when_no_markers():
    provider = WikipediaProvider()
    outcome = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="random page",
        url="https://en.wikipedia.org/wiki/User:alice",
    )
    assert outcome.status == MatchStatus.UNKNOWN


def test_steam_not_found_marker_on_200():
    provider = SteamProvider()
    outcome = provider.evaluate(
        username="nosuchuser",
        status_code=200,
        headers={},
        body="<html><title>Steam Community :: Error</title>The specified profile could not be found.</html>",
        url="https://steamcommunity.com/id/nosuchuser",
    )
    assert outcome.status == MatchStatus.NOT_FOUND


def test_codewars_json_found():
    provider = CodewarsProvider()
    outcome = provider.evaluate_json(
        username="g964",
        status_code=200,
        data={"id": "1", "username": "g964"},
        profile_url="https://www.codewars.com/users/g964",
    )
    assert outcome.status == MatchStatus.FOUND


def test_freelancer_json_not_found():
    provider = FreelancerProvider()
    outcome = provider.evaluate_json(
        username="nouser",
        status_code=200,
        data={"status": "success", "result": {"users": {}}},
        profile_url="https://www.freelancer.com/u/nouser",
    )
    assert outcome.status == MatchStatus.NOT_FOUND


def test_bluesky_handles_found_missing_and_bare_username():
    provider = BlueskyProvider()
    found = provider.evaluate(
        username="alice.bsky.social",
        status_code=200,
        headers={},
        body="",
        json_body={"did": "did:plc:abc", "handle": "alice.bsky.social"},
        url="https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile",
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://bsky.app/profile/alice.bsky.social"

    missing = provider.evaluate(
        username="alice.bsky.social",
        status_code=400,
        headers={},
        body="",
        json_body={"error": "InvalidRequest", "message": "Profile not found"},
        url="https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile",
    )
    assert missing.status == MatchStatus.NOT_FOUND

    bare = provider.evaluate(
        username="alice",
        status_code=400,
        headers={},
        body="",
        json_body={"error": "InvalidRequest", "message": 'Invalid AT identifier (got "alice")'},
        url="https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile",
    )
    assert bare.status == MatchStatus.UNKNOWN
    assert "full handle" in bare.reason.lower()
    assert "Invalid AT identifier" in bare.evidence


def test_bluesky_bare_username_resolves_default_handle_via_typeahead():
    provider = BlueskyProvider()
    request = provider.build_request("alice")
    assert "searchActorsTypeahead" in request.url
    assert "q=alice.bsky.social" in request.url
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        json_body={"actors": [{"handle": "other.bsky.social"}, {"handle": "alice.bsky.social"}]},
        url=request.url,
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://bsky.app/profile/alice.bsky.social"
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        json_body={"actors": [{"handle": "someone-else.bsky.social"}]},
        url=request.url,
    )
    assert missing.status == MatchStatus.NOT_FOUND
    full_handle = provider.build_request("alice.example")
    assert "getProfile" in full_handle.url
    assert "actor=alice.example" in full_handle.url


def test_roblox_uses_batch_usernames_endpoint():
    provider = RobloxProvider()
    request = provider.build_request("alice")
    assert request.method == "POST"
    assert request.url == "https://users.roblox.com/v1/usernames/users"
    assert request.json_body == {"usernames": ["alice"], "excludeBannedUsers": False}

    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        json_body={"data": [{"id": 123, "name": "Alice"}]},
        url=request.url,
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://www.roblox.com/users/123/profile"

    missing = provider.evaluate(
        username="nobody",
        status_code=200,
        headers={},
        body="",
        json_body={"data": []},
        url=request.url,
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_wikipedia_uses_api_and_descriptive_user_agent():
    provider = WikipediaProvider()
    request = provider.build_request("alice")
    assert "action=query" in request.url and "ususers=alice" in request.url
    assert "wikipedia-lookup" in request.headers["User-Agent"]

    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        json_body={"query": {"users": [{"name": "Alice", "userid": 7}]}},
        url=request.url,
    )
    assert found.status == MatchStatus.FOUND

    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        json_body={"query": {"users": [{"name": "Alice", "missing": True}]}},
        url=request.url,
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_stackexchange_error_message_is_surfaced():
    outcome = StackOverflowProvider().evaluate(
        username="alice",
        status_code=400,
        headers={},
        body="",
        json_body={
            "error_id": 502,
            "error_message": "Violation of backoff parameter",
            "error_name": "throttle_violation",
        },
        url="https://api.stackexchange.com/2.3/users?inname=alice&site=stackoverflow",
    )
    assert outcome.status == MatchStatus.UNKNOWN
    assert "Violation of backoff parameter" in outcome.reason


def test_obs_classifies_found_and_missing_profiles():
    provider = OpenBuildServiceProvider()
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body=(
            "<title>Welcome - \nopenSUSE Build Service</title>"
            "<div class='alert'>User not found alice</div>"
        ),
        url="https://build.opensuse.org/users/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND

    found = provider.evaluate(
        username="tom",
        status_code=200,
        headers={},
        body="<title>Profile of tom - openSUSE Build Service</title>",
        url="https://build.opensuse.org/users/tom",
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://build.opensuse.org/users/tom"
