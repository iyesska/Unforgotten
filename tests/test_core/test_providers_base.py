from __future__ import annotations

from unforgotten.core.models import MatchStatus
from unforgotten.providers.catalog import GitHubProvider, PyPIProvider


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
