from __future__ import annotations

from unforgotten.core.models import MatchStatus
from unforgotten.providers.catalog import (
    GitHubProvider,
    HackerNewsProvider,
    PyPIProvider,
    RedditProvider,
)


def test_status_provider_detects_antibot_challenge_as_unknown():
    provider = PyPIProvider()
    outcome = provider.evaluate(
        username="someone",
        status_code=200,
        headers={},
        body="<html><title>Client Challenge</title><script>window._sec</script></html>",
        url="https://pypi.org/user/someone/",
    )
    assert outcome.status == MatchStatus.UNKNOWN
    assert "challenge" in outcome.reason.lower()


def test_status_provider_still_detects_real_200_as_found():
    provider = GitHubProvider()
    outcome = provider.evaluate(
        username="octocat",
        status_code=200,
        headers={},
        body="<html><title>octocat</title></html>",
        url="https://github.com/octocat",
    )
    assert outcome.status == MatchStatus.FOUND


def test_status_provider_allows_access_denied_text_on_normal_page():
    provider = GitHubProvider()
    outcome = provider.evaluate(
        username="octocat",
        status_code=200,
        headers={},
        body="<html><title>octocat</title><p>This repo is private: access denied</p></html>",
        url="https://github.com/octocat",
    )
    assert outcome.status == MatchStatus.FOUND
    blocked = provider.evaluate(
        username="octocat",
        status_code=403,
        headers={},
        body="<html><title>Access denied</title></html>",
        url="https://github.com/octocat",
    )
    assert blocked.status == MatchStatus.UNKNOWN
    assert blocked.evidence == "access denied"


def test_json_provider_treats_valid_null_as_not_found():
    outcome = HackerNewsProvider().evaluate(
        username="nobody",
        status_code=200,
        headers={},
        body="null",
        url="https://hacker-news.firebaseio.com/v0/user/nobody.json",
    )
    assert outcome.status == MatchStatus.NOT_FOUND


def test_json_provider_keeps_invalid_json_unknown():
    outcome = HackerNewsProvider().evaluate(
        username="nobody",
        status_code=200,
        headers={},
        body="not json",
        url="https://hacker-news.firebaseio.com/v0/user/nobody.json",
    )
    assert outcome.status == MatchStatus.UNKNOWN
    assert "not valid json" in outcome.reason.lower()


def test_json_provider_treats_redirect_as_unknown():
    outcome = RedditProvider().evaluate(
        username="alice",
        status_code=302,
        headers={"location": "https://www.reddit.com/login/"},
        body="",
        url="https://www.reddit.com/user/alice/about.json",
    )
    assert outcome.status == MatchStatus.UNKNOWN
    assert "redirect" in outcome.reason.lower()
