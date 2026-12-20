from __future__ import annotations

from unforgotten.core.models import MatchStatus
from unforgotten.providers.catalog import GitHubProvider, RedditProvider, WikipediaProvider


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
