from __future__ import annotations

from unforgotten.core.models import MatchStatus
from unforgotten.providers.catalog import (
    CodewarsProvider,
    FreelancerProvider,
    GitHubProvider,
    RedditProvider,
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
