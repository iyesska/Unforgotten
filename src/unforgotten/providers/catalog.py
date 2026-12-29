from __future__ import annotations

import os
import re
from urllib.parse import quote

from unforgotten.core.challenge import find_body_challenge_marker
from unforgotten.core.models import Confidence, ProbeRequest, ProviderMetadata, QueryMethod
from unforgotten.providers.base import JsonProvider, StatusCodeProvider
from unforgotten.version import __version__

# Some platforms reject non-browser User-Agents at the edge (403/429). Providers
# that need it opt into a current browser UA (kept in sync with the Chrome
# profile in engine/stealth.py); an explicit --user-agent still overrides.
_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)
# Wikimedia rejects generic browser UAs from datacenter IPs with a robot-policy
# 403; its API accepts a descriptive client UA with contact info.
_WIKIPEDIA_USER_AGENT = (
    f"Unforgotten/{__version__} (+https://github.com/iyesska/Unforgotten; wikipedia-lookup)"
)


class GitHubProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="github",
            name="GitHub",
            category="development",
            site_url="https://github.com",
            profile_url_template="https://github.com/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public GitHub users API; falls back to HTML status checks when needed.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
        token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
        if token:
            # Authenticated requests raise the public limit from 60 to 5000/hour.
            headers["Authorization"] = f"Bearer {token}"
        return req.__class__(
            url=f"https://api.github.com/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def build_fallback_requests(self, username: str) -> list[ProbeRequest]:
        """HTML profile page used when the unauthenticated API is rate-limited."""
        safe = quote(self.normalize_username(username), safe="._-")
        return [
            ProbeRequest(
                url=f"https://github.com/{safe}",
                method="GET",
                headers={
                    "User-Agent": _BROWSER_USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
                allow_redirects=True,
            )
        ]

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        data = json_body if json_body is not None else self.parse_json(body)
        profile_url = self.profile_url(username)
        challenge = find_body_challenge_marker(body, status_code=status_code)
        if challenge and not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url,
                reason="Blocked by anti-bot challenge page.",
                evidence=challenge,
            )
        if isinstance(data, dict) and ("login" in data or "message" in data):
            return self.evaluate_json(
                username=username, status_code=status_code, data=data, profile_url=profile_url
            )
        # Fallback for non-API/HTML responses.
        if status_code == 404:
            return self.not_found(reason=f"HTTP {status_code} response.")
        if status_code in (401, 403, 429, 500, 502, 503):
            return self.unknown(
                profile_url=profile_url, reason=f"Ambiguous HTTP {status_code} response."
            )
        if status_code == 200:
            return self.found(profile_url=profile_url, reason=f"HTTP {status_code} response.")
        return self.unknown(
            profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="GitHub API returned 404.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if isinstance(data, dict) and data.get("login"):
            return self.found(
                profile_url=str(data.get("html_url") or profile_url),
                reason="GitHub API returned a user profile.",
                evidence=f"login={data.get('login')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify GitHub response."
        )


class _GitLabInstanceProvider(JsonProvider):
    """GitLab instance lookup via the public `/api/v4/users?username=` API."""

    instance_id: str
    instance_name: str
    instance_host: str
    instance_category: str = "development"

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self.instance_id,
            name=self.instance_name,
            category=self.instance_category,
            site_url=f"https://{self.instance_host}",
            profile_url_template=f"https://{self.instance_host}/{{username}}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the instance's public GitLab users API (exact username match).",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://{self.instance_host}/api/v4/users?username={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="GitLab API returned 404.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if not isinstance(data, list):
            return self.unknown(
                profile_url=profile_url, reason="Unexpected GitLab API response format."
            )
        normalized = self.normalize_username(username).lower()
        for item in data:
            if not isinstance(item, dict):
                continue
            if str(item.get("username", "")).lower() == normalized:
                return self.found(
                    profile_url=str(item.get("web_url") or profile_url),
                    reason="GitLab API returned a matching user.",
                    evidence=f"username={item.get('username')}",
                )
        return self.not_found(reason="GitLab API returned no matching user.")


class PubDevProvider(JsonProvider):
    """Pub.dev publisher lookup via the public publisher API."""

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="pubdev",
            name="Pub.dev",
            category="development",
            site_url="https://pub.dev",
            profile_url_template="https://pub.dev/publishers/{username}/packages",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public publisher API; publisher ids must be domain names.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://pub.dev/api/publishers/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 400:
            return self.not_found(reason="Publisher id is not a valid domain name.")
        if status_code == 404:
            return self.not_found(reason="Pub.dev API returned 404.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if not isinstance(data, dict) or not data:
            return self.unknown(
                profile_url=profile_url, reason="Unexpected Pub.dev API response format."
            )
        return self.found(
            profile_url=profile_url,
            reason="Pub.dev API returned publisher metadata.",
            evidence=f"publisher={self.normalize_username(username)}",
        )


class OneTwoThreeRFProvider(StatusCodeProvider):
    """123RF contributor profiles; missing contributors bounce to the homepage."""

    not_found_statuses = (302, 404)

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="123rf",
            name="123RF",
            category="creative",
            site_url="https://www.123rf.com",
            profile_url_template="https://www.123rf.com/profile_{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Missing contributor profiles redirect to the homepage.",
        )

    def build_request(self, username: str):
        request = super().build_request(username)
        headers = dict(request.headers)
        headers["User-Agent"] = _BROWSER_USER_AGENT
        return request.__class__(
            url=request.url,
            method="GET",
            headers=headers,
            allow_redirects=False,
        )


class GitLabProvider(_GitLabInstanceProvider):
    instance_id = "gitlab"
    instance_name = "GitLab"
    instance_host = "gitlab.com"


class BitbucketProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="bitbucket",
            name="Bitbucket",
            category="development",
            site_url="https://bitbucket.org",
            profile_url_template="https://bitbucket.org/{username}/",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://api.bitbucket.org/2.0/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Bitbucket API returned 404.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if isinstance(data, dict) and (
            data.get("username") or data.get("display_name") or data.get("nickname")
        ):
            uname = data.get("username") or data.get("nickname") or data.get("display_name")
            return self.found(
                profile_url=profile_url,
                reason="Bitbucket API returned a user/workspace.",
                evidence=f"username={uname}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Bitbucket response."
        )


class CodebergProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="codeberg",
            name="Codeberg",
            category="development",
            site_url="https://codeberg.org",
            profile_url_template="https://codeberg.org/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses Gitea-compatible API; may be rate-limited by source IP.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://codeberg.org/api/v1/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Codeberg API returned 404.")
        if status_code in (403, 429):
            return self.unknown(
                profile_url=profile_url,
                reason=f"Codeberg returned HTTP {status_code} (blocked/rate-limited).",
            )
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if isinstance(data, dict) and data.get("login"):
            return self.found(
                profile_url=str(data.get("html_url") or profile_url),
                reason="Codeberg API returned a user profile.",
                evidence=f"login={data.get('login')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Codeberg response."
        )


class DevToProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="devto",
            name="DEV Community",
            category="development",
            site_url="https://dev.to",
            profile_url_template="https://dev.to/{username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://dev.to/api/users/by_username?url={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="DEV API returned 404.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if isinstance(data, dict) and data.get("username"):
            return self.found(
                profile_url=profile_url,
                reason="DEV API returned a user profile.",
                evidence=f"username={data.get('username')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify DEV response."
        )


class PyPIProvider(StatusCodeProvider):
    challenge_markers = (
        "client challenge",
        "enable javascript and cookies",
        "/_sec/verify",
    )

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="pypi",
            name="PyPI",
            category="development",
            site_url="https://pypi.org",
            profile_url_template="https://pypi.org/user/{username}/",
            method=QueryMethod.STATUS_CODE,
            notes="May return anti-bot challenges from some networks; marked unknown in that case.",
        )


class NpmProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="npm",
            name="npm",
            category="development",
            site_url="https://www.npmjs.com",
            profile_url_template="https://www.npmjs.com/~{username}",
            method=QueryMethod.STATUS_CODE,
            notes="May be blocked by anti-bot challenges from some networks.",
        )

    def profile_url(self, username: str) -> str:
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        return self.metadata.profile_url_template.format(username=safe)


class DockerHubProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="dockerhub",
            name="Docker Hub",
            category="development",
            site_url="https://hub.docker.com",
            profile_url_template="https://hub.docker.com/u/{username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://hub.docker.com/v2/users/{safe}/",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Docker Hub API returned 404.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if isinstance(data, dict) and (data.get("username") or data.get("id")):
            return self.found(
                profile_url=profile_url,
                reason="Docker Hub API returned a user profile.",
                evidence=f"username={data.get('username') or data.get('id')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Docker Hub response."
        )


class LaunchpadProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="launchpad",
            name="Launchpad",
            category="development",
            site_url="https://launchpad.net",
            profile_url_template="https://launchpad.net/~{username}",
            method=QueryMethod.STATUS_CODE,
        )


class SourceForgeProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="sourceforge",
            name="SourceForge",
            category="development",
            site_url="https://sourceforge.net",
            profile_url_template="https://sourceforge.net/u/{username}/profile/",
            method=QueryMethod.STATUS_CODE,
            notes="May be blocked by anti-bot challenges from some networks.",
        )


class HackerNewsProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="hackernews",
            name="Hacker News",
            category="news",
            site_url="https://news.ycombinator.com",
            profile_url_template="https://news.ycombinator.com/user?id={username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        return req.__class__(
            url=f"https://hacker-news.firebaseio.com/v0/user/{safe}.json",
            method="GET",
            headers=dict(req.headers),
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if data is None:
            return self.not_found(reason="User record is null.")
        if isinstance(data, dict) and data.get("id"):
            return self.found(
                profile_url=profile_url,
                reason="User record returned by API.",
                evidence=f"id={data.get('id')}",
            )
        return self.not_found(reason="No user record returned.")


class RedditProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="reddit",
            name="Reddit",
            category="social",
            site_url="https://www.reddit.com",
            profile_url_template="https://www.reddit.com/user/{username}/",
            method=QueryMethod.JSON_MARKERS,
            notes="May be blocked by anti-bot controls from some networks.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://www.reddit.com/user/{safe}/about.json",
            method="GET",
            headers=headers,
            allow_redirects=False,
        )

    def build_fallback_requests(self, username: str) -> list[ProbeRequest]:
        """Public JSON mirrors tried when Reddit edge blocks the about.json probe."""
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        browser_headers = {
            "User-Agent": _BROWSER_USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
        }
        return [
            ProbeRequest(
                url=f"https://old.reddit.com/user/{safe}/about.json",
                method="GET",
                headers=browser_headers,
                allow_redirects=False,
            ),
            ProbeRequest(
                url=f"https://www.reddit.com/user/{safe}/.json?limit=1&raw_json=1",
                method="GET",
                headers=browser_headers,
                allow_redirects=False,
            ),
        ]

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="HTTP 404 response.")
        if status_code in (403, 429):
            return self.unknown(
                profile_url=profile_url,
                reason=f"Ambiguous HTTP {status_code} response (possible anti-bot block).",
            )
        if isinstance(data, dict):
            if data.get("error") == 404:
                return self.not_found(reason="API returned error 404.")
            kind = data.get("kind")
            payload = data.get("data")
            payload_dict = payload if isinstance(payload, dict) else {}
            name = payload_dict.get("name")
            is_user = (
                payload_dict.get("is_suspended") is not None
                or payload_dict.get("is_employee") is not None
            )
            if kind == "t2" or name or is_user:
                return self.found(
                    profile_url=profile_url,
                    reason="Reddit profile API returned account data.",
                    evidence=str(name or "t2"),
                )
            # Public listing fallback (/.json) returns kind Listing with posts.
            children = payload_dict.get("children")
            if kind == "Listing" and isinstance(children, list) and children:
                return self.found(
                    profile_url=profile_url,
                    reason="Reddit listing endpoint returned public profile content.",
                    evidence="listing",
                    confidence=Confidence.MEDIUM,
                )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Reddit response."
        )


class KeybaseProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="keybase",
            name="Keybase",
            category="social",
            site_url="https://keybase.io",
            profile_url_template="https://keybase.io/{username}",
            method=QueryMethod.STATUS_CODE,
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        marker = self.body_contains_any(body, ("no such user", "not found"))
        if status_code == 200 and marker:
            return self.not_found(
                reason="Response body indicates missing profile.", evidence=marker
            )
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class WikipediaProvider(StatusCodeProvider):
    not_found_markers = (
        "is not registered",
        "user account does not exist",
        "there is no user page",
    )
    default_headers = {
        **StatusCodeProvider.default_headers,
        "User-Agent": _WIKIPEDIA_USER_AGENT,
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="wikipedia",
            name="Wikipedia",
            category="knowledge",
            site_url="https://en.wikipedia.org",
            profile_url_template="https://en.wikipedia.org/wiki/User:{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Uses the MediaWiki users API with a descriptive User-Agent.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        headers = dict(self.default_headers)
        headers["Accept"] = "application/json"
        return ProbeRequest(
            url=(
                "https://en.wikipedia.org/w/api.php?action=query&list=users"
                f"&ususers={safe}&format=json&formatversion=2"
            ),
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        from unforgotten.core.models import Confidence

        profile_url = self.profile_url(username)
        if isinstance(json_body, dict) and isinstance(json_body.get("query"), dict):
            users = json_body["query"].get("users")
            if isinstance(users, list):
                for user in users:
                    if not isinstance(user, dict):
                        continue
                    if user.get("missing") is not None or user.get("invalid") is not None:
                        return self.not_found(
                            reason="Wikipedia API reports no such user.",
                            evidence=f"name={user.get('name', self.normalize_username(username))}",
                        )
                    if user.get("name") or user.get("userid"):
                        return self.found(
                            profile_url=profile_url,
                            reason="Wikipedia API returned the user.",
                            evidence=f"name={user.get('name')}",
                        )
                return self.unknown(
                    profile_url=profile_url,
                    reason="Wikipedia API returned no user records.",
                )
        missing = self.body_contains_any(body, self.not_found_markers)
        if status_code == 200 and missing:
            return self.not_found(reason="Wikipedia indicates no such user.", evidence=missing)
        if status_code == 200:
            found_marker = self.body_contains_any(
                body, ("user contributions", "user page", "registered user")
            )
            if found_marker:
                return self.found(
                    profile_url=profile_url,
                    reason="Wikipedia user page markers found.",
                    evidence=found_marker,
                    confidence=Confidence.MEDIUM,
                )
            return self.unknown(
                profile_url=profile_url,
                reason="Wikipedia page exists but user existence is ambiguous.",
            )
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class KaggleProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="kaggle",
            name="Kaggle",
            category="data",
            site_url="https://www.kaggle.com",
            profile_url_template="https://www.kaggle.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class HackerOneProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="hackerone",
            name="HackerOne",
            category="security",
            site_url="https://hackerone.com",
            profile_url_template="https://hackerone.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class MediumProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="medium",
            name="Medium",
            category="blogging",
            site_url="https://medium.com",
            profile_url_template="https://medium.com/@{username}",
            method=QueryMethod.STATUS_CODE,
        )


class ProductHuntProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="producthunt",
            name="Product Hunt",
            category="tech",
            site_url="https://www.producthunt.com",
            profile_url_template="https://www.producthunt.com/@{username}",
            method=QueryMethod.STATUS_CODE,
        )


class ScratchProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="scratch",
            name="Scratch",
            category="education",
            site_url="https://scratch.mit.edu",
            profile_url_template="https://scratch.mit.edu/users/{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class RubyGemsProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="rubygems",
            name="RubyGems",
            category="development",
            site_url="https://rubygems.org",
            profile_url_template="https://rubygems.org/profiles/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class CratesProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="crates",
            name="crates.io",
            category="development",
            site_url="https://crates.io",
            profile_url_template="https://crates.io/users/{username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://crates.io/api/v1/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="crates.io API returned 404.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if (
            isinstance(data, dict)
            and isinstance(data.get("user"), dict)
            and data["user"].get("login")
        ):
            return self.found(
                profile_url=profile_url,
                reason="crates.io API returned a user record.",
                evidence=f"login={data['user'].get('login')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify crates.io response."
        )


class PackagistProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="packagist",
            name="Packagist",
            category="development",
            site_url="https://packagist.org",
            profile_url_template="https://packagist.org/users/{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class HashnodeProvider(StatusCodeProvider):
    # Hashnode pages embed generic 404 text in client bundles; "user not found"
    # is the only marker that reliably distinguishes a missing profile.
    not_found_markers = ("user not found",)

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="hashnode",
            name="Hashnode",
            category="blogging",
            site_url="https://hashnode.com",
            profile_url_template="https://hashnode.com/@{username}",
            method=QueryMethod.STATUS_CODE,
        )


class SubstackProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="substack",
            name="Substack",
            category="blogging",
            site_url="https://substack.com",
            profile_url_template="https://{username}.substack.com/",
            method=QueryMethod.STATUS_CODE,
        )

    def profile_url(self, username: str) -> str:
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        return f"https://{safe}.substack.com/"


class ChessComProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="chesscom",
            name="Chess.com",
            category="gaming",
            site_url="https://www.chess.com",
            profile_url_template="https://www.chess.com/member/{username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://api.chess.com/pub/player/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="HTTP 404 response.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if isinstance(data, dict) and data.get("username"):
            return self.found(
                profile_url=profile_url,
                reason="Chess.com API returned player data.",
                evidence=f"username={data.get('username')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify response."
        )


class LichessProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="lichess",
            name="Lichess",
            category="gaming",
            site_url="https://lichess.org",
            profile_url_template="https://lichess.org/@/{username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://lichess.org/api/user/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="HTTP 404 response.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if isinstance(data, dict) and data.get("id"):
            return self.found(
                profile_url=profile_url,
                reason="Lichess API returned user data.",
                evidence=f"id={data.get('id')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify response."
        )


class ReplitProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="replit",
            name="Replit",
            category="development",
            site_url="https://replit.com",
            profile_url_template="https://replit.com/@{username}",
            method=QueryMethod.STATUS_CODE,
        )


class RobloxProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="roblox",
            name="Roblox",
            category="gaming",
            site_url="https://www.roblox.com",
            profile_url_template="https://www.roblox.com/users/profile?username={username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url="https://users.roblox.com/v1/usernames/users",
            method="POST",
            headers=headers,
            json_body={
                "usernames": [self.normalize_username(username)],
                "excludeBannedUsers": False,
            },
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        entries = data.get("data")
        if isinstance(entries, list):
            normalized = self.normalize_username(username).lower()
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("name") or entry.get("requestedUsername") or "")
                if name.lower() != normalized:
                    continue
                user_id = entry.get("id") or entry.get("Id")
                if user_id:
                    return self.found(
                        profile_url=f"https://www.roblox.com/users/{user_id}/profile",
                        reason="Roblox API returned user data.",
                        evidence=f"id={user_id}",
                    )
            return self.not_found(reason="Roblox API reported no matching user.")
        if data.get("success") is False or data.get("errorMessage"):
            return self.not_found(reason="Roblox API reported no matching user.")
        if data.get("Id") or data.get("id"):
            user_id = data.get("Id") or data.get("id")
            return self.found(
                profile_url=f"https://www.roblox.com/users/{user_id}/profile",
                reason="Roblox API returned user data.",
                evidence=f"id={user_id}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Roblox response."
        )


class SourceHutProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="sourcehut",
            name="SourceHut",
            category="development",
            site_url="https://sr.ht",
            profile_url_template="https://sr.ht/~{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class HuggingFaceProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="huggingface",
            name="Hugging Face",
            category="development",
            site_url="https://huggingface.co",
            profile_url_template="https://huggingface.co/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class MastodonProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="mastodon",
            name="Mastodon (mastodon.social)",
            category="social",
            site_url="https://mastodon.social",
            profile_url_template="https://mastodon.social/@{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Checks mastodon.social only (not federated handle resolution).",
        )


class _MastodonInstanceProvider(JsonProvider):
    """Mastodon instance lookup via the public `/api/v1/accounts/lookup` endpoint."""

    mast_id: str
    mast_name: str
    mast_host: str
    mast_category: str = "social"

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self.mast_id,
            name=self.mast_name,
            category=self.mast_category,
            site_url=f"https://{self.mast_host}",
            profile_url_template=f"https://{self.mast_host}/@{{username}}",
            method=QueryMethod.JSON_MARKERS,
            notes="Checks this Mastodon instance's public account lookup API only.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        headers = dict(self.default_headers)
        headers["Accept"] = "application/json"
        return ProbeRequest(
            url=f"https://{self.mast_host}/api/v1/accounts/lookup?acct={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Mastodon API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        handle = str(data.get("username") or "")
        acct = str(data.get("acct") or handle)
        if handle.lower() == self.normalize_username(username).lower() and "." not in acct:
            return self.found(
                profile_url=profile_url,
                reason="Mastodon API returned a matching account.",
                evidence=f"username={handle}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Mastodon API returned a different account."
        )


class DetSocialProvider(_MastodonInstanceProvider):
    mast_id = "det-social"
    mast_name = "det.social"
    mast_host = "det.social"


class OsmTownProvider(_MastodonInstanceProvider):
    mast_id = "osm-town"
    mast_name = "OpenStreetMap Town"
    mast_host = "en.osm.town"


class FediscienceProvider(_MastodonInstanceProvider):
    mast_id = "fediscience"
    mast_name = "FediScience"
    mast_host = "fediscience.org"


class HachydermProvider(_MastodonInstanceProvider):
    mast_id = "hachyderm"
    mast_name = "Hachyderm"
    mast_host = "hachyderm.io"


class InfosecExchangeProvider(_MastodonInstanceProvider):
    mast_id = "infosec-exchange"
    mast_name = "Infosec.exchange"
    mast_host = "infosec.exchange"


class KolektivaSocialProvider(_MastodonInstanceProvider):
    mast_id = "kolektiva-social"
    mast_name = "Kolektiva.social"
    mast_host = "kolektiva.social"


class MastoEsProvider(_MastodonInstanceProvider):
    mast_id = "masto-es"
    mast_name = "masto.es"
    mast_host = "masto.es"


class MastodonAuProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-au"
    mast_name = "Mastodon.au"
    mast_host = "mastodon.au"


class MastodonBeProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-be"
    mast_name = "Mastodon.be"
    mast_host = "mastodon.be"


class MastodonClProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-cl"
    mast_name = "Mastodon.cl"
    mast_host = "mastodon.cl"


class MastodonComBrProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-com-br"
    mast_name = "Mastodon.com.br"
    mast_host = "mastodon.com.br"


class MastodonDeProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-de"
    mast_name = "Mastodon.de"
    mast_host = "mastodon.de"


class MastodonEeProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-ee"
    mast_name = "Mastodon.ee"
    mast_host = "mastodon.ee"


class GamedevMastodonProvider(_MastodonInstanceProvider):
    mast_id = "gamedev-mastodon"
    mast_name = "Mastodon Gamedev Place"
    mast_host = "mastodon.gamedev.place"


class MastodonIeProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-ie"
    mast_name = "Mastodon.ie"
    mast_host = "mastodon.ie"


class MastodonNlProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-nl"
    mast_name = "Mastodon.nl"
    mast_host = "mastodon.nl"


class MastodonScotProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-scot"
    mast_name = "Mastodon.scot"
    mast_host = "mastodon.scot"


class MastodonSdfProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-sdf"
    mast_name = "Mastodon SDF"
    mast_host = "mastodon.sdf.org"


class MastodonWorldProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-world"
    mast_name = "Mastodon.world"
    mast_host = "mastodon.world"


class MastodonappUkProvider(_MastodonInstanceProvider):
    mast_id = "mastodonapp-uk"
    mast_name = "MastodonApp.uk"
    mast_host = "mastodonapp.uk"


class MstdnCaProvider(_MastodonInstanceProvider):
    mast_id = "mstdn-ca"
    mast_name = "mstdn.ca"
    mast_host = "mstdn.ca"


class MstdnJpProvider(_MastodonInstanceProvider):
    mast_id = "mstdn-jp"
    mast_name = "mstdn.jp"
    mast_host = "mstdn.jp"


class MstdnPlusProvider(_MastodonInstanceProvider):
    mast_id = "mstdn-plus"
    mast_name = "MSTDN+"
    mast_host = "mstdn.plus"


class MstdnSocialProvider(_MastodonInstanceProvider):
    mast_id = "mstdn-social"
    mast_name = "mstdn.social"
    mast_host = "mstdn.social"


class NordenSocialProvider(_MastodonInstanceProvider):
    mast_id = "norden-social"
    mast_name = "norden.social"
    mast_host = "norden.social"


class RuhrSocialProvider(_MastodonInstanceProvider):
    mast_id = "ruhr-social"
    mast_name = "ruhr.social"
    mast_host = "ruhr.social"


class TchncsSocialProvider(_MastodonInstanceProvider):
    mast_id = "tchncs-social"
    mast_name = "social.tchncs.de"
    mast_host = "social.tchncs.de"


class VivaldiSocialProvider(_MastodonInstanceProvider):
    mast_id = "vivaldi-social"
    mast_name = "Vivaldi Social"
    mast_host = "social.vivaldi.net"


class TechLgbtProvider(_MastodonInstanceProvider):
    mast_id = "tech-lgbt"
    mast_name = "tech.lgbt"
    mast_host = "tech.lgbt"


class TroetCafeProvider(_MastodonInstanceProvider):
    mast_id = "troet-cafe"
    mast_name = "troet.cafe"
    mast_host = "troet.cafe"


class UniverseodonProvider(_MastodonInstanceProvider):
    mast_id = "universeodon"
    mast_name = "Universeodon"
    mast_host = "universeodon.com"


class M23IlluminatiOrgProvider(_MastodonInstanceProvider):
    mast_id = "23-illuminati-org"
    mast_name = "23.illuminati.org (Mastodon)"
    mast_host = "23.illuminati.org"


class AipiSocialProvider(_MastodonInstanceProvider):
    mast_id = "aipi-social"
    mast_name = "aipi.social (Mastodon)"
    mast_host = "aipi.social"


class AniWorkProvider(_MastodonInstanceProvider):
    mast_id = "ani-work"
    mast_name = "ani.work (Mastodon)"
    mast_host = "ani.work"


class ApobangpoSpaceProvider(_MastodonInstanceProvider):
    mast_id = "apobangpo-space"
    mast_name = "apobangpo.space (Mastodon)"
    mast_host = "apobangpo.space"


class ArchaeoSocialProvider(_MastodonInstanceProvider):
    mast_id = "archaeo-social"
    mast_name = "archaeo.social (Mastodon)"
    mast_host = "archaeo.social"


class ArvrSocialProvider(_MastodonInstanceProvider):
    mast_id = "arvr-social"
    mast_name = "arvr.social (Mastodon)"
    mast_host = "arvr.social"


class BabkaSocialProvider(_MastodonInstanceProvider):
    mast_id = "babka-social"
    mast_name = "babka.social (Mastodon)"
    mast_host = "babka.social"


class BahnSocialProvider(_MastodonInstanceProvider):
    mast_id = "bahn-social"
    mast_name = "bahn.social (Mastodon)"
    mast_host = "bahn.social"


class BarkLgbtProvider(_MastodonInstanceProvider):
    mast_id = "bark-lgbt"
    mast_name = "bark.lgbt (Mastodon)"
    mast_host = "bark.lgbt"


class BlorboSocialProvider(_MastodonInstanceProvider):
    mast_id = "blorbo-social"
    mast_name = "blorbo.social (Mastodon)"
    mast_host = "blorbo.social"


class BolognaOneProvider(_MastodonInstanceProvider):
    mast_id = "bologna-one"
    mast_name = "bologna.one (Mastodon)"
    mast_host = "bologna.one"


class BonnSocialProvider(_MastodonInstanceProvider):
    mast_id = "bonn-social"
    mast_name = "bonn.social (Mastodon)"
    mast_host = "bonn.social"


class BookstodonComProvider(_MastodonInstanceProvider):
    mast_id = "bookstodon-com"
    mast_name = "bookstodon.com (Mastodon)"
    mast_host = "bookstodon.com"


class BorikenSocialProvider(_MastodonInstanceProvider):
    mast_id = "boriken-social"
    mast_name = "boriken.social (Mastodon)"
    mast_host = "boriken.social"


class BurningboardNetProvider(_MastodonInstanceProvider):
    mast_id = "burningboard-net"
    mast_name = "burningboard.net (Mastodon)"
    mast_host = "burningboard.net"


class BurnoutCafeProvider(_MastodonInstanceProvider):
    mast_id = "burnout-cafe"
    mast_name = "burnout.cafe (Mastodon)"
    mast_host = "burnout.cafe"


class C7IoProvider(_MastodonInstanceProvider):
    mast_id = "c7-io"
    mast_name = "c7.io (Mastodon)"
    mast_host = "c7.io"


class ColoridEsProvider(_MastodonInstanceProvider):
    mast_id = "colorid-es"
    mast_name = "colorid.es (Mastodon)"
    mast_host = "colorid.es"


class ConnectopUsProvider(_MastodonInstanceProvider):
    mast_id = "connectop-us"
    mast_name = "connectop.us (Mastodon)"
    mast_host = "connectop.us"


class CulturSocialProvider(_MastodonInstanceProvider):
    mast_id = "cultur-social"
    mast_name = "cultur.social (Mastodon)"
    mast_host = "cultur.social"


class CupofteaSocialProvider(_MastodonInstanceProvider):
    mast_id = "cupoftea-social"
    mast_name = "cupoftea.social (Mastodon)"
    mast_host = "cupoftea.social"


class CvilleOnlineProvider(_MastodonInstanceProvider):
    mast_id = "cville-online"
    mast_name = "cville.online (Mastodon)"
    mast_host = "cville.online"


class CyberplaceSocialProvider(_MastodonInstanceProvider):
    mast_id = "cyberplace-social"
    mast_name = "cyberplace.social (Mastodon)"
    mast_host = "cyberplace.social"


class DarmstadtSocialProvider(_MastodonInstanceProvider):
    mast_id = "darmstadt-social"
    mast_name = "darmstadt.social (Mastodon)"
    mast_host = "darmstadt.social"


class DatasciSocialProvider(_MastodonInstanceProvider):
    mast_id = "datasci-social"
    mast_name = "datasci.social (Mastodon)"
    mast_host = "datasci.social"


class DefconSocialProvider(_MastodonInstanceProvider):
    mast_id = "defcon-social"
    mast_name = "defcon.social (Mastodon)"
    mast_host = "defcon.social"


class DevhubSocialProvider(_MastodonInstanceProvider):
    mast_id = "devhub-social"
    mast_name = "devhub.social (Mastodon)"
    mast_host = "devhub.social"


class DevianzeCityProvider(_MastodonInstanceProvider):
    mast_id = "devianze-city"
    mast_name = "devianze.city (Mastodon)"
    mast_host = "devianze.city"


class DmvCommunityProvider(_MastodonInstanceProvider):
    mast_id = "dmv-community"
    mast_name = "dmv.community (Mastodon)"
    mast_host = "dmv.community"


class DonphanSocialProvider(_MastodonInstanceProvider):
    mast_id = "donphan-social"
    mast_name = "donphan.social (Mastodon)"
    mast_host = "donphan.social"


class DresdenNetworkProvider(_MastodonInstanceProvider):
    mast_id = "dresden-network"
    mast_name = "dresden.network (Mastodon)"
    mast_host = "dresden.network"


class DrupalCommunityProvider(_MastodonInstanceProvider):
    mast_id = "drupal-community"
    mast_name = "drupal.community (Mastodon)"
    mast_host = "drupal.community"


class EarthLawProvider(_MastodonInstanceProvider):
    mast_id = "earth-law"
    mast_name = "earth.law (Mastodon)"
    mast_host = "earth.law"


class ElekkXyzProvider(_MastodonInstanceProvider):
    mast_id = "elekk-xyz"
    mast_name = "elekk.xyz (Mastodon)"
    mast_host = "elekk.xyz"


class EpicureSocialProvider(_MastodonInstanceProvider):
    mast_id = "epicure-social"
    mast_name = "epicure.social (Mastodon)"
    mast_host = "epicure.social"


class EstSocialProvider(_MastodonInstanceProvider):
    mast_id = "est-social"
    mast_name = "est.social (Mastodon)"
    mast_host = "est.social"


class EupolicySocialProvider(_MastodonInstanceProvider):
    mast_id = "eupolicy-social"
    mast_name = "eupolicy.social (Mastodon)"
    mast_host = "eupolicy.social"


class FairmoveNetProvider(_MastodonInstanceProvider):
    mast_id = "fairmove-net"
    mast_name = "fairmove.net (Mastodon)"
    mast_host = "fairmove.net"


class FamichikiJpProvider(_MastodonInstanceProvider):
    mast_id = "famichiki-jp"
    mast_name = "famichiki.jp (Mastodon)"
    mast_host = "famichiki.jp"


class FandomGardenProvider(_MastodonInstanceProvider):
    mast_id = "fandom-garden"
    mast_name = "fandom.garden (Mastodon)"
    mast_host = "fandom.garden"


class FediAtProvider(_MastodonInstanceProvider):
    mast_id = "fedi-at"
    mast_name = "fedi.at (Mastodon)"
    mast_host = "fedi.at"


class FlipboardSocialProvider(_MastodonInstanceProvider):
    mast_id = "flipboard-social"
    mast_name = "flipboard.social (Mastodon)"
    mast_host = "flipboard.social"


class FplSocialProvider(_MastodonInstanceProvider):
    mast_id = "fpl-social"
    mast_name = "fpl.social (Mastodon)"
    mast_host = "fpl.social"


class FpvSocialProvider(_MastodonInstanceProvider):
    mast_id = "fpv-social"
    mast_name = "fpv.social (Mastodon)"
    mast_host = "fpv.social"


class FrankfurtSocialProvider(_MastodonInstanceProvider):
    mast_id = "frankfurt-social"
    mast_name = "frankfurt.social (Mastodon)"
    mast_host = "frankfurt.social"


class FreiburgSocialProvider(_MastodonInstanceProvider):
    mast_id = "freiburg-social"
    mast_name = "freiburg.social (Mastodon)"
    mast_host = "freiburg.social"


class FribygdaNoProvider(_MastodonInstanceProvider):
    mast_id = "fribygda-no"
    mast_name = "fribygda.no (Mastodon)"
    mast_host = "fribygda.no"


class FriendsofdesotoSocialProvider(_MastodonInstanceProvider):
    mast_id = "friendsofdesoto-social"
    mast_name = "friendsofdesoto.social (Mastodon)"
    mast_host = "friendsofdesoto.social"


class FrikiverseZoneProvider(_MastodonInstanceProvider):
    mast_id = "frikiverse-zone"
    mast_name = "frikiverse.zone (Mastodon)"
    mast_host = "frikiverse.zone"


class FrontrangeCoProvider(_MastodonInstanceProvider):
    mast_id = "frontrange-co"
    mast_name = "frontrange.co (Mastodon)"
    mast_host = "frontrange.co"


class FuldaSocialProvider(_MastodonInstanceProvider):
    mast_id = "fulda-social"
    mast_name = "fulda.social (Mastodon)"
    mast_host = "fulda.social"


class FurriesClubProvider(_MastodonInstanceProvider):
    mast_id = "furries-club"
    mast_name = "furries.club (Mastodon)"
    mast_host = "furries.club"


class FurryEngineerProvider(_MastodonInstanceProvider):
    mast_id = "furry-engineer"
    mast_name = "furry.engineer (Mastodon)"
    mast_host = "furry.engineer"


class GamepadClubProvider(_MastodonInstanceProvider):
    mast_id = "gamepad-club"
    mast_name = "gamepad.club (Mastodon)"
    mast_host = "gamepad.club"


class GamerstavernOnlineProvider(_MastodonInstanceProvider):
    mast_id = "gamerstavern-online"
    mast_name = "gamerstavern.online (Mastodon)"
    mast_host = "gamerstavern.online"


class GardenstateSocialProvider(_MastodonInstanceProvider):
    mast_id = "gardenstate-social"
    mast_name = "gardenstate.social (Mastodon)"
    mast_host = "gardenstate.social"


class GayfrSocialProvider(_MastodonInstanceProvider):
    mast_id = "gayfr-social"
    mast_name = "gayfr.social (Mastodon)"
    mast_host = "gayfr.social"


class GaygeekSocialProvider(_MastodonInstanceProvider):
    mast_id = "gaygeek-social"
    mast_name = "gaygeek.social (Mastodon)"
    mast_host = "gaygeek.social"


class GlasgowSocialProvider(_MastodonInstanceProvider):
    mast_id = "glasgow-social"
    mast_name = "glasgow.social (Mastodon)"
    mast_host = "glasgow.social"


class GraphicsSocialProvider(_MastodonInstanceProvider):
    mast_id = "graphics-social"
    mast_name = "graphics.social (Mastodon)"
    mast_host = "graphics.social"


class GrazSocialProvider(_MastodonInstanceProvider):
    mast_id = "graz-social"
    mast_name = "graz.social (Mastodon)"
    mast_host = "graz.social"


class HNetSocialProvider(_MastodonInstanceProvider):
    mast_id = "h-net-social"
    mast_name = "h-net.social (Mastodon)"
    mast_host = "h-net.social"


class H4IoProvider(_MastodonInstanceProvider):
    mast_id = "h4-io"
    mast_name = "h4.io (Mastodon)"
    mast_host = "h4.io"


class HearMeSocialProvider(_MastodonInstanceProvider):
    mast_id = "hear-me-social"
    mast_name = "hear-me.social (Mastodon)"
    mast_host = "hear-me.social"


class HessenSocialProvider(_MastodonInstanceProvider):
    mast_id = "hessen-social"
    mast_name = "hessen.social (Mastodon)"
    mast_host = "hessen.social"


class HometechSocialProvider(_MastodonInstanceProvider):
    mast_id = "hometech-social"
    mast_name = "hometech.social (Mastodon)"
    mast_host = "hometech.social"


class HoosierSocialProvider(_MastodonInstanceProvider):
    mast_id = "hoosier-social"
    mast_name = "hoosier.social (Mastodon)"
    mast_host = "hoosier.social"


class IejiDeProvider(_MastodonInstanceProvider):
    mast_id = "ieji-de"
    mast_name = "ieji.de (Mastodon)"
    mast_host = "ieji.de"


class IndieauthorsSocialProvider(_MastodonInstanceProvider):
    mast_id = "indieauthors-social"
    mast_name = "indieauthors.social (Mastodon)"
    mast_host = "indieauthors.social"


class IndiewebSocialProvider(_MastodonInstanceProvider):
    mast_id = "indieweb-social"
    mast_name = "indieweb.social (Mastodon)"
    mast_host = "indieweb.social"


class JazztodonComProvider(_MastodonInstanceProvider):
    mast_id = "jazztodon-com"
    mast_name = "jazztodon.com (Mastodon)"
    mast_host = "jazztodon.com"


class KanoaDeProvider(_MastodonInstanceProvider):
    mast_id = "kanoa-de"
    mast_name = "kanoa.de (Mastodon)"
    mast_host = "kanoa.de"


class KarlsruheSocialDeProvider(_MastodonInstanceProvider):
    mast_id = "karlsruhe-social-de"
    mast_name = "karlsruhe-social.de (Mastodon)"
    mast_host = "karlsruhe-social.de"


class KatholischSocialProvider(_MastodonInstanceProvider):
    mast_id = "katholisch-social"
    mast_name = "katholisch.social (Mastodon)"
    mast_host = "katholisch.social"


class KcmoSocialProvider(_MastodonInstanceProvider):
    mast_id = "kcmo-social"
    mast_name = "kcmo.social (Mastodon)"
    mast_host = "kcmo.social"


class FalkCafeProvider(_MastodonInstanceProvider):
    mast_id = "falk-cafe"
    mast_name = "falk.cafe (Mastodon)"
    mast_host = "falk.cafe"


class KurrySocialProvider(_MastodonInstanceProvider):
    mast_id = "kurry-social"
    mast_name = "kurry.social (Mastodon)"
    mast_host = "kurry.social"


class KzooToProvider(_MastodonInstanceProvider):
    mast_id = "kzoo-to"
    mast_name = "kzoo.to (Mastodon)"
    mast_host = "kzoo.to"


class LearningdisabilitySocialProvider(_MastodonInstanceProvider):
    mast_id = "learningdisability-social"
    mast_name = "learningdisability.social (Mastodon)"
    mast_host = "learningdisability.social"


class LeipzigTownProvider(_MastodonInstanceProvider):
    mast_id = "leipzig-town"
    mast_name = "leipzig.town (Mastodon)"
    mast_host = "leipzig.town"


class LewackiSpaceProvider(_MastodonInstanceProvider):
    mast_id = "lewacki-space"
    mast_name = "lewacki.space (Mastodon)"
    mast_host = "lewacki.space"


class LibraryLoveProvider(_MastodonInstanceProvider):
    mast_id = "library-love"
    mast_name = "library.love (Mastodon)"
    mast_host = "library.love"


class LoungeTownProvider(_MastodonInstanceProvider):
    mast_id = "lounge-town"
    mast_name = "lounge.town (Mastodon)"
    mast_host = "lounge.town"


class LsbtMeProvider(_MastodonInstanceProvider):
    mast_id = "lsbt-me"
    mast_name = "lsbt.me (Mastodon)"
    mast_host = "lsbt.me"


class LudosphereFrProvider(_MastodonInstanceProvider):
    mast_id = "ludosphere-fr"
    mast_name = "ludosphere.fr (Mastodon)"
    mast_host = "ludosphere.fr"


class MachteburchSocialProvider(_MastodonInstanceProvider):
    mast_id = "machteburch-social"
    mast_name = "machteburch.social (Mastodon)"
    mast_host = "machteburch.social"


class MapstodonSpaceProvider(_MastodonInstanceProvider):
    mast_id = "mapstodon-space"
    mast_name = "mapstodon.space (Mastodon)"
    mast_host = "mapstodon.space"


class MastDragonFlyClubProvider(_MastodonInstanceProvider):
    mast_id = "mast-dragon-fly-club"
    mast_name = "mast.dragon-fly.club (Mastodon)"
    mast_host = "mast.dragon-fly.club"


class MastHpcSocialProvider(_MastodonInstanceProvider):
    mast_id = "mast-hpc-social"
    mast_name = "mast.hpc.social (Mastodon)"
    mast_host = "mast.hpc.social"


class MastLatProvider(_MastodonInstanceProvider):
    mast_id = "mast-lat"
    mast_name = "mast.lat (Mastodon)"
    mast_host = "mast.lat"


class MastoNuProvider(_MastodonInstanceProvider):
    mast_id = "masto-nu"
    mast_name = "masto.nu (Mastodon)"
    mast_host = "masto.nu"


class MastoNycProvider(_MastodonInstanceProvider):
    mast_id = "masto-nyc"
    mast_name = "masto.nyc (Mastodon)"
    mast_host = "masto.nyc"


class MastoPtProvider(_MastodonInstanceProvider):
    mast_id = "masto-pt"
    mast_name = "masto.pt (Mastodon)"
    mast_host = "masto.pt"


class MastoYttrxComProvider(_MastodonInstanceProvider):
    mast_id = "masto-yttrx-com"
    mast_name = "masto.yttrx.com (Mastodon)"
    mast_host = "masto.yttrx.com"


class MastodonBelgiumBeProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-belgium-be"
    mast_name = "mastodon-belgium.be (Mastodon)"
    mast_host = "mastodon-belgium.be"


class MastodonSwissOrgProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-swiss-org"
    mast_name = "mastodon-swiss.org (Mastodon)"
    mast_host = "mastodon-swiss.org"


class MastodonAfricaProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-africa"
    mast_name = "mastodon.africa (Mastodon)"
    mast_host = "mastodon.africa"


class MastodonBidaImProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-bida-im"
    mast_name = "mastodon.bida.im (Mastodon)"
    mast_host = "mastodon.bida.im"


class MastodonComPlProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-com-pl"
    mast_name = "mastodon.com.pl (Mastodon)"
    mast_host = "mastodon.com.pl"


class MastodonCrProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-cr"
    mast_name = "mastodon.cr (Mastodon)"
    mast_host = "mastodon.cr"


class MastodonEnergyProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-energy"
    mast_name = "mastodon.energy (Mastodon)"
    mast_host = "mastodon.energy"


class MastodonEusProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-eus"
    mast_name = "mastodon.eus (Mastodon)"
    mast_host = "mastodon.eus"


class MastodonGalProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-gal"
    mast_name = "mastodon.gal (Mastodon)"
    mast_host = "mastodon.gal"


class MastodonHosnetFrProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-hosnet-fr"
    mast_name = "mastodon.hosnet.fr (Mastodon)"
    mast_host = "mastodon.hosnet.fr"


class MastodonIowSocialProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-iow-social"
    mast_name = "mastodon.iow.social (Mastodon)"
    mast_host = "mastodon.iow.social"


class MastodonLaProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-la"
    mast_name = "mastodon.la (Mastodon)"
    mast_host = "mastodon.la"


class MastodonMeUkProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-me-uk"
    mast_name = "mastodon.me.uk (Mastodon)"
    mast_host = "mastodon.me.uk"


class MastodonMesnumeriquesFrProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-mesnumeriques-fr"
    mast_name = "mastodon.mesnumeriques.fr (Mastodon)"
    mast_host = "mastodon.mesnumeriques.fr"


class MastodonMlProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-ml"
    mast_name = "mastodon.ml (Mastodon)"
    mast_host = "mastodon.ml"


class MastodonNuProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-nu"
    mast_name = "mastodon.nu (Mastodon)"
    mast_host = "mastodon.nu"


class MastodonSgProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-sg"
    mast_name = "mastodon.sg (Mastodon)"
    mast_host = "mastodon.sg"


class MastodonTnProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-tn"
    mast_name = "mastodon.tn (Mastodon)"
    mast_host = "mastodon.tn"


class MastodonUnoProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-uno"
    mast_name = "mastodon.uno (Mastodon)"
    mast_host = "mastodon.uno"


class MastodonVlaanderenProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-vlaanderen"
    mast_name = "mastodon.vlaanderen (Mastodon)"
    mast_host = "mastodon.vlaanderen"


class MastodonWienProvider(_MastodonInstanceProvider):
    mast_id = "mastodon-wien"
    mast_name = "mastodon.wien (Mastodon)"
    mast_host = "mastodon.wien"


class MastodontechDeProvider(_MastodonInstanceProvider):
    mast_id = "mastodontech-de"
    mast_name = "mastodontech.de (Mastodon)"
    mast_host = "mastodontech.de"


class MastodonttiFiProvider(_MastodonInstanceProvider):
    mast_id = "mastodontti-fi"
    mast_name = "mastodontti.fi (Mastodon)"
    mast_host = "mastodontti.fi"


class MathstodonXyzProvider(_MastodonInstanceProvider):
    mast_id = "mathstodon-xyz"
    mast_name = "mathstodon.xyz (Mastodon)"
    mast_host = "mathstodon.xyz"


class MementomoriSocialProvider(_MastodonInstanceProvider):
    mast_id = "mementomori-social"
    mast_name = "mementomori.social (Mastodon)"
    mast_host = "mementomori.social"


class MetalheadClubProvider(_MastodonInstanceProvider):
    mast_id = "metalhead-club"
    mast_name = "metalhead.club (Mastodon)"
    mast_host = "metalhead.club"


class MindlySocialProvider(_MastodonInstanceProvider):
    mast_id = "mindly-social"
    mast_name = "mindly.social (Mastodon)"
    mast_host = "mindly.social"


class MographSocialProvider(_MastodonInstanceProvider):
    mast_id = "mograph-social"
    mast_name = "mograph.social (Mastodon)"
    mast_host = "mograph.social"


class MomouSocialProvider(_MastodonInstanceProvider):
    mast_id = "momou-social"
    mast_name = "momou.social (Mastodon)"
    mast_host = "momou.social"


class MountainsSocialProvider(_MastodonInstanceProvider):
    mast_id = "mountains-social"
    mast_name = "mountains.social (Mastodon)"
    mast_host = "mountains.social"


class MsMaritimeSocialProvider(_MastodonInstanceProvider):
    mast_id = "ms-maritime-social"
    mast_name = "ms.maritime.social (Mastodon)"
    mast_host = "ms.maritime.social"


class MstdnAnimexxDeProvider(_MastodonInstanceProvider):
    mast_id = "mstdn-animexx-de"
    mast_name = "mstdn.animexx.de (Mastodon)"
    mast_host = "mstdn.animexx.de"


class MstdnBusinessProvider(_MastodonInstanceProvider):
    mast_id = "mstdn-business"
    mast_name = "mstdn.business (Mastodon)"
    mast_host = "mstdn.business"


class MstdnDkProvider(_MastodonInstanceProvider):
    mast_id = "mstdn-dk"
    mast_name = "mstdn.dk (Mastodon)"
    mast_host = "mstdn.dk"


class MuenchenSocialProvider(_MastodonInstanceProvider):
    mast_id = "muenchen-social"
    mast_name = "muenchen.social (Mastodon)"
    mast_host = "muenchen.social"


class MuriNetworkProvider(_MastodonInstanceProvider):
    mast_id = "muri-network"
    mast_name = "muri.network (Mastodon)"
    mast_host = "muri.network"


class MusicianSocialProvider(_MastodonInstanceProvider):
    mast_id = "musician-social"
    mast_name = "musician.social (Mastodon)"
    mast_host = "musician.social"


class MusicworldSocialProvider(_MastodonInstanceProvider):
    mast_id = "musicworld-social"
    mast_name = "musicworld.social (Mastodon)"
    mast_host = "musicworld.social"


class MustardBlogProvider(_MastodonInstanceProvider):
    mast_id = "mustard-blog"
    mast_name = "mustard.blog (Mastodon)"
    mast_host = "mustard.blog"


class NerdcultureDeProvider(_MastodonInstanceProvider):
    mast_id = "nerdculture-de"
    mast_name = "nerdculture.de (Mastodon)"
    mast_host = "nerdculture.de"


class NewforestSocialProvider(_MastodonInstanceProvider):
    mast_id = "newforest-social"
    mast_name = "newforest.social (Mastodon)"
    mast_host = "newforest.social"


class NfldMeProvider(_MastodonInstanceProvider):
    mast_id = "nfld-me"
    mast_name = "nfld.me (Mastodon)"
    mast_host = "nfld.me"


class NocSocialProvider(_MastodonInstanceProvider):
    mast_id = "noc-social"
    mast_name = "noc.social (Mastodon)"
    mast_host = "noc.social"


class NrwSocialProvider(_MastodonInstanceProvider):
    mast_id = "nrw-social"
    mast_name = "nrw.social (Mastodon)"
    mast_host = "nrw.social"


class NwbSocialProvider(_MastodonInstanceProvider):
    mast_id = "nwb-social"
    mast_name = "nwb.social (Mastodon)"
    mast_host = "nwb.social"


class O3oCaProvider(_MastodonInstanceProvider):
    mast_id = "o3o-ca"
    mast_name = "o3o.ca (Mastodon)"
    mast_host = "o3o.ca"


class OhaiSocialProvider(_MastodonInstanceProvider):
    mast_id = "ohai-social"
    mast_name = "ohai.social (Mastodon)"
    mast_host = "ohai.social"


class OldenburgSocialProvider(_MastodonInstanceProvider):
    mast_id = "oldenburg-social"
    mast_name = "oldenburg.social (Mastodon)"
    mast_host = "oldenburg.social"


class OpencoasterNetProvider(_MastodonInstanceProvider):
    mast_id = "opencoaster-net"
    mast_name = "opencoaster.net (Mastodon)"
    mast_host = "opencoaster.net"


class OrganicaSocialProvider(_MastodonInstanceProvider):
    mast_id = "organica-social"
    mast_name = "organica.social (Mastodon)"
    mast_host = "organica.social"


class OsloTownProvider(_MastodonInstanceProvider):
    mast_id = "oslo-town"
    mast_name = "oslo.town (Mastodon)"
    mast_host = "oslo.town"


class PaktodonAsiaProvider(_MastodonInstanceProvider):
    mast_id = "paktodon-asia"
    mast_name = "paktodon.asia (Mastodon)"
    mast_host = "paktodon.asia"


class PawbFunProvider(_MastodonInstanceProvider):
    mast_id = "pawb-fun"
    mast_name = "pawb.fun (Mastodon)"
    mast_host = "pawb.fun"


class PeoplemakingGamesProvider(_MastodonInstanceProvider):
    mast_id = "peoplemaking-games"
    mast_name = "peoplemaking.games (Mastodon)"
    mast_host = "peoplemaking.games"


class PhpcSocialProvider(_MastodonInstanceProvider):
    mast_id = "phpc-social"
    mast_name = "phpc.social (Mastodon)"
    mast_host = "phpc.social"


class PiailleFrProvider(_MastodonInstanceProvider):
    mast_id = "piaille-fr"
    mast_name = "piaille.fr (Mastodon)"
    mast_host = "piaille.fr"


class PlanetearthSocialProvider(_MastodonInstanceProvider):
    mast_id = "planetearth-social"
    mast_name = "planetearth.social (Mastodon)"
    mast_host = "planetearth.social"


class PointlessChatProvider(_MastodonInstanceProvider):
    mast_id = "pointless-chat"
    mast_name = "pointless.chat (Mastodon)"
    mast_host = "pointless.chat"


class PoliversityItProvider(_MastodonInstanceProvider):
    mast_id = "poliversity-it"
    mast_name = "poliversity.it (Mastodon)"
    mast_host = "poliversity.it"


class PouetSpaceProvider(_MastodonInstanceProvider):
    mast_id = "pouet-space"
    mast_name = "pouet.space (Mastodon)"
    mast_host = "pouet.space"


class PrivacysafeSocialProvider(_MastodonInstanceProvider):
    mast_id = "privacysafe-social"
    mast_name = "privacysafe.social (Mastodon)"
    mast_host = "privacysafe.social"


class PsuSocialProvider(_MastodonInstanceProvider):
    mast_id = "psu-social"
    mast_name = "psu.social (Mastodon)"
    mast_host = "psu.social"


class QdonSpaceProvider(_MastodonInstanceProvider):
    mast_id = "qdon-space"
    mast_name = "qdon.space (Mastodon)"
    mast_host = "qdon.space"


class RailChatProvider(_MastodonInstanceProvider):
    mast_id = "rail-chat"
    mast_name = "rail.chat (Mastodon)"
    mast_host = "rail.chat"


class RetroGaidenComProvider(_MastodonInstanceProvider):
    mast_id = "retro-gaiden-com"
    mast_name = "retro-gaiden.com (Mastodon)"
    mast_host = "retro-gaiden.com"


class RheinneckarSocialProvider(_MastodonInstanceProvider):
    mast_id = "rheinneckar-social"
    mast_name = "rheinneckar.social (Mastodon)"
    mast_host = "rheinneckar.social"


class RivalsSpaceProvider(_MastodonInstanceProvider):
    mast_id = "rivals-space"
    mast_name = "rivals.space (Mastodon)"
    mast_host = "rivals.space"


class RollenspielSocialProvider(_MastodonInstanceProvider):
    mast_id = "rollenspiel-social"
    mast_name = "rollenspiel.social (Mastodon)"
    mast_host = "rollenspiel.social"


class RubySocialProvider(_MastodonInstanceProvider):
    mast_id = "ruby-social"
    mast_name = "ruby.social (Mastodon)"
    mast_host = "ruby.social"


class SaintPaulUsProvider(_MastodonInstanceProvider):
    mast_id = "saint-paul-us"
    mast_name = "saint-paul.us (Mastodon)"
    mast_host = "saint-paul.us"


class SakurajimaMoeProvider(_MastodonInstanceProvider):
    mast_id = "sakurajima-moe"
    mast_name = "sakurajima.moe (Mastodon)"
    mast_host = "sakurajima.moe"


class SfbaSocialProvider(_MastodonInstanceProvider):
    mast_id = "sfba-social"
    mast_name = "sfba.social (Mastodon)"
    mast_host = "sfba.social"


class ShelterMoeProvider(_MastodonInstanceProvider):
    mast_id = "shelter-moe"
    mast_name = "shelter.moe (Mastodon)"
    mast_host = "shelter.moe"


class SilverswordOnlineProvider(_MastodonInstanceProvider):
    mast_id = "silversword-online"
    mast_name = "silversword.online (Mastodon)"
    mast_host = "silversword.online"


class SkastodonComProvider(_MastodonInstanceProvider):
    mast_id = "skastodon-com"
    mast_name = "skastodon.com (Mastodon)"
    mast_host = "skastodon.com"


class SnabelenNoProvider(_MastodonInstanceProvider):
    mast_id = "snabelen-no"
    mast_name = "snabelen.no (Mastodon)"
    mast_host = "snabelen.no"


class SocelNetProvider(_MastodonInstanceProvider):
    mast_id = "socel-net"
    mast_name = "socel.net (Mastodon)"
    mast_host = "socel.net"


class SocialAnoxinonDeProvider(_MastodonInstanceProvider):
    mast_id = "social-anoxinon-de"
    mast_name = "social.anoxinon.de (Mastodon)"
    mast_host = "social.anoxinon.de"


class SocialCologneProvider(_MastodonInstanceProvider):
    mast_id = "social-cologne"
    mast_name = "social.cologne (Mastodon)"
    mast_host = "social.cologne"


class SocialFerrocarrilNetProvider(_MastodonInstanceProvider):
    mast_id = "social-ferrocarril-net"
    mast_name = "social.ferrocarril.net (Mastodon)"
    mast_host = "social.ferrocarril.net"


class SocialMainAnglerDeProvider(_MastodonInstanceProvider):
    mast_id = "social-main-angler-de"
    mast_name = "social.main-angler.de (Mastodon)"
    mast_host = "social.main-angler.de"


class SocialRoadfmFrProvider(_MastodonInstanceProvider):
    mast_id = "social-roadfm-fr"
    mast_name = "social.roadfm.fr (Mastodon)"
    mast_host = "social.roadfm.fr"


class SocialSciencesReProvider(_MastodonInstanceProvider):
    mast_id = "social-sciences-re"
    mast_name = "social.sciences.re (Mastodon)"
    mast_host = "social.sciences.re"


class SocialSiliconMoeProvider(_MastodonInstanceProvider):
    mast_id = "social-silicon-moe"
    mast_name = "social.silicon.moe (Mastodon)"
    mast_host = "social.silicon.moe"


class SocialSndevsComProvider(_MastodonInstanceProvider):
    mast_id = "social-sndevs-com"
    mast_name = "social.sndevs.com (Mastodon)"
    mast_host = "social.sndevs.com"


class SocialSpejsetOrgProvider(_MastodonInstanceProvider):
    mast_id = "social-spejset-org"
    mast_name = "social.spejset.org (Mastodon)"
    mast_host = "social.spejset.org"


class SocialbcCaProvider(_MastodonInstanceProvider):
    mast_id = "socialbc-ca"
    mast_name = "socialbc.ca (Mastodon)"
    mast_host = "socialbc.ca"


class SporeSocialProvider(_MastodonInstanceProvider):
    mast_id = "spore-social"
    mast_name = "spore.social (Mastodon)"
    mast_host = "spore.social"


class SquawkMytransponderComProvider(_MastodonInstanceProvider):
    mast_id = "squawk-mytransponder-com"
    mast_name = "squawk.mytransponder.com (Mastodon)"
    mast_host = "squawk.mytransponder.com"


class StereodonSocialProvider(_MastodonInstanceProvider):
    mast_id = "stereodon-social"
    mast_name = "stereodon.social (Mastodon)"
    mast_host = "stereodon.social"


class SuedenSocialProvider(_MastodonInstanceProvider):
    mast_id = "sueden-social"
    mast_name = "sueden.social (Mastodon)"
    mast_host = "sueden.social"


class SunnyGardenProvider(_MastodonInstanceProvider):
    mast_id = "sunny-garden"
    mast_name = "sunny.garden (Mastodon)"
    mast_host = "sunny.garden"


class SyzitoXyzProvider(_MastodonInstanceProvider):
    mast_id = "syzito-xyz"
    mast_name = "syzito.xyz (Mastodon)"
    mast_host = "syzito.xyz"


class TeaCodesProvider(_MastodonInstanceProvider):
    mast_id = "tea-codes"
    mast_name = "tea.codes (Mastodon)"
    mast_host = "tea.codes"


class TechtootsComProvider(_MastodonInstanceProvider):
    mast_id = "techtoots-com"
    mast_name = "techtoots.com (Mastodon)"
    mast_host = "techtoots.com"


class TheatlSocialProvider(_MastodonInstanceProvider):
    mast_id = "theatl-social"
    mast_name = "theatl.social (Mastodon)"
    mast_host = "theatl.social"


class TheblowerAuProvider(_MastodonInstanceProvider):
    mast_id = "theblower-au"
    mast_name = "theblower.au (Mastodon)"
    mast_host = "theblower.au"


class ThecanadianSocialProvider(_MastodonInstanceProvider):
    mast_id = "thecanadian-social"
    mast_name = "thecanadian.social (Mastodon)"
    mast_host = "thecanadian.social"


class TildeZoneProvider(_MastodonInstanceProvider):
    mast_id = "tilde-zone"
    mast_name = "tilde.zone (Mastodon)"
    mast_host = "tilde.zone"


class TkzOneProvider(_MastodonInstanceProvider):
    mast_id = "tkz-one"
    mast_name = "tkz.one (Mastodon)"
    mast_host = "tkz.one"


class ToadSocialProvider(_MastodonInstanceProvider):
    mast_id = "toad-social"
    mast_name = "toad.social (Mastodon)"
    mast_host = "toad.social"


class TokiSocialProvider(_MastodonInstanceProvider):
    mast_id = "toki-social"
    mast_name = "toki.social (Mastodon)"
    mast_host = "toki.social"


class TootFunamiTechProvider(_MastodonInstanceProvider):
    mast_id = "toot-funami-tech"
    mast_name = "toot.funami.tech (Mastodon)"
    mast_host = "toot.funami.tech"


class TootIoProvider(_MastodonInstanceProvider):
    mast_id = "toot-io"
    mast_name = "toot.io (Mastodon)"
    mast_host = "toot.io"


class TootKifRocksProvider(_MastodonInstanceProvider):
    mast_id = "toot-kif-rocks"
    mast_name = "toot.kif.rocks (Mastodon)"
    mast_host = "toot.kif.rocks"


class TootKiwiProvider(_MastodonInstanceProvider):
    mast_id = "toot-kiwi"
    mast_name = "toot.kiwi (Mastodon)"
    mast_host = "toot.kiwi"


class TootReProvider(_MastodonInstanceProvider):
    mast_id = "toot-re"
    mast_name = "toot.re (Mastodon)"
    mast_host = "toot.re"


class TootSiProvider(_MastodonInstanceProvider):
    mast_id = "toot-si"
    mast_name = "toot.si (Mastodon)"
    mast_host = "toot.si"


class TootWalesProvider(_MastodonInstanceProvider):
    mast_id = "toot-wales"
    mast_name = "toot.wales (Mastodon)"
    mast_host = "toot.wales"


class TooterSocialProvider(_MastodonInstanceProvider):
    mast_id = "tooter-social"
    mast_name = "tooter.social (Mastodon)"
    mast_host = "tooter.social"


class TootingChProvider(_MastodonInstanceProvider):
    mast_id = "tooting-ch"
    mast_name = "tooting.ch (Mastodon)"
    mast_host = "tooting.ch"


class TootsNuProvider(_MastodonInstanceProvider):
    mast_id = "toots-nu"
    mast_name = "toots.nu (Mastodon)"
    mast_host = "toots.nu"


class TownVoyagerBlueProvider(_MastodonInstanceProvider):
    mast_id = "town-voyager-blue"
    mast_name = "town.voyager.blue (Mastodon)"
    mast_host = "town.voyager.blue"


class TroetFediverseAtProvider(_MastodonInstanceProvider):
    mast_id = "troet-fediverse-at"
    mast_name = "troet.fediverse.at (Mastodon)"
    mast_host = "troet.fediverse.at"


class TuiterRocksProvider(_MastodonInstanceProvider):
    mast_id = "tuiter-rocks"
    mast_name = "tuiter.rocks (Mastodon)"
    mast_host = "tuiter.rocks"


class TyrolSocialProvider(_MastodonInstanceProvider):
    mast_id = "tyrol-social"
    mast_name = "tyrol.social (Mastodon)"
    mast_host = "tyrol.social"


class UmbracocommunitySocialProvider(_MastodonInstanceProvider):
    mast_id = "umbracocommunity-social"
    mast_name = "umbracocommunity.social (Mastodon)"
    mast_host = "umbracocommunity.social"


class UnionPlaceProvider(_MastodonInstanceProvider):
    mast_id = "union-place"
    mast_name = "union.place (Mastodon)"
    mast_host = "union.place"


class UriLifeProvider(_MastodonInstanceProvider):
    mast_id = "uri-life"
    mast_name = "uri.life (Mastodon)"
    mast_host = "uri.life"


class UrsalZoneProvider(_MastodonInstanceProvider):
    mast_id = "ursal-zone"
    mast_name = "ursal.zone (Mastodon)"
    mast_host = "ursal.zone"


class UrusaiSocialProvider(_MastodonInstanceProvider):
    mast_id = "urusai-social"
    mast_name = "urusai.social (Mastodon)"
    mast_host = "urusai.social"


class VareseSocialProvider(_MastodonInstanceProvider):
    mast_id = "varese-social"
    mast_name = "varese.social (Mastodon)"
    mast_host = "varese.social"


class VeganismSocialProvider(_MastodonInstanceProvider):
    mast_id = "veganism-social"
    mast_name = "veganism.social (Mastodon)"
    mast_host = "veganism.social"


class VklWorldProvider(_MastodonInstanceProvider):
    mast_id = "vkl-world"
    mast_name = "vkl.world (Mastodon)"
    mast_host = "vkl.world"


class W3cSocialProvider(_MastodonInstanceProvider):
    mast_id = "w3c-social"
    mast_name = "w3c.social (Mastodon)"
    mast_host = "w3c.social"


class WargamersSocialProvider(_MastodonInstanceProvider):
    mast_id = "wargamers-social"
    mast_name = "wargamers.social (Mastodon)"
    mast_host = "wargamers.social"


class WehavecookiesSocialProvider(_MastodonInstanceProvider):
    mast_id = "wehavecookies-social"
    mast_name = "wehavecookies.social (Mastodon)"
    mast_host = "wehavecookies.social"


class WienRocksProvider(_MastodonInstanceProvider):
    mast_id = "wien-rocks"
    mast_name = "wien.rocks (Mastodon)"
    mast_host = "wien.rocks"


class WitterCzProvider(_MastodonInstanceProvider):
    mast_id = "witter-cz"
    mast_name = "witter.cz (Mastodon)"
    mast_host = "witter.cz"


class WoodworkingGroupProvider(_MastodonInstanceProvider):
    mast_id = "woodworking-group"
    mast_name = "woodworking.group (Mastodon)"
    mast_host = "woodworking.group"


class WoofTechProvider(_MastodonInstanceProvider):
    mast_id = "woof-tech"
    mast_name = "woof.tech (Mastodon)"
    mast_host = "woof.tech"


class WxwMoeProvider(_MastodonInstanceProvider):
    mast_id = "wxw-moe"
    mast_name = "wxw.moe (Mastodon)"
    mast_host = "wxw.moe"


class _PixelfedInstanceProvider(JsonProvider):
    """Pixelfed instance lookup via the public `/api/v1/accounts/lookup` endpoint."""

    pix_id: str
    pix_name: str
    pix_host: str
    pix_category: str = "creative"

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self.pix_id,
            name=self.pix_name,
            category=self.pix_category,
            site_url=f"https://{self.pix_host}",
            profile_url_template=f"https://{self.pix_host}/{{username}}",
            method=QueryMethod.JSON_MARKERS,
            notes="Checks this Pixelfed instance's public account lookup API only.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        headers = dict(self.default_headers)
        headers["Accept"] = "application/json"
        return ProbeRequest(
            url=f"https://{self.pix_host}/api/v1/accounts/lookup?acct={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code in (400, 404):
            return self.not_found(reason="Pixelfed API reported no matching account.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        handle = str(data.get("username") or "")
        acct = str(data.get("acct") or handle)
        if handle.lower() == self.normalize_username(username).lower() and "." not in acct:
            return self.found(
                profile_url=profile_url,
                reason="Pixelfed API returned a matching account.",
                evidence=f"username={handle}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Pixelfed API returned a different account."
        )


class PixelfedArtProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-art"
    pix_name = "Pixelfed.art"
    pix_host = "pixelfed.art"


class PixelfedCaProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-ca"
    pix_name = "Pixelfed.ca"
    pix_host = "pixelfed.ca"


class PixelfedCzProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-cz"
    pix_name = "Pixelfed.cz"
    pix_host = "pixelfed.cz"


class PixelfedDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-de"
    pix_name = "Pixelfed.de"
    pix_host = "pixelfed.de"


class PixelfedFrProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-fr"
    pix_name = "Pixelfed.fr"
    pix_host = "pixelfed.fr"


class AlreadybeenchewedgumComProvider(_PixelfedInstanceProvider):
    pix_id = "alreadybeenchewedgum-com"
    pix_name = "alreadybeenchewedgum.com (Pixelfed)"
    pix_host = "alreadybeenchewedgum.com"


class AmbergSocialProvider(_PixelfedInstanceProvider):
    pix_id = "amberg-social"
    pix_name = "amberg.social (Pixelfed)"
    pix_host = "amberg.social"


class AntisocialsocialnetworkItProvider(_PixelfedInstanceProvider):
    pix_id = "antisocialsocialnetwork-it"
    pix_name = "antisocialsocialnetwork.it (Pixelfed)"
    pix_host = "antisocialsocialnetwork.it"


class AriadnePhotosProvider(_PixelfedInstanceProvider):
    pix_id = "ariadne-photos"
    pix_name = "ariadne.photos (Pixelfed)"
    pix_host = "ariadne.photos"


class ArtGlitchMonsterProvider(_PixelfedInstanceProvider):
    pix_id = "art-glitch-monster"
    pix_name = "art.glitch.monster (Pixelfed)"
    pix_host = "art.glitch.monster"


class ArtiSticEarthProvider(_PixelfedInstanceProvider):
    pix_id = "arti-stic-earth"
    pix_name = "arti.stic.earth (Pixelfed)"
    pix_host = "arti.stic.earth"


class BildMaechlerCloudProvider(_PixelfedInstanceProvider):
    pix_id = "bild-maechler-cloud"
    pix_name = "bild.maechler.cloud (Pixelfed)"
    pix_host = "bild.maechler.cloud"


class BitflippPhotosProvider(_PixelfedInstanceProvider):
    pix_id = "bitflipp-photos"
    pix_name = "bitflipp.photos (Pixelfed)"
    pix_host = "bitflipp.photos"


class BlikopVerwegComProvider(_PixelfedInstanceProvider):
    pix_id = "blikop-verweg-com"
    pix_name = "blikop.verweg.com (Pixelfed)"
    pix_host = "blikop.verweg.com"


class BrienHostedSpacebearEeProvider(_PixelfedInstanceProvider):
    pix_id = "brien-hosted-spacebear-ee"
    pix_name = "brien.hosted.spacebear.ee (Pixelfed)"
    pix_host = "brien.hosted.spacebear.ee"


class ChimpGestreiftNetProvider(_PixelfedInstanceProvider):
    pix_id = "chimp-gestreift-net"
    pix_name = "chimp.gestreift.net (Pixelfed)"
    pix_host = "chimp.gestreift.net"


class CinekiePhotosProvider(_PixelfedInstanceProvider):
    pix_id = "cinekie-photos"
    pix_name = "cinekie.photos (Pixelfed)"
    pix_host = "cinekie.photos"


class CordelSocialProvider(_PixelfedInstanceProvider):
    pix_id = "cordel-social"
    pix_name = "cordel.social (Pixelfed)"
    pix_host = "cordel.social"


class DavidclarkePhotosProvider(_PixelfedInstanceProvider):
    pix_id = "davidclarke-photos"
    pix_name = "davidclarke.photos (Pixelfed)"
    pix_host = "davidclarke.photos"


class DekadensMbhSeProvider(_PixelfedInstanceProvider):
    pix_id = "dekadens-mbh-se"
    pix_name = "dekadens.mbh.se (Pixelfed)"
    pix_host = "dekadens.mbh.se"


class DevPixelfedNetProvider(_PixelfedInstanceProvider):
    pix_id = "dev-pixelfed-net"
    pix_name = "dev.pixelfed.net (Pixelfed)"
    pix_host = "dev.pixelfed.net"


class EchobeachNlProvider(_PixelfedInstanceProvider):
    pix_id = "echobeach-nl"
    pix_name = "echobeach.nl (Pixelfed)"
    pix_host = "echobeach.nl"


class FakieQsdfOrgProvider(_PixelfedInstanceProvider):
    pix_id = "fakie-qsdf-org"
    pix_name = "fakie.qsdf.org (Pixelfed)"
    pix_host = "fakie.qsdf.org"


class FederatedPhotosProvider(_PixelfedInstanceProvider):
    pix_id = "federated-photos"
    pix_name = "federated.photos (Pixelfed)"
    pix_host = "federated.photos"


class FedigraphComProvider(_PixelfedInstanceProvider):
    pix_id = "fedigraph-com"
    pix_name = "fedigraph.com (Pixelfed)"
    pix_host = "fedigraph.com"


class FeedCollectivemediaSpaceProvider(_PixelfedInstanceProvider):
    pix_id = "feed-collectivemedia-space"
    pix_name = "feed.collectivemedia.space (Pixelfed)"
    pix_host = "feed.collectivemedia.space"


class FischmarktSocialProvider(_PixelfedInstanceProvider):
    pix_id = "fischmarkt-social"
    pix_name = "fischmarkt.social (Pixelfed)"
    pix_host = "fischmarkt.social"


class ForestsonDuckdnsOrgProvider(_PixelfedInstanceProvider):
    pix_id = "forestson-duckdns-org"
    pix_name = "forestson.duckdns.org (Pixelfed)"
    pix_host = "forestson.duckdns.org"


class FotoLibreBzhProvider(_PixelfedInstanceProvider):
    pix_id = "foto-libre-bzh"
    pix_name = "foto.libre.bzh (Pixelfed)"
    pix_host = "foto.libre.bzh"


class FotofedNlProvider(_PixelfedInstanceProvider):
    pix_id = "fotofed-nl"
    pix_name = "fotofed.nl (Pixelfed)"
    pix_host = "fotofed.nl"


class FotopubNetProvider(_PixelfedInstanceProvider):
    pix_id = "fotopub-net"
    pix_name = "fotopub.net (Pixelfed)"
    pix_host = "fotopub.net"


class FotosCuatesNetProvider(_PixelfedInstanceProvider):
    pix_id = "fotos-cuates-net"
    pix_name = "fotos.cuates.net (Pixelfed)"
    pix_host = "fotos.cuates.net"


class FotosLukasSchierenDeProvider(_PixelfedInstanceProvider):
    pix_id = "fotos-lukas-schieren-de"
    pix_name = "fotos.lukas-schieren.de (Pixelfed)"
    pix_host = "fotos.lukas-schieren.de"


class GiftmeLoveProvider(_PixelfedInstanceProvider):
    pix_id = "giftme-love"
    pix_name = "giftme.love (Pixelfed)"
    pix_host = "giftme.love"


class GogDjsat2CoUkProvider(_PixelfedInstanceProvider):
    pix_id = "gog-djsat2-co-uk"
    pix_name = "gog.djsat2.co.uk (Pixelfed)"
    pix_host = "gog.djsat2.co.uk"


class Gr8PicsProvider(_PixelfedInstanceProvider):
    pix_id = "gr8-pics"
    pix_name = "gr8.pics (Pixelfed)"
    pix_host = "gr8.pics"


class GramSocialProvider(_PixelfedInstanceProvider):
    pix_id = "gram-social"
    pix_name = "gram.social (Pixelfed)"
    pix_host = "gram.social"


class HibipixComProvider(_PixelfedInstanceProvider):
    pix_id = "hibipix-com"
    pix_name = "hibipix.com (Pixelfed)"
    pix_host = "hibipix.com"


class HitsujiCloudProvider(_PixelfedInstanceProvider):
    pix_id = "hitsuji-cloud"
    pix_name = "hitsuji.cloud (Pixelfed)"
    pix_host = "hitsuji.cloud"


class HofundBerzerkPlProvider(_PixelfedInstanceProvider):
    pix_id = "hofund-berzerk-pl"
    pix_name = "hofund.berzerk.pl (Pixelfed)"
    pix_host = "hofund.berzerk.pl"


class IgTeledynComProvider(_PixelfedInstanceProvider):
    pix_id = "ig-teledyn-com"
    pix_name = "ig.teledyn.com (Pixelfed)"
    pix_host = "ig.teledyn.com"


class ImageLincSystemsProvider(_PixelfedInstanceProvider):
    pix_id = "image-linc-systems"
    pix_name = "image.linc.systems (Pixelfed)"
    pix_host = "image.linc.systems"


class ImgPicsProvider(_PixelfedInstanceProvider):
    pix_id = "img-pics"
    pix_name = "img.pics (Pixelfed)"
    pix_host = "img.pics"


class InstaAaronlrobertsComProvider(_PixelfedInstanceProvider):
    pix_id = "insta-aaronlroberts-com"
    pix_name = "insta.aaronlroberts.com (Pixelfed)"
    pix_host = "insta.aaronlroberts.com"


class InstaJameszengWorkProvider(_PixelfedInstanceProvider):
    pix_id = "insta-jameszeng-work"
    pix_name = "insta.jameszeng.work (Pixelfed)"
    pix_host = "insta.jameszeng.work"


class InstafopsNetProvider(_PixelfedInstanceProvider):
    pix_id = "instafops-net"
    pix_name = "instafops.net (Pixelfed)"
    pix_host = "instafops.net"


class InstapixOrgProvider(_PixelfedInstanceProvider):
    pix_id = "instapix-org"
    pix_name = "instapix.org (Pixelfed)"
    pix_host = "instapix.org"


class InstaschnackDeProvider(_PixelfedInstanceProvider):
    pix_id = "instaschnack-de"
    pix_name = "instaschnack.de (Pixelfed)"
    pix_host = "instaschnack.de"


class KevinimbrechtsPhotosXalVaelarisOvhProvider(_PixelfedInstanceProvider):
    pix_id = "kevinimbrechts-photos-xal-vaelaris-ovh"
    pix_name = "kevinimbrechts-photos.xal-vaelaris.ovh (Pixelfed)"
    pix_host = "kevinimbrechts-photos.xal-vaelaris.ovh"


class KiekOpensoosNlProvider(_PixelfedInstanceProvider):
    pix_id = "kiek-opensoos-nl"
    pix_name = "kiek.opensoos.nl (Pixelfed)"
    pix_host = "kiek.opensoos.nl"


class KinkpicSiteProvider(_PixelfedInstanceProvider):
    pix_id = "kinkpic-site"
    pix_name = "kinkpic.site (Pixelfed)"
    pix_host = "kinkpic.site"


class KleinSocialProvider(_PixelfedInstanceProvider):
    pix_id = "klein-social"
    pix_name = "klein.social (Pixelfed)"
    pix_host = "klein.social"


class KrautPicsProvider(_PixelfedInstanceProvider):
    pix_id = "kraut-pics"
    pix_name = "kraut.pics (Pixelfed)"
    pix_host = "kraut.pics"


class LibertynodeCamProvider(_PixelfedInstanceProvider):
    pix_id = "libertynode-cam"
    pix_name = "libertynode.cam (Pixelfed)"
    pix_host = "libertynode.cam"


class LifeofAhabitualDevProvider(_PixelfedInstanceProvider):
    pix_id = "lifeof-ahabitual-dev"
    pix_name = "lifeof.ahabitual.dev (Pixelfed)"
    pix_host = "lifeof.ahabitual.dev"


class LiviOncreteUkProvider(_PixelfedInstanceProvider):
    pix_id = "livi-oncrete-uk"
    pix_name = "livi.oncrete.uk (Pixelfed)"
    pix_host = "livi.oncrete.uk"


class LoveinfocusPhotosProvider(_PixelfedInstanceProvider):
    pix_id = "loveinfocus-photos"
    pix_name = "loveinfocus.photos (Pixelfed)"
    pix_host = "loveinfocus.photos"


class LuzeedOrgProvider(_PixelfedInstanceProvider):
    pix_id = "luzeed-org"
    pix_name = "luzeed.org (Pixelfed)"
    pix_host = "luzeed.org"


class MellogramMellOsOrgProvider(_PixelfedInstanceProvider):
    pix_id = "mellogram-mell-os-org"
    pix_name = "mellogram.mell-os.org (Pixelfed)"
    pix_host = "mellogram.mell-os.org"


class MetapixlComProvider(_PixelfedInstanceProvider):
    pix_id = "metapixl-com"
    pix_name = "metapixl.com (Pixelfed)"
    pix_host = "metapixl.com"


class MiscellaneousClickProvider(_PixelfedInstanceProvider):
    pix_id = "miscellaneous-click"
    pix_name = "miscellaneous.click (Pixelfed)"
    pix_host = "miscellaneous.click"


class MosaicAngoziComProvider(_PixelfedInstanceProvider):
    pix_id = "mosaic-angozi-com"
    pix_name = "mosaic.angozi.com (Pixelfed)"
    pix_host = "mosaic.angozi.com"


class MutiraoSocialProvider(_PixelfedInstanceProvider):
    pix_id = "mutirao-social"
    pix_name = "mutirao.social (Pixelfed)"
    pix_host = "mutirao.social"


class MystoryDeHaanCcProvider(_PixelfedInstanceProvider):
    pix_id = "mystory-de-haan-cc"
    pix_name = "mystory.de-haan.cc (Pixelfed)"
    pix_host = "mystory.de-haan.cc"


class NegapixelSocialProvider(_PixelfedInstanceProvider):
    pix_id = "negapixel-social"
    pix_name = "negapixel.social (Pixelfed)"
    pix_host = "negapixel.social"


class NetworkThehoustoncollectiveComProvider(_PixelfedInstanceProvider):
    pix_id = "network-thehoustoncollective-com"
    pix_name = "network.thehoustoncollective.com (Pixelfed)"
    pix_host = "network.thehoustoncollective.com"


class NochudsnomastersComProvider(_PixelfedInstanceProvider):
    pix_id = "nochudsnomasters-com"
    pix_name = "nochudsnomasters.com (Pixelfed)"
    pix_host = "nochudsnomasters.com"


class OvercomplicatedSystemsProvider(_PixelfedInstanceProvider):
    pix_id = "overcomplicated-systems"
    pix_name = "overcomplicated.systems (Pixelfed)"
    pix_host = "overcomplicated.systems"


class P1xPicsProvider(_PixelfedInstanceProvider):
    pix_id = "p1x-pics"
    pix_name = "p1x.pics (Pixelfed)"
    pix_host = "p1x.pics"


class PawPhotoProvider(_PixelfedInstanceProvider):
    pix_id = "paw-photo"
    pix_name = "paw.photo (Pixelfed)"
    pix_host = "paw.photo"


class PenstagramBubblecAtProvider(_PixelfedInstanceProvider):
    pix_id = "penstagram-bubblec-at"
    pix_name = "penstagram.bubblec.at (Pixelfed)"
    pix_host = "penstagram.bubblec.at"


class PetTaxProvider(_PixelfedInstanceProvider):
    pix_id = "pet-tax"
    pix_name = "pet.tax (Pixelfed)"
    pix_host = "pet.tax"


class PfGogreenitNetProvider(_PixelfedInstanceProvider):
    pix_id = "pf-gogreenit-net"
    pix_name = "pf.gogreenit.net (Pixelfed)"
    pix_host = "pf.gogreenit.net"


class PfId10tItProvider(_PixelfedInstanceProvider):
    pix_id = "pf-id10t-it"
    pix_name = "pf.id10t.it (Pixelfed)"
    pix_host = "pf.id10t.it"


class PffOHinaDevProvider(_PixelfedInstanceProvider):
    pix_id = "pff-o-hina-dev"
    pix_name = "pff.o.hina.dev (Pixelfed)"
    pix_host = "pff.o.hina.dev"


class PhotoDeadpixelFunProvider(_PixelfedInstanceProvider):
    pix_id = "photo-deadpixel-fun"
    pix_name = "photo.deadpixel.fun (Pixelfed)"
    pix_host = "photo.deadpixel.fun"


class PhotoDresdenNetworkProvider(_PixelfedInstanceProvider):
    pix_id = "photo-dresden-network"
    pix_name = "photo.dresden.network (Pixelfed)"
    pix_host = "photo.dresden.network"


class PhotoLapineigeFrProvider(_PixelfedInstanceProvider):
    pix_id = "photo-lapineige-fr"
    pix_name = "photo.lapineige.fr (Pixelfed)"
    pix_host = "photo.lapineige.fr"


class PhotocaveNetProvider(_PixelfedInstanceProvider):
    pix_id = "photocave-net"
    pix_name = "photocave.net (Pixelfed)"
    pix_host = "photocave.net"


class PhotosDeathbycomputersCoUkProvider(_PixelfedInstanceProvider):
    pix_id = "photos-deathbycomputers-co-uk"
    pix_name = "photos.deathbycomputers.co.uk (Pixelfed)"
    pix_host = "photos.deathbycomputers.co.uk"


class PhotosDevoeMeProvider(_PixelfedInstanceProvider):
    pix_id = "photos-devoe-me"
    pix_name = "photos.devoe.me (Pixelfed)"
    pix_host = "photos.devoe.me"


class PhotosGrossermenschEuProvider(_PixelfedInstanceProvider):
    pix_id = "photos-grossermensch-eu"
    pix_name = "photos.grossermensch.eu (Pixelfed)"
    pix_host = "photos.grossermensch.eu"


class PhotosHeathSocialProvider(_PixelfedInstanceProvider):
    pix_id = "photos-heath-social"
    pix_name = "photos.heath.social (Pixelfed)"
    pix_host = "photos.heath.social"


class PhotosInabditoEuProvider(_PixelfedInstanceProvider):
    pix_id = "photos-inabdito-eu"
    pix_name = "photos.inabdito.eu (Pixelfed)"
    pix_host = "photos.inabdito.eu"


class PhotosKamloopsSocialProvider(_PixelfedInstanceProvider):
    pix_id = "photos-kamloops-social"
    pix_name = "photos.kamloops.social (Pixelfed)"
    pix_host = "photos.kamloops.social"


class PhotosXavsCaProvider(_PixelfedInstanceProvider):
    pix_id = "photos-xavs-ca"
    pix_name = "photos.xavs.ca (Pixelfed)"
    pix_host = "photos.xavs.ca"


class Pics86hateComProvider(_PixelfedInstanceProvider):
    pix_id = "pics-86hate-com"
    pix_name = "pics.86hate.com (Pixelfed)"
    pix_host = "pics.86hate.com"


class PicsAgroNaturaInfoProvider(_PixelfedInstanceProvider):
    pix_id = "pics-agro-natura-info"
    pix_name = "pics.agro-natura.info (Pixelfed)"
    pix_host = "pics.agro-natura.info"


class PicsBixelCloudProvider(_PixelfedInstanceProvider):
    pix_id = "pics-bixel-cloud"
    pix_name = "pics.bixel.cloud (Pixelfed)"
    pix_host = "pics.bixel.cloud"


class PicsBrocolisPartyProvider(_PixelfedInstanceProvider):
    pix_id = "pics-brocolis-party"
    pix_name = "pics.brocolis.party (Pixelfed)"
    pix_host = "pics.brocolis.party"


class PicsRysIoProvider(_PixelfedInstanceProvider):
    pix_id = "pics-rys-io"
    pix_name = "pics.rys.io (Pixelfed)"
    pix_host = "pics.rys.io"


class PicsYidhraFarmProvider(_PixelfedInstanceProvider):
    pix_id = "pics-yidhra-farm"
    pix_name = "pics.yidhra.farm (Pixelfed)"
    pix_host = "pics.yidhra.farm"


class PictoAnartistOrgProvider(_PixelfedInstanceProvider):
    pix_id = "picto-anartist-org"
    pix_name = "picto.anartist.org (Pixelfed)"
    pix_host = "picto.anartist.org"


class PixAmassaroEuProvider(_PixelfedInstanceProvider):
    pix_id = "pix-amassaro-eu"
    pix_name = "pix.amassaro.eu (Pixelfed)"
    pix_host = "pix.amassaro.eu"


class PixAmethystNameProvider(_PixelfedInstanceProvider):
    pix_id = "pix-amethyst-name"
    pix_name = "pix.amethyst.name (Pixelfed)"
    pix_host = "pix.amethyst.name"


class PixDarfwebYnhFrProvider(_PixelfedInstanceProvider):
    pix_id = "pix-darfweb-ynh-fr"
    pix_name = "pix.darfweb.ynh.fr (Pixelfed)"
    pix_host = "pix.darfweb.ynh.fr"


class PixDiaspodonFrProvider(_PixelfedInstanceProvider):
    pix_id = "pix-diaspodon-fr"
    pix_name = "pix.diaspodon.fr (Pixelfed)"
    pix_host = "pix.diaspodon.fr"


class PixDouxchampsNunesOvhProvider(_PixelfedInstanceProvider):
    pix_id = "pix-douxchamps-nunes-ovh"
    pix_name = "pix.douxchamps-nunes.ovh (Pixelfed)"
    pix_host = "pix.douxchamps-nunes.ovh"


class PixGemnocCaProvider(_PixelfedInstanceProvider):
    pix_id = "pix-gemnoc-ca"
    pix_name = "pix.gemnoc.ca (Pixelfed)"
    pix_host = "pix.gemnoc.ca"


class PixHeidlerEarthProvider(_PixelfedInstanceProvider):
    pix_id = "pix-heidler-earth"
    pix_name = "pix.heidler.earth (Pixelfed)"
    pix_host = "pix.heidler.earth"


class PixHillesSpaceProvider(_PixelfedInstanceProvider):
    pix_id = "pix-hilles-space"
    pix_name = "pix.hilles.space (Pixelfed)"
    pix_host = "pix.hilles.space"


class PixInternetiseviyorumTrProvider(_PixelfedInstanceProvider):
    pix_id = "pix-internetiseviyorum-tr"
    pix_name = "pix.internetiseviyorum.tr (Pixelfed)"
    pix_host = "pix.internetiseviyorum.tr"


class PixKassiopeiaCatProvider(_PixelfedInstanceProvider):
    pix_id = "pix-kassiopeia-cat"
    pix_name = "pix.kassiopeia.cat (Pixelfed)"
    pix_host = "pix.kassiopeia.cat"


class PixKocourClubProvider(_PixelfedInstanceProvider):
    pix_id = "pix-kocour-club"
    pix_name = "pix.kocour.club (Pixelfed)"
    pix_host = "pix.kocour.club"


class PixLalafellOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pix-lalafell-org"
    pix_name = "pix.lalafell.org (Pixelfed)"
    pix_host = "pix.lalafell.org"


class PixMatheorComProvider(_PixelfedInstanceProvider):
    pix_id = "pix-matheor-com"
    pix_name = "pix.matheor.com (Pixelfed)"
    pix_host = "pix.matheor.com"


class PixMygaiaOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pix-mygaia-org"
    pix_name = "pix.mygaia.org (Pixelfed)"
    pix_host = "pix.mygaia.org"


class PixOkunahDeProvider(_PixelfedInstanceProvider):
    pix_id = "pix-okunah-de"
    pix_name = "pix.okunah.de (Pixelfed)"
    pix_host = "pix.okunah.de"


class PixOpenriverNetProvider(_PixelfedInstanceProvider):
    pix_id = "pix-openriver-net"
    pix_name = "pix.openriver.net (Pixelfed)"
    pix_host = "pix.openriver.net"


class PixPenzbergMeProvider(_PixelfedInstanceProvider):
    pix_id = "pix-penzberg-me"
    pix_name = "pix.penzberg.me (Pixelfed)"
    pix_host = "pix.penzberg.me"


class PixPhotoblogsFyiProvider(_PixelfedInstanceProvider):
    pix_id = "pix-photoblogs-fyi"
    pix_name = "pix.photoblogs.fyi (Pixelfed)"
    pix_host = "pix.photoblogs.fyi"


class PixPlopoyopMeProvider(_PixelfedInstanceProvider):
    pix_id = "pix-plopoyop-me"
    pix_name = "pix.plopoyop.me (Pixelfed)"
    pix_host = "pix.plopoyop.me"


class PixRheallMeProvider(_PixelfedInstanceProvider):
    pix_id = "pix-rheall-me"
    pix_name = "pix.rheall.me (Pixelfed)"
    pix_host = "pix.rheall.me"


class PixSecurelabEuProvider(_PixelfedInstanceProvider):
    pix_id = "pix-securelab-eu"
    pix_name = "pix.securelab.eu (Pixelfed)"
    pix_host = "pix.securelab.eu"


class PixShirtlessGayProvider(_PixelfedInstanceProvider):
    pix_id = "pix-shirtless-gay"
    pix_name = "pix.shirtless.gay (Pixelfed)"
    pix_host = "pix.shirtless.gay"


class PixTstollMeProvider(_PixelfedInstanceProvider):
    pix_id = "pix-tstoll-me"
    pix_name = "pix.tstoll.me (Pixelfed)"
    pix_host = "pix.tstoll.me"


class PixWocsComNgProvider(_PixelfedInstanceProvider):
    pix_id = "pix-wocs-com-ng"
    pix_name = "pix.wocs.com.ng (Pixelfed)"
    pix_host = "pix.wocs.com.ng"


class PixX66DevProvider(_PixelfedInstanceProvider):
    pix_id = "pix-x66-dev"
    pix_name = "pix.x66.dev (Pixelfed)"
    pix_host = "pix.x66.dev"


class PixaroidDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixaroid-de"
    pix_name = "pixaroid.de (Pixelfed)"
    pix_host = "pixaroid.de"


class PixelBaschtSpaceProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-bascht-space"
    pix_name = "pixel.bascht.space (Pixelfed)"
    pix_host = "pixel.bascht.space"


class PixelCyanoAtProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-cyano-at"
    pix_name = "pixel.cyano.at (Pixelfed)"
    pix_host = "pixel.cyano.at"


class PixelDesordReProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-desord-re"
    pix_name = "pixel.desord.re (Pixelfed)"
    pix_host = "pixel.desord.re"


class PixelGebenslebenEuProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-gebensleben-eu"
    pix_name = "pixel.gebensleben.eu (Pixelfed)"
    pix_host = "pixel.gebensleben.eu"


class PixelInternationalotakuComProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-internationalotaku-com"
    pix_name = "pixel.internationalotaku.com (Pixelfed)"
    pix_host = "pixel.internationalotaku.com"


class PixelJakewhiteCloudProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-jakewhite-cloud"
    pix_name = "pixel.jakewhite.cloud (Pixelfed)"
    pix_host = "pixel.jakewhite.cloud"


class PixelKapteinisLvProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-kapteinis-lv"
    pix_name = "pixel.kapteinis.lv (Pixelfed)"
    pix_host = "pixel.kapteinis.lv"


class PixelKjzCaProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-kjz-ca"
    pix_name = "pixel.kjz.ca (Pixelfed)"
    pix_host = "pixel.kjz.ca"


class PixelMoahrDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-moahr-de"
    pix_name = "pixel.moahr.de (Pixelfed)"
    pix_host = "pixel.moahr.de"


class PixelOrgdupNetProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-orgdup-net"
    pix_name = "pixel.orgdup.net (Pixelfed)"
    pix_host = "pixel.orgdup.net"


class PixelRedsnakeIoProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-redsnake-io"
    pix_name = "pixel.redsnake.io (Pixelfed)"
    pix_host = "pixel.redsnake.io"


class PixelTodonEuProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-todon-eu"
    pix_name = "pixel.todon.eu (Pixelfed)"
    pix_host = "pixel.todon.eu"


class PixelTromdiensteDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-tromdienste-de"
    pix_name = "pixel.tromdienste.de (Pixelfed)"
    pix_host = "pixel.tromdienste.de"


class PixelWinklerfamilieEuProvider(_PixelfedInstanceProvider):
    pix_id = "pixel-winklerfamilie-eu"
    pix_name = "pixel.winklerfamilie.eu (Pixelfed)"
    pix_host = "pixel.winklerfamilie.eu"


class PixelfassaDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfassa-de"
    pix_name = "pixelfassa.de (Pixelfed)"
    pix_host = "pixelfassa.de"


class Pixelfed21314DeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-21314-de"
    pix_name = "pixelfed.21314.de (Pixelfed)"
    pix_host = "pixelfed.21314.de"


class PixelfedAargaunetChProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-aargaunet-ch"
    pix_name = "pixelfed.aargaunet.ch (Pixelfed)"
    pix_host = "pixelfed.aargaunet.ch"


class PixelfedAreckiSiteProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-arecki-site"
    pix_name = "pixelfed.arecki.site (Pixelfed)"
    pix_host = "pixelfed.arecki.site"


class PixelfedAshevillainsOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-ashevillains-org"
    pix_name = "pixelfed.ashevillains.org (Pixelfed)"
    pix_host = "pixelfed.ashevillains.org"


class PixelfedBachgauSocialProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-bachgau-social"
    pix_name = "pixelfed.bachgau.social (Pixelfed)"
    pix_host = "pixelfed.bachgau.social"


class PixelfedBirnerCloudProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-birner-cloud"
    pix_name = "pixelfed.birner.cloud (Pixelfed)"
    pix_host = "pixelfed.birner.cloud"


class PixelfedBlablalinuxBeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-blablalinux-be"
    pix_name = "pixelfed.blablalinux.be (Pixelfed)"
    pix_host = "pixelfed.blablalinux.be"


class PixelfedBrainstormesOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-brainstormes-org"
    pix_name = "pixelfed.brainstormes.org (Pixelfed)"
    pix_host = "pixelfed.brainstormes.org"


class PixelfedChledowskiComProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-chledowski-com"
    pix_name = "pixelfed.chledowski.com (Pixelfed)"
    pix_host = "pixelfed.chledowski.com"


class PixelfedClymerNetProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-clymer-net"
    pix_name = "pixelfed.clymer.net (Pixelfed)"
    pix_host = "pixelfed.clymer.net"


class PixelfedComProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-com"
    pix_name = "pixelfed.com (Pixelfed)"
    pix_host = "pixelfed.com"


class PixelfedCoupouFrProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-coupou-fr"
    pix_name = "pixelfed.coupou.fr (Pixelfed)"
    pix_host = "pixelfed.coupou.fr"


class PixelfedDamuttenChProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-damutten-ch"
    pix_name = "pixelfed.damutten.ch (Pixelfed)"
    pix_host = "pixelfed.damutten.ch"


class PixelfedDatenwallSynologyMeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-datenwall-synology-me"
    pix_name = "pixelfed.datenwall.synology.me (Pixelfed)"
    pix_host = "pixelfed.datenwall.synology.me"


class PixelfedDelaylamaDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-delaylama-de"
    pix_name = "pixelfed.delaylama.de (Pixelfed)"
    pix_host = "pixelfed.delaylama.de"


class PixelfedDesmuFrProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-desmu-fr"
    pix_name = "pixelfed.desmu.fr (Pixelfed)"
    pix_host = "pixelfed.desmu.fr"


class PixelfedDinnCaProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-dinn-ca"
    pix_name = "pixelfed.dinn.ca (Pixelfed)"
    pix_host = "pixelfed.dinn.ca"


class PixelfedDisconnMediaProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-disconn-media"
    pix_name = "pixelfed.disconn.media (Pixelfed)"
    pix_host = "pixelfed.disconn.media"


class PixelfedDwakiComProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-dwaki-com"
    pix_name = "pixelfed.dwaki.com (Pixelfed)"
    pix_host = "pixelfed.dwaki.com"


class PixelfedErneuerungDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-erneuerung-de"
    pix_name = "pixelfed.erneuerung.de (Pixelfed)"
    pix_host = "pixelfed.erneuerung.de"


class PixelfedFamiliarMediaProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-familiar-media"
    pix_name = "pixelfed.familiar.media (Pixelfed)"
    pix_host = "pixelfed.familiar.media"


class PixelfedFamilieBernerDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-familie-berner-de"
    pix_name = "pixelfed.familie-berner.de (Pixelfed)"
    pix_host = "pixelfed.familie-berner.de"


class PixelfedFediversityEuProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-fediversity-eu"
    pix_name = "pixelfed.fediversity.eu (Pixelfed)"
    pix_host = "pixelfed.fediversity.eu"


class PixelfedFlawbeeNetProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-flawbee-net"
    pix_name = "pixelfed.flawbee.net (Pixelfed)"
    pix_host = "pixelfed.flawbee.net"


class PixelfedFotoslebenArtProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-fotosleben-art"
    pix_name = "pixelfed.fotosleben.art (Pixelfed)"
    pix_host = "pixelfed.fotosleben.art"


class PixelfedFrancescomurgoloItProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-francescomurgolo-it"
    pix_name = "pixelfed.francescomurgolo.it (Pixelfed)"
    pix_host = "pixelfed.francescomurgolo.it"


class PixelfedGostopFyiProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-gostop-fyi"
    pix_name = "pixelfed.gostop.fyi (Pixelfed)"
    pix_host = "pixelfed.gostop.fyi"


class PixelfedGrazSocialProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-graz-social"
    pix_name = "pixelfed.graz.social (Pixelfed)"
    pix_host = "pixelfed.graz.social"


class PixelfedHoagDevProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-hoag-dev"
    pix_name = "pixelfed.hoag.dev (Pixelfed)"
    pix_host = "pixelfed.hoag.dev"


class PixelfedHylobatidaeOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-hylobatidae-org"
    pix_name = "pixelfed.hylobatidae.org (Pixelfed)"
    pix_host = "pixelfed.hylobatidae.org"


class PixelfedHysjOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-hysj-org"
    pix_name = "pixelfed.hysj.org (Pixelfed)"
    pix_host = "pixelfed.hysj.org"


class PixelfedIeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-ie"
    pix_name = "pixelfed.ie (Pixelfed)"
    pix_host = "pixelfed.ie"


class PixelfedJonakOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-jonak-org"
    pix_name = "pixelfed.jonak.org (Pixelfed)"
    pix_host = "pixelfed.jonak.org"


class PixelfedJudesignVisionProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-judesign-vision"
    pix_name = "pixelfed.judesign.vision (Pixelfed)"
    pix_host = "pixelfed.judesign.vision"


class PixelfedKeyboardvagabondComProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-keyboardvagabond-com"
    pix_name = "pixelfed.keyboardvagabond.com (Pixelfed)"
    pix_host = "pixelfed.keyboardvagabond.com"


class PixelfedKollektiviertNetProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-kollektiviert-net"
    pix_name = "pixelfed.kollektiviert.net (Pixelfed)"
    pix_host = "pixelfed.kollektiviert.net"


class PixelfedLarafernandesComProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-larafernandes-com"
    pix_name = "pixelfed.larafernandes.com (Pixelfed)"
    pix_host = "pixelfed.larafernandes.com"


class PixelfedLightnodeRuProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-lightnode-ru"
    pix_name = "pixelfed.lightnode.ru (Pixelfed)"
    pix_host = "pixelfed.lightnode.ru"


class PixelfedLouySocialProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-louy-social"
    pix_name = "pixelfed.louy.social (Pixelfed)"
    pix_host = "pixelfed.louy.social"


class PixelfedLqxNetProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-lqx-net"
    pix_name = "pixelfed.lqx.net (Pixelfed)"
    pix_host = "pixelfed.lqx.net"


class PixelfedLtProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-lt"
    pix_name = "pixelfed.lt (Pixelfed)"
    pix_host = "pixelfed.lt"


class PixelfedMayerRocksProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-mayer-rocks"
    pix_name = "pixelfed.mayer.rocks (Pixelfed)"
    pix_host = "pixelfed.mayer.rocks"


class PixelfedMcodevNetProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-mcodev-net"
    pix_name = "pixelfed.mcodev.net (Pixelfed)"
    pix_host = "pixelfed.mcodev.net"


class PixelfedMrakAtProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-mrak-at"
    pix_name = "pixelfed.mrak.at (Pixelfed)"
    pix_host = "pixelfed.mrak.at"


class PixelfedMywireOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-mywire-org"
    pix_name = "pixelfed.mywire.org (Pixelfed)"
    pix_host = "pixelfed.mywire.org"


class PixelfedNetsiXyzProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-netsi-xyz"
    pix_name = "pixelfed.netsi.xyz (Pixelfed)"
    pix_host = "pixelfed.netsi.xyz"


class PixelfedNetzKnotenDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-netz-knoten-de"
    pix_name = "pixelfed.netz-knoten.de (Pixelfed)"
    pix_host = "pixelfed.netz-knoten.de"


class PixelfedNudecriUnicampBrProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-nudecri-unicamp-br"
    pix_name = "pixelfed.nudecri.unicamp.br (Pixelfed)"
    pix_host = "pixelfed.nudecri.unicamp.br"


class PixelfedNycProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-nyc"
    pix_name = "pixelfed.nyc (Pixelfed)"
    pix_host = "pixelfed.nyc"


class PixelfedOmnibeansXyzProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-omnibeans-xyz"
    pix_name = "pixelfed.omnibeans.xyz (Pixelfed)"
    pix_host = "pixelfed.omnibeans.xyz"


class PixelfedOneProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-one"
    pix_name = "pixelfed.one (Pixelfed)"
    pix_host = "pixelfed.one"


class PixelfedOpenvutureComProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-openvuture-com"
    pix_name = "pixelfed.openvuture.com (Pixelfed)"
    pix_host = "pixelfed.openvuture.com"


class PixelfedOurheroandyClubProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-ourheroandy-club"
    pix_name = "pixelfed.ourheroandy.club (Pixelfed)"
    pix_host = "pixelfed.ourheroandy.club"


class PixelfedPabstMeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-pabst-me"
    pix_name = "pixelfed.pabst.me (Pixelfed)"
    pix_host = "pixelfed.pabst.me"


class PixelfedPixNChillFrProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-pix-n-chill-fr"
    pix_name = "pixelfed.pix-n-chill.fr (Pixelfed)"
    pix_host = "pixelfed.pix-n-chill.fr"


class PixelfedPzncOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-pznc-org"
    pix_name = "pixelfed.pznc.org (Pixelfed)"
    pix_host = "pixelfed.pznc.org"


class PixelfedRohlfshausDeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-rohlfshaus-de"
    pix_name = "pixelfed.rohlfshaus.de (Pixelfed)"
    pix_host = "pixelfed.rohlfshaus.de"


class PixelfedRuProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-ru"
    pix_name = "pixelfed.ru (Pixelfed)"
    pix_host = "pixelfed.ru"


class PixelfedSdmtubeFrProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-sdmtube-fr"
    pix_name = "pixelfed.sdmtube.fr (Pixelfed)"
    pix_host = "pixelfed.sdmtube.fr"


class PixelfedSlothlifeXyzProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-slothlife-xyz"
    pix_name = "pixelfed.slothlife.xyz (Pixelfed)"
    pix_host = "pixelfed.slothlife.xyz"


class PixelfedSpukwegNetProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-spukweg-net"
    pix_name = "pixelfed.spukweg.net (Pixelfed)"
    pix_host = "pixelfed.spukweg.net"


class PixelfedStevexOnlineProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-stevex-online"
    pix_name = "pixelfed.stevex.online (Pixelfed)"
    pix_host = "pixelfed.stevex.online"


class PixelfedTechhangoutSocialProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-techhangout-social"
    pix_name = "pixelfed.techhangout.social (Pixelfed)"
    pix_host = "pixelfed.techhangout.social"


class PixelfedTommydavidsSynologyMeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-tommydavids-synology-me"
    pix_name = "pixelfed.tommydavids.synology.me (Pixelfed)"
    pix_host = "pixelfed.tommydavids.synology.me"


class PixelfedTyb0FrProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-tyb0-fr"
    pix_name = "pixelfed.tyb0.fr (Pixelfed)"
    pix_host = "pixelfed.tyb0.fr"


class PixelfedUnlugArProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-unlug-ar"
    pix_name = "pixelfed.unlug.ar (Pixelfed)"
    pix_host = "pixelfed.unlug.ar"


class PixelfedVerysocialNlProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-verysocial-nl"
    pix_name = "pixelfed.verysocial.nl (Pixelfed)"
    pix_host = "pixelfed.verysocial.nl"


class PixelfedWizreyComProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-wizrey-com"
    pix_name = "pixelfed.wizrey.com (Pixelfed)"
    pix_host = "pixelfed.wizrey.com"


class PixelfedYveesOvhProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfed-yvees-ovh"
    pix_name = "pixelfed.yvees.ovh (Pixelfed)"
    pix_host = "pixelfed.yvees.ovh"


class PixelfeedHoptoMeProvider(_PixelfedInstanceProvider):
    pix_id = "pixelfeed-hopto-me"
    pix_name = "pixelfeed.hopto.me (Pixelfed)"
    pix_host = "pixelfeed.hopto.me"


class PixelisLuisaIsProvider(_PixelfedInstanceProvider):
    pix_id = "pixelis-luisa-is"
    pix_name = "pixelis.luisa.is (Pixelfed)"
    pix_host = "pixelis.luisa.is"


class PixelsBrunnerNinjaProvider(_PixelfedInstanceProvider):
    pix_id = "pixels-brunner-ninja"
    pix_name = "pixels.brunner.ninja (Pixelfed)"
    pix_host = "pixels.brunner.ninja"


class PixelsGsiLiProvider(_PixelfedInstanceProvider):
    pix_id = "pixels-gsi-li"
    pix_name = "pixels.gsi.li (Pixelfed)"
    pix_host = "pixels.gsi.li"


class PixelsMoeProvider(_PixelfedInstanceProvider):
    pix_id = "pixels-moe"
    pix_name = "pixels.moe (Pixelfed)"
    pix_host = "pixels.moe"


class PixelsNotfeelingSocialProvider(_PixelfedInstanceProvider):
    pix_id = "pixels-notfeeling-social"
    pix_name = "pixels.notfeeling.social (Pixelfed)"
    pix_host = "pixels.notfeeling.social"


class PixelsStormgrassComProvider(_PixelfedInstanceProvider):
    pix_id = "pixels-stormgrass-com"
    pix_name = "pixels.stormgrass.com (Pixelfed)"
    pix_host = "pixels.stormgrass.com"


class PixeyOrgProvider(_PixelfedInstanceProvider):
    pix_id = "pixey-org"
    pix_name = "pixey.org (Pixelfed)"
    pix_host = "pixey.org"


class PixfedDeadBrainFrProvider(_PixelfedInstanceProvider):
    pix_id = "pixfed-dead-brain-fr"
    pix_name = "pixfed.dead-brain.fr (Pixelfed)"
    pix_host = "pixfed.dead-brain.fr"


class PixlFiProvider(_PixelfedInstanceProvider):
    pix_id = "pixl-fi"
    pix_name = "pixl.fi (Pixelfed)"
    pix_host = "pixl.fi"


class PixtagramMeProvider(_PixelfedInstanceProvider):
    pix_id = "pixtagram-me"
    pix_name = "pixtagram.me (Pixelfed)"
    pix_host = "pixtagram.me"


class PostsSmalloaksClubProvider(_PixelfedInstanceProvider):
    pix_id = "posts-smalloaks-club"
    pix_name = "posts.smalloaks.club (Pixelfed)"
    pix_host = "posts.smalloaks.club"


class PxFilmfreedomNetProvider(_PixelfedInstanceProvider):
    pix_id = "px-filmfreedom-net"
    pix_name = "px.filmfreedom.net (Pixelfed)"
    pix_host = "px.filmfreedom.net"


class PxSignboardFunProvider(_PixelfedInstanceProvider):
    pix_id = "px-signboard-fun"
    pix_name = "px.signboard.fun (Pixelfed)"
    pix_host = "px.signboard.fun"


class PxToskInProvider(_PixelfedInstanceProvider):
    pix_id = "px-tosk-in"
    pix_name = "px.tosk.in (Pixelfed)"
    pix_host = "px.tosk.in"


class PxfdTRgWsProvider(_PixelfedInstanceProvider):
    pix_id = "pxfd-t-rg-ws"
    pix_name = "pxfd.t-rg.ws (Pixelfed)"
    pix_host = "pxfd.t-rg.ws"


class PxlAzrakIoProvider(_PixelfedInstanceProvider):
    pix_id = "pxl-azrak-io"
    pix_name = "pxl.azrak.io (Pixelfed)"
    pix_host = "pxl.azrak.io"


class PxlMxhdrNetProvider(_PixelfedInstanceProvider):
    pix_id = "pxl-mxhdr-net"
    pix_name = "pxl.mxhdr.net (Pixelfed)"
    pix_host = "pxl.mxhdr.net"


class PxlNochiiverseEuProvider(_PixelfedInstanceProvider):
    pix_id = "pxl-nochiiverse-eu"
    pix_name = "pxl.nochiiverse.eu (Pixelfed)"
    pix_host = "pxl.nochiiverse.eu"


class PxlT3ou4ComProvider(_PixelfedInstanceProvider):
    pix_id = "pxl-t3ou4-com"
    pix_name = "pxl.t3ou4.com (Pixelfed)"
    pix_host = "pxl.t3ou4.com"


class PxlfedDeProvider(_PixelfedInstanceProvider):
    pix_id = "pxlfed-de"
    pix_name = "pxlfed.de (Pixelfed)"
    pix_host = "pxlfed.de"


class PxlmoComProvider(_PixelfedInstanceProvider):
    pix_id = "pxlmo-com"
    pix_name = "pxlmo.com (Pixelfed)"
    pix_host = "pxlmo.com"


class ScattoSocialProvider(_PixelfedInstanceProvider):
    pix_id = "scatto-social"
    pix_name = "scatto.social (Pixelfed)"
    pix_host = "scatto.social"


class ScrimSocialProvider(_PixelfedInstanceProvider):
    pix_id = "scrim-social"
    pix_name = "scrim.social (Pixelfed)"
    pix_host = "scrim.social"


class ShootingfilmRocksProvider(_PixelfedInstanceProvider):
    pix_id = "shootingfilm-rocks"
    pix_name = "shootingfilm.rocks (Pixelfed)"
    pix_host = "shootingfilm.rocks"


class SmNfProvider(_PixelfedInstanceProvider):
    pix_id = "sm-nf"
    pix_name = "sm.nf (Pixelfed)"
    pix_host = "sm.nf"


class SocialBeaumondephotographyComProvider(_PixelfedInstanceProvider):
    pix_id = "social-beaumondephotography-com"
    pix_name = "social.beaumondephotography.com (Pixelfed)"
    pix_host = "social.beaumondephotography.com"


class SocialGabisonntagArtProvider(_PixelfedInstanceProvider):
    pix_id = "social-gabisonntag-art"
    pix_name = "social.gabisonntag.art (Pixelfed)"
    pix_host = "social.gabisonntag.art"


class SocialMingaSingersDeProvider(_PixelfedInstanceProvider):
    pix_id = "social-minga-singers-de"
    pix_name = "social.minga-singers.de (Pixelfed)"
    pix_host = "social.minga-singers.de"


class SocialPhotographyProvider(_PixelfedInstanceProvider):
    pix_id = "social-photography"
    pix_name = "social.photography (Pixelfed)"
    pix_host = "social.photography"


class SocialStreetcollectiveLeipzigDeProvider(_PixelfedInstanceProvider):
    pix_id = "social-streetcollective-leipzig-de"
    pix_name = "social.streetcollective-leipzig.de (Pixelfed)"
    pix_host = "social.streetcollective-leipzig.de"


class SocialVacikAtProvider(_PixelfedInstanceProvider):
    pix_id = "social-vacik-at"
    pix_name = "social.vacik.at (Pixelfed)"
    pix_host = "social.vacik.at"


class SocialVistDevProvider(_PixelfedInstanceProvider):
    pix_id = "social-vist-dev"
    pix_name = "social.vist.dev (Pixelfed)"
    pix_host = "social.vist.dev"


class SociallSeProvider(_PixelfedInstanceProvider):
    pix_id = "sociall-se"
    pix_name = "sociall.se (Pixelfed)"
    pix_host = "sociall.se"


class Staging1PixelfedAuProvider(_PixelfedInstanceProvider):
    pix_id = "staging1-pixelfed-au"
    pix_name = "staging1.pixelfed.au (Pixelfed)"
    pix_host = "staging1.pixelfed.au"


class StreetphotographySocialProvider(_PixelfedInstanceProvider):
    pix_id = "streetphotography-social"
    pix_name = "streetphotography.social (Pixelfed)"
    pix_host = "streetphotography.social"


class TestFreelensSocialProvider(_PixelfedInstanceProvider):
    pix_id = "test-freelens-social"
    pix_name = "test.freelens.social (Pixelfed)"
    pix_host = "test.freelens.social"


class VisualThedarphComProvider(_PixelfedInstanceProvider):
    pix_id = "visual-thedarph-com"
    pix_name = "visual.thedarph.com (Pixelfed)"
    pix_host = "visual.thedarph.com"


class WeitwegfreunDeProvider(_PixelfedInstanceProvider):
    pix_id = "weitwegfreun-de"
    pix_name = "weitwegfreun.de (Pixelfed)"
    pix_host = "weitwegfreun.de"


class WoodwidewebSocialProvider(_PixelfedInstanceProvider):
    pix_id = "woodwideweb-social"
    pix_name = "woodwideweb.social (Pixelfed)"
    pix_host = "woodwideweb.social"


class ZanqaNetProvider(_PixelfedInstanceProvider):
    pix_id = "zanqa-net"
    pix_name = "zanqa.net (Pixelfed)"
    pix_host = "zanqa.net"


class PinterestProvider(StatusCodeProvider):
    not_found_markers = ("page not found", "we couldn't find", "user not found.")

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="pinterest",
            name="Pinterest",
            category="social",
            site_url="https://www.pinterest.com",
            profile_url_template="https://www.pinterest.com/{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class TelegramProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="telegram",
            name="Telegram",
            category="social",
            site_url="https://t.me",
            profile_url_template="https://t.me/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Public t.me page check; may be ambiguous for some names.",
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        profile_url = self.profile_url(username)
        lower = body.lower()
        if status_code == 200:
            if "tgme_page_title" in lower and "tgme_page_extra" in lower:
                return self.found(
                    profile_url=profile_url,
                    reason="Telegram public page markers found.",
                    confidence=Confidence.MEDIUM,
                )
            if "if you have <strong>telegram</strong>" in lower and "tgme_page_extra" not in lower:
                return self.not_found(reason="Telegram returned a generic landing page.")
            return self.unknown(
                profile_url=profile_url,
                reason="Telegram response is ambiguous for existence checks.",
            )
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class GistProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="gist",
            name="GitHub Gist",
            category="development",
            site_url="https://gist.github.com",
            profile_url_template="https://gist.github.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class GiteaProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="gitea",
            name="Gitea.com",
            category="development",
            site_url="https://gitea.com",
            profile_url_template="https://gitea.com/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses Gitea public API on gitea.com.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://gitea.com/api/v1/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Gitea API returned 404.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if isinstance(data, dict) and data.get("login"):
            return self.found(
                profile_url=str(data.get("html_url") or profile_url),
                reason="Gitea API returned a user profile.",
                evidence=f"login={data.get('login')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Gitea response."
        )


class SteamProvider(StatusCodeProvider):
    not_found_markers = (
        "the specified profile could not be found",
        "steam community :: error",
        "profile could not be found",
    )

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="steam",
            name="Steam",
            category="gaming",
            site_url="https://steamcommunity.com",
            profile_url_template="https://steamcommunity.com/id/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Checks custom /id/ vanity URLs (not SteamID64 numeric profiles).",
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        profile_url = self.profile_url(username)
        if status_code == 200:
            marker = self.body_contains_any(body, self.not_found_markers)
            if marker:
                return self.not_found(
                    reason="Steam returned a profile-not-found page.", evidence=marker
                )
            # Public profile pages usually include profile content markers.
            found_marker = self.body_contains_any(
                body, ("profile_header", "playeravatar", "actual_persona_name")
            )
            if found_marker:
                return self.found(
                    profile_url=profile_url,
                    reason="Steam profile markers found.",
                    evidence=found_marker,
                    confidence=Confidence.MEDIUM,
                )
            return self.unknown(profile_url=profile_url, reason="Steam response was ambiguous.")
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class ItchIoProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="itchio",
            name="itch.io",
            category="gaming",
            site_url="https://itch.io",
            profile_url_template="https://itch.io/profile/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class OpenStreetMapProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="openstreetmap",
            name="OpenStreetMap",
            category="social",
            site_url="https://www.openstreetmap.org",
            profile_url_template="https://www.openstreetmap.org/user/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class PastebinProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="pastebin",
            name="Pastebin",
            category="tech",
            site_url="https://pastebin.com",
            profile_url_template="https://pastebin.com/u/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class FreesoundProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="freesound",
            name="Freesound",
            category="creative",
            site_url="https://freesound.org",
            profile_url_template="https://freesound.org/people/{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class AsciinemaProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="asciinema",
            name="asciinema",
            category="development",
            site_url="https://asciinema.org",
            profile_url_template="https://asciinema.org/~{username}",
            method=QueryMethod.STATUS_CODE,
        )


class LobstersProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="lobsters",
            name="Lobsters",
            category="news",
            site_url="https://lobste.rs",
            profile_url_template="https://lobste.rs/u/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class SlidesProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="slides",
            name="Slides",
            category="tech",
            site_url="https://slides.com",
            profile_url_template="https://slides.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class IFTTTProvider(StatusCodeProvider):
    not_found_markers = ("page not found",)
    # Porcelain profile pages include "404" in embedded app JSON; only the title text is decisive.

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="ifttt",
            name="IFTTT",
            category="tech",
            site_url="https://ifttt.com",
            profile_url_template="https://ifttt.com/p/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class TradingViewProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="tradingview",
            name="TradingView",
            category="finance",
            site_url="https://www.tradingview.com",
            profile_url_template="https://www.tradingview.com/u/{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class WattpadProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="wattpad",
            name="Wattpad",
            category="social",
            site_url="https://www.wattpad.com",
            profile_url_template="https://www.wattpad.com/user/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class DisqusProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="disqus",
            name="Disqus",
            category="social",
            site_url="https://disqus.com",
            profile_url_template="https://disqus.com/by/{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class DeviantArtProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="deviantart",
            name="DeviantArt",
            category="creative",
            site_url="https://www.deviantart.com",
            profile_url_template="https://www.deviantart.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class VKProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="vk",
            name="VK",
            category="social",
            site_url="https://vk.com",
            profile_url_template="https://vk.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class CodewarsProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="codewars",
            name="Codewars",
            category="development",
            site_url="https://www.codewars.com",
            profile_url_template="https://www.codewars.com/users/{username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://www.codewars.com/api/v1/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Codewars API returned 404.")
        if status_code != 200:
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if isinstance(data, dict) and data.get("username"):
            return self.found(
                profile_url=profile_url,
                reason="Codewars API returned a user profile.",
                evidence=f"username={data.get('username')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Codewars response."
        )


class SoundCloudProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="soundcloud",
            name="SoundCloud",
            category="creative",
            site_url="https://soundcloud.com",
            profile_url_template="https://soundcloud.com/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="May be affected by anti-bot/rate limits from some networks.",
        )


class GeocachingProvider(StatusCodeProvider):
    not_found_markers = ("not found", "dnf", "profile not found")

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="geocaching",
            name="Geocaching",
            category="social",
            site_url="https://www.geocaching.com",
            profile_url_template="https://www.geocaching.com/p/default.aspx?u={username}",
            method=QueryMethod.STATUS_CODE,
        )

    def profile_url(self, username: str) -> str:
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        return f"https://www.geocaching.com/p/default.aspx?u={safe}"

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        profile_url = self.profile_url(username)
        if status_code == 404:
            return self.not_found(reason="HTTP 404 response.")
        if status_code == 200:
            marker = self.body_contains_any(body, self.not_found_markers)
            title_missing = "dnf" in body.lower()[:5000] and "profile" in body.lower()[:5000]
            if marker and title_missing:
                return self.not_found(
                    reason="Geocaching returned a not-found page.", evidence=marker
                )
            if (
                "profile" in body.lower()
                and self.normalize_username(username).lower() in body.lower()
            ):
                return self.found(
                    profile_url=profile_url,
                    reason="Geocaching profile markers found.",
                    confidence=Confidence.MEDIUM,
                )
            return self.unknown(
                profile_url=profile_url, reason="Geocaching response was ambiguous."
            )
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class GumroadProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="gumroad",
            name="Gumroad",
            category="creative",
            site_url="https://gumroad.com",
            profile_url_template="https://gumroad.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class MyspaceProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="myspace",
            name="Myspace",
            category="social",
            site_url="https://myspace.com",
            profile_url_template="https://myspace.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class FreelancerProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="freelancer",
            name="Freelancer",
            category="tech",
            site_url="https://www.freelancer.com",
            profile_url_template="https://www.freelancer.com/u/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses Freelancer public API user lookup.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://www.freelancer.com/api/users/0.1/users?usernames%5B%5D={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        result = data.get("result")
        if not isinstance(result, dict):
            return self.unknown(
                profile_url=profile_url, reason="Unexpected Freelancer API response."
            )
        users = result.get("users")
        if isinstance(users, dict) and len(users) > 0:
            # username key may differ by case; verify any returned user matches.
            normalized = self.normalize_username(username).lower()
            for user in users.values():
                if isinstance(user, dict) and str(user.get("username", "")).lower() == normalized:
                    return self.found(
                        profile_url=profile_url,
                        reason="Freelancer API returned a matching user.",
                        evidence=f"username={user.get('username')}",
                    )
            # If API returned users but not exact match, be conservative.
            return self.unknown(
                profile_url=profile_url,
                reason="Freelancer API returned users but no exact username match.",
            )
        if isinstance(users, dict) and len(users) == 0:
            return self.not_found(reason="Freelancer API returned no matching user.")
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Freelancer response."
        )


class MonkeytypeProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="monkeytype",
            name="Monkeytype",
            category="gaming",
            site_url="https://monkeytype.com",
            profile_url_template="https://monkeytype.com/profile/{username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://api.monkeytype.com/users/{safe}/profile",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Monkeytype API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        payload = data.get("data")
        if isinstance(payload, dict) and (payload.get("name") or payload.get("personalBests")):
            name = payload.get("name") or self.normalize_username(username)
            return self.found(
                profile_url=profile_url,
                reason="Monkeytype API returned a profile.",
                evidence=f"name={name}",
            )
        if isinstance(data.get("message"), str) and "not found" in data["message"].lower():
            return self.not_found(reason="Monkeytype API reported user not found.")
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Monkeytype response."
        )


class SpeedrunComProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="speedruncom",
            name="Speedrun.com",
            category="gaming",
            site_url="https://www.speedrun.com",
            profile_url_template="https://www.speedrun.com/users/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses Speedrun.com public API lookup.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://www.speedrun.com/api/v1/users?lookup={safe}&max=20",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        items = data.get("data")
        if not isinstance(items, list):
            return self.unknown(
                profile_url=profile_url, reason="Unexpected Speedrun.com API response."
            )
        normalized = self.normalize_username(username).lower()
        for item in items:
            if not isinstance(item, dict):
                continue
            names = item.get("names") or {}
            intl = str(names.get("international", "")).lower()
            if intl == normalized:
                weblink = item.get("weblink") or profile_url
                return self.found(
                    profile_url=str(weblink),
                    reason="Speedrun.com API returned a matching user.",
                    evidence=f"name={names.get('international')}",
                )
        if len(items) == 0:
            return self.not_found(reason="Speedrun.com API returned no matching user.")
        return self.not_found(reason="Speedrun.com API returned no exact username match.")


class ModrinthProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="modrinth",
            name="Modrinth",
            category="gaming",
            site_url="https://modrinth.com",
            profile_url_template="https://modrinth.com/user/{username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://api.modrinth.com/v2/user/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Modrinth API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if data.get("username"):
            return self.found(
                profile_url=profile_url,
                reason="Modrinth API returned a user profile.",
                evidence=f"username={data.get('username')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Modrinth response."
        )


class LiberapayProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="liberapay",
            name="Liberapay",
            category="finance",
            site_url="https://liberapay.com",
            profile_url_template="https://liberapay.com/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Public profile endpoint; some profiles may be limited.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://liberapay.com/{safe}/public.json",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Liberapay returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if data.get("username"):
            return self.found(
                profile_url=profile_url,
                reason="Liberapay public profile returned.",
                evidence=f"username={data.get('username')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Liberapay response."
        )


class WordPressProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="wordpress",
            name="WordPress.org",
            category="blogging",
            site_url="https://wordpress.org",
            profile_url_template="https://profiles.wordpress.org/{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class InstructablesProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="instructables",
            name="Instructables",
            category="creative",
            site_url="https://www.instructables.com",
            profile_url_template="https://www.instructables.com/member/{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class FreeCodeCampProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="freecodecamp",
            name="freeCodeCamp Forum",
            category="education",
            site_url="https://forum.freecodecamp.org",
            profile_url_template="https://forum.freecodecamp.org/u/{username}/summary",
            method=QueryMethod.JSON_MARKERS,
            notes="Checks freeCodeCamp forum (Discourse) public profile.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://forum.freecodecamp.org/u/{safe}.json",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="freeCodeCamp forum returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        user = data.get("user")
        if isinstance(user, dict) and user.get("username"):
            return self.found(
                profile_url=profile_url,
                reason="freeCodeCamp forum returned a user profile.",
                evidence=f"username={user.get('username')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify freeCodeCamp response."
        )


class OpenLibraryProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="openlibrary",
            name="Open Library",
            category="knowledge",
            site_url="https://openlibrary.org",
            profile_url_template="https://openlibrary.org/people/{username}",
            method=QueryMethod.JSON_MARKERS,
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://openlibrary.org/people/{safe}.json",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Open Library returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if data.get("key") and data.get("type", {}).get("key") == "/type/user":
            return self.found(
                profile_url=profile_url,
                reason="Open Library returned a user profile.",
                evidence=f"key={data.get('key')}",
            )
        if data.get("displayname") or data.get("username"):
            return self.found(
                profile_url=profile_url,
                reason="Open Library returned a user profile.",
                evidence=f"name={data.get('displayname') or data.get('username')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Open Library response."
        )


class DuolingoProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="duolingo",
            name="Duolingo",
            category="education",
            site_url="https://www.duolingo.com",
            profile_url_template="https://www.duolingo.com/profile/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses Duolingo public user lookup endpoint.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://www.duolingo.com/2017-06-30/users?username={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        users = data.get("users")
        if isinstance(users, list):
            normalized = self.normalize_username(username).lower()
            for user in users:
                if isinstance(user, dict) and str(user.get("username", "")).lower() == normalized:
                    return self.found(
                        profile_url=profile_url,
                        reason="Duolingo API returned a matching user.",
                        evidence=f"username={user.get('username')}",
                    )
            if len(users) == 0:
                return self.not_found(reason="Duolingo API returned no matching user.")
            return self.not_found(reason="Duolingo API returned no exact username match.")
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Duolingo response."
        )


class OpenCollectiveProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="opencollective",
            name="Open Collective",
            category="finance",
            site_url="https://opencollective.com",
            profile_url_template="https://opencollective.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class BlueskyProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="bluesky",
            name="Bluesky",
            category="social",
            site_url="https://bsky.app",
            profile_url_template="https://bsky.app/profile/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Checks Bluesky handle/profile via public API (handle or DID).",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        normalized = self.normalize_username(username)
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        if "." not in normalized and not normalized.lower().startswith("did:"):
            # Bare names have no AT handle. Resolve the default
            # <name>.bsky.social handle through typeahead before giving up.
            query = quote(f"{normalized}.bsky.social", safe="._-")
            url = (
                "https://public.api.bsky.app/xrpc/app.bsky.actor.searchActorsTypeahead"
                f"?q={query}&limit=10"
            )
        else:
            safe = quote(normalized, safe="._-")
            url = f"https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor={safe}"
        return req.__class__(
            url=url,
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        normalized = self.normalize_username(username)
        if (
            status_code == 200
            and isinstance(data, dict)
            and isinstance(data.get("actors"), list)
            and "." not in normalized
        ):
            expected = f"{normalized}.bsky.social".lower()
            for actor in data["actors"]:
                if isinstance(actor, dict) and str(actor.get("handle", "")).lower() == expected:
                    handle = actor["handle"]
                    return self.found(
                        profile_url=f"https://bsky.app/profile/{handle}",
                        reason="Bluesky typeahead resolved the default handle.",
                        evidence=f"handle={handle}",
                    )
            return self.not_found(reason="No Bluesky profile at the default .bsky.social handle.")
        if status_code == 400:
            # Bluesky returns 400 with "Profile not found" for missing handles,
            # and "Invalid AT identifier" when a bare username is not a handle.
            message = str(data.get("message", "")) if isinstance(data, dict) else ""
            lowered = message.lower()
            if "not found" in lowered:
                return self.not_found(reason="Bluesky API reported profile not found.")
            if "invalid at identifier" in lowered:
                return self.unknown(
                    profile_url=profile_url,
                    reason="Bluesky needs a full handle (name.bsky.social) or DID.",
                    evidence=message,
                )
            return self.unknown(
                profile_url=profile_url,
                reason=message or f"Unexpected HTTP {status_code} response.",
            )
        if status_code == 404:
            return self.not_found(reason="Bluesky API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if data.get("handle") or data.get("did"):
            handle = data.get("handle") or self.normalize_username(username)
            return self.found(
                profile_url=f"https://bsky.app/profile/{handle}",
                reason="Bluesky API returned a profile.",
                evidence=f"handle={handle}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Bluesky response."
        )


class SpeakerDeckProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="speakerdeck",
            name="Speaker Deck",
            category="tech",
            site_url="https://speakerdeck.com",
            profile_url_template="https://speakerdeck.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class OpenBuildServiceProvider(StatusCodeProvider):
    not_found_markers = ("user not found",)

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="obs",
            name="openSUSE Build Service",
            category="development",
            site_url="https://build.opensuse.org",
            profile_url_template="https://build.opensuse.org/users/{username}",
            method=QueryMethod.STATUS_CODE,
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        profile_url = self.profile_url(username)
        if status_code == 200:
            lower = body.lower()
            if self.body_contains_any(body, self.not_found_markers):
                return self.not_found(
                    reason="OBS reports no such user.",
                    evidence="user not found",
                )
            if "profile of " in lower and self.normalize_username(username).lower() in lower:
                return self.found(
                    profile_url=profile_url,
                    reason="OBS profile page markers found.",
                    confidence=Confidence.MEDIUM,
                )
            # OBS serves a generic welcome/home page for missing users.
            if "<title>welcome" in lower or "welcome - opensuse build service" in lower:
                return self.not_found(
                    reason="OBS returned the generic welcome page (user likely missing)."
                )
            return self.unknown(profile_url=profile_url, reason="OBS response was ambiguous.")
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class PixelfedProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="pixelfed",
            name="Pixelfed (pixelfed.social)",
            category="social",
            site_url="https://pixelfed.social",
            profile_url_template="https://pixelfed.social/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Checks pixelfed.social only (not federated handle resolution).",
        )


class OsuProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="osu",
            name="osu!",
            category="gaming",
            site_url="https://osu.ppy.sh",
            profile_url_template="https://osu.ppy.sh/users/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Accepts username/ID in profile URL; response may vary by handle.",
        )


class FramatubeProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="framatube",
            name="Framatube (PeerTube)",
            category="video",
            site_url="https://framatube.org",
            profile_url_template="https://framatube.org/accounts/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Checks Framatube instance only (PeerTube account).",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://framatube.org/api/v1/accounts/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="PeerTube API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if data.get("name") or data.get("id"):
            name = data.get("name") or data.get("displayName") or self.normalize_username(username)
            return self.found(
                profile_url=profile_url,
                reason="PeerTube API returned an account.",
                evidence=f"name={name}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify PeerTube response."
        )


_LEETCODE_QUERY = "query user($username: String!) { matchedUser(username: $username) { username } }"
_ANILIST_QUERY = "query ($name: String) { User(name: $name) { id name } }"


class CodeforcesProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="codeforces",
            name="Codeforces",
            category="development",
            site_url="https://codeforces.com",
            profile_url_template="https://codeforces.com/profile/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the Codeforces public user.info API.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://codeforces.com/api/user.info?handles={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if isinstance(data, dict):
            if data.get("status") == "OK":
                result = data.get("result")
                if isinstance(result, list) and result:
                    first = result[0] if isinstance(result[0], dict) else {}
                    handle = str(first.get("handle") or "")
                    if handle.lower() == self.normalize_username(username).lower():
                        return self.found(
                            profile_url=profile_url,
                            reason="Codeforces API returned a user record.",
                            evidence=f"handle={handle}",
                        )
                    # The API can resolve some queries to a different handle; do not
                    # report that as a match for the requested username.
                    return self.unknown(
                        profile_url=profile_url,
                        reason="Codeforces API returned a different handle.",
                    )
            comment = str(data.get("comment", "")).lower()
            if status_code == 400 and ("not found" in comment or "no such" in comment):
                return self.not_found(reason="Codeforces API reported user not found.")
        if status_code == 404:
            return self.not_found(reason="Codeforces API returned 404.")
        return self.unknown(
            profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
        )


class LeetCodeProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="leetcode",
            name="LeetCode",
            category="development",
            site_url="https://leetcode.com",
            profile_url_template="https://leetcode.com/{username}/",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses LeetCode's public GraphQL matchedUser query.",
        )

    def build_request(self, username: str):
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        headers["Content-Type"] = "application/json"
        headers["Referer"] = "https://leetcode.com/"
        return req.__class__(
            url="https://leetcode.com/graphql",
            method="POST",
            headers=headers,
            json_body={
                "query": _LEETCODE_QUERY,
                "variables": {"username": self.normalize_username(username)},
            },
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="LeetCode returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        errors = data.get("errors")
        if isinstance(errors, list):
            for error in errors:
                message = (
                    str(error.get("message", "")).lower()
                    if isinstance(error, dict)
                    else str(error).lower()
                )
                if "does not exist" in message or "not found" in message:
                    return self.not_found(reason="LeetCode GraphQL reported user not found.")
        payload = data.get("data")
        matched = payload.get("matchedUser") if isinstance(payload, dict) else None
        if isinstance(matched, dict) and matched.get("username"):
            return self.found(
                profile_url=profile_url,
                reason="LeetCode GraphQL returned a matched user.",
                evidence=f"username={matched.get('username')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify LeetCode response."
        )


class _StackExchangeSiteProvider(JsonProvider):
    """Stack Exchange network lookup via the public users API."""

    se_id: str
    se_name: str
    se_host: str
    se_site: str
    se_category: str = "development"

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self.se_id,
            name=self.se_name,
            category=self.se_category,
            site_url=f"https://{self.se_host}",
            profile_url_template=f"https://{self.se_host}/users/{{username}}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the Stack Exchange public API; requires an exact display-name match. Quota is IP-based.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=(
                f"https://api.stackexchange.com/2.3/users?inname={safe}"
                f"&site={self.se_site}&filter=default"
            ),
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code != 200 or not isinstance(data, dict):
            detail = ""
            if isinstance(data, dict):
                detail = str(data.get("error_message") or data.get("error_name") or "")
            reason = f"Stack Exchange API HTTP {status_code}"
            if detail:
                reason = f"{reason}: {detail}"
            return self.unknown(profile_url=profile_url, reason=reason)
        items = data.get("items")
        if not isinstance(items, list):
            detail = str(data.get("error_message") or data.get("error_name") or "")
            reason = "Unexpected Stack Exchange API response."
            if detail:
                reason = f"Stack Exchange API error: {detail}"
            return self.unknown(profile_url=profile_url, reason=reason)
        normalized = self.normalize_username(username).lower()
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get("display_name", "")).lower() == normalized:
                return self.found(
                    profile_url=str(item.get("link") or profile_url),
                    reason="Stack Exchange API returned an exact display-name match.",
                    evidence=f"display_name={item.get('display_name')}",
                )
        if len(items) == 0:
            return self.not_found(reason="Stack Exchange API returned no matching user.")
        return self.unknown(
            profile_url=profile_url,
            reason="Stack Exchange API returned users but no exact display-name match.",
        )


class StackOverflowProvider(_StackExchangeSiteProvider):
    se_id = "stackoverflow"
    se_name = "Stack Overflow"
    se_host = "stackoverflow.com"
    se_site = "stackoverflow"


class HackerEarthProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="hackerearth",
            name="HackerEarth",
            category="development",
            site_url="https://www.hackerearth.com",
            profile_url_template="https://www.hackerearth.com/@{username}/",
            method=QueryMethod.STATUS_CODE,
        )


class GiteeProvider(StatusCodeProvider):
    # Gitee rejects non-browser User-Agents with HTTP 403 before routing.
    default_headers = {
        **StatusCodeProvider.default_headers,
        "User-Agent": _BROWSER_USER_AGENT,
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="gitee",
            name="Gitee",
            category="development",
            site_url="https://gitee.com",
            profile_url_template="https://gitee.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class AtCoderProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="atcoder",
            name="AtCoder",
            category="development",
            site_url="https://atcoder.jp",
            profile_url_template="https://atcoder.jp/users/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class MinecraftProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="minecraft",
            name="Minecraft (Mojang)",
            category="gaming",
            site_url="https://www.minecraft.net",
            profile_url_template="https://namemc.com/profile/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses Mojang's public profile API; the profile link points to NameMC.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://api.mojang.com/users/profiles/minecraft/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code in (204, 404):
            return self.not_found(reason=f"Mojang API returned HTTP {status_code}.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if data.get("id") or data.get("name"):
            return self.found(
                profile_url=profile_url,
                reason="Mojang API returned a game profile.",
                evidence=f"name={data.get('name')} id={data.get('id')}",
            )
        if data.get("errorMessage"):
            return self.not_found(reason="Mojang API reported no such profile.")
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Mojang response."
        )


class KitsuProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="kitsu",
            name="Kitsu",
            category="social",
            site_url="https://kitsu.app",
            profile_url_template="https://kitsu.app/users/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the Kitsu JSON:API user filter; requires an exact name match.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/vnd.api+json"
        return req.__class__(
            url=f"https://kitsu.io/api/edge/users?filter%5Bname%5D={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        items = data.get("data")
        if not isinstance(items, list):
            return self.unknown(profile_url=profile_url, reason="Unexpected Kitsu API response.")
        normalized = self.normalize_username(username).lower()
        for item in items:
            if not isinstance(item, dict):
                continue
            attributes = item.get("attributes")
            if not isinstance(attributes, dict):
                continue
            if str(attributes.get("name", "")).lower() == normalized:
                return self.found(
                    profile_url=profile_url,
                    reason="Kitsu API returned an exact name match.",
                    evidence=f"name={attributes.get('name')}",
                )
        if len(items) == 0:
            return self.not_found(reason="Kitsu API returned no matching user.")
        return self.not_found(reason="Kitsu API returned no exact name match.")


class MyAnimeListProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="myanimelist",
            name="MyAnimeList",
            category="social",
            site_url="https://myanimelist.net",
            profile_url_template="https://myanimelist.net/profile/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="May return 202 anti-bot challenges from some networks; those are reported as unknown.",
        )


class VimeoProvider(StatusCodeProvider):
    not_found_statuses = (404, 410)

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="vimeo",
            name="Vimeo",
            category="video",
            site_url="https://vimeo.com",
            profile_url_template="https://vimeo.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class YouTubeProvider(StatusCodeProvider):
    challenge_markers = StatusCodeProvider.challenge_markers + (
        "before you continue to youtube",
        "consent.youtube.com",
    )

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="youtube",
            name="YouTube",
            category="video",
            site_url="https://www.youtube.com",
            profile_url_template="https://www.youtube.com/@{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Checks public /@handle channel pages; consent walls are reported as unknown.",
        )


class DribbbleProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="dribbble",
            name="Dribbble",
            category="creative",
            site_url="https://dribbble.com",
            profile_url_template="https://dribbble.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class GiphyProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="giphy",
            name="Giphy",
            category="creative",
            site_url="https://giphy.com",
            profile_url_template="https://giphy.com/{username}",
            method=QueryMethod.BODY_MARKERS,
            notes="Missing handles redirect to Giphy's /explore/ search page.",
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        profile_url = self.profile_url(username)
        if status_code == 404:
            return self.not_found(reason="HTTP 404 response.")
        if status_code == 200:
            lower = body.lower()
            slug = self.normalize_username(username).lower()
            final = str(url).split("?", 1)[0].rstrip("/").lower()
            if (
                "/explore/" in final
                or "gifs - find &amp; share on giphy" in lower
                or ("gifs - find & share on giphy" in lower)
            ):
                return self.not_found(reason="Giphy redirects missing handles to the explore page.")
            if final == f"https://giphy.com/{slug}":
                return self.found(profile_url=profile_url, reason="Giphy profile page returned.")
            if "on giphy - be animated" in lower:
                return self.found(
                    profile_url=profile_url,
                    reason="Giphy profile title markers found.",
                    confidence=Confidence.MEDIUM,
                )
            return self.unknown(profile_url=profile_url, reason="Giphy response was ambiguous.")
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class AboutMeProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="aboutme",
            name="about.me",
            category="social",
            site_url="https://about.me",
            profile_url_template="https://about.me/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class CodecademyProvider(StatusCodeProvider):
    not_found_markers = ("profile not found",)

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="codecademy",
            name="Codecademy",
            category="education",
            site_url="https://www.codecademy.com",
            profile_url_template="https://www.codecademy.com/profiles/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class PatreonProvider(StatusCodeProvider):
    # Patreon pages embed "page not found" in client bundles; the title marker is specific.

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="patreon",
            name="Patreon",
            category="creative",
            site_url="https://www.patreon.com",
            profile_url_template="https://www.patreon.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class TryHackMeProvider(JsonProvider):
    # TryHackMe's WAF returns 429 for non-browser User-Agents.
    default_headers = {
        **JsonProvider.default_headers,
        "User-Agent": _BROWSER_USER_AGENT,
        "Accept": "application/json",
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="tryhackme",
            name="TryHackMe",
            category="security",
            site_url="https://tryhackme.com",
            profile_url_template="https://tryhackme.com/p/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public TryHackMe profile API; rate limits are reported as unknown.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://tryhackme.com/api/v2/public-profile?username={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="TryHackMe API returned 404.")
        if status_code == 429:
            return self.unknown(
                profile_url=profile_url, reason="TryHackMe rate-limited the profile lookup."
            )
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        message = data.get("message")
        if isinstance(message, str) and "profile not found" in message.lower():
            return self.not_found(reason="TryHackMe API reported no matching profile.")
        payload = data.get("data")
        if data.get("status") == "success" and isinstance(payload, dict):
            handle = str(payload.get("username") or "")
            if handle.lower() == self.normalize_username(username).lower():
                return self.found(
                    profile_url=profile_url,
                    reason="TryHackMe API returned a matching profile.",
                    evidence=f"username={handle}",
                )
            return self.unknown(
                profile_url=profile_url, reason="TryHackMe API returned a different username."
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify TryHackMe response."
        )


class CodeChefProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="codechef",
            name="CodeChef",
            category="development",
            site_url="https://www.codechef.com",
            profile_url_template="https://www.codechef.com/users/{username}",
            method=QueryMethod.BODY_MARKERS,
            notes="Detects the profile title; missing users redirect to the CodeChef homepage.",
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        profile_url = self.profile_url(username)
        if status_code == 404:
            return self.not_found(reason="HTTP 404 response.")
        if status_code == 200:
            lower = body.lower()
            if "codechef user profile" in lower:
                return self.found(
                    profile_url=profile_url,
                    reason="CodeChef profile title markers found.",
                    confidence=Confidence.MEDIUM,
                )
            if str(url).rstrip("/") == "https://www.codechef.com" or (
                "codechef - learn and practice coding with problems" in lower
            ):
                return self.not_found(
                    reason="CodeChef redirected to the homepage (user not found)."
                )
            return self.unknown(profile_url=profile_url, reason="CodeChef response was ambiguous.")
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class AniListProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="anilist",
            name="AniList",
            category="social",
            site_url="https://anilist.co",
            profile_url_template="https://anilist.co/user/{username}/",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses AniList's public GraphQL API.",
        )

    def build_request(self, username: str):
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        headers["Content-Type"] = "application/json"
        return req.__class__(
            url="https://graphql.anilist.co",
            method="POST",
            headers=headers,
            json_body={
                "query": _ANILIST_QUERY,
                "variables": {"name": self.normalize_username(username)},
            },
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="AniList GraphQL returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        errors = data.get("errors")
        if isinstance(errors, list):
            for error in errors:
                message = (
                    str(error.get("message", "")).lower()
                    if isinstance(error, dict)
                    else str(error).lower()
                )
                if "not found" in message:
                    return self.not_found(reason="AniList GraphQL reported user not found.")
        payload = data.get("data")
        user = payload.get("User") if isinstance(payload, dict) else None
        if isinstance(user, dict) and (user.get("id") or user.get("name")):
            return self.found(
                profile_url=profile_url,
                reason="AniList GraphQL returned a user.",
                evidence=f"id={user.get('id')} name={user.get('name')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify AniList response."
        )


class _DiscourseForumProvider(JsonProvider):
    """Public Discourse forum profile lookup via the `/u/<name>.json` endpoint."""

    forum_id: str
    forum_name: str
    forum_host: str
    forum_category: str = "development"

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self.forum_id,
            name=self.forum_name,
            category=self.forum_category,
            site_url=f"https://{self.forum_host}",
            profile_url_template=f"https://{self.forum_host}/u/{{username}}",
            method=QueryMethod.JSON_MARKERS,
            notes="Checks the forum's public Discourse profile JSON endpoint.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://{self.forum_host}/u/{safe}.json",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Discourse returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        user = data.get("user")
        if isinstance(user, dict) and user.get("username"):
            return self.found(
                profile_url=profile_url,
                reason="Discourse returned a user profile.",
                evidence=f"username={user.get('username')}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Discourse response."
        )


class RustUsersForumProvider(_DiscourseForumProvider):
    forum_id = "rust-forum"
    forum_name = "Rust Users Forum"
    forum_host = "users.rust-lang.org"
    forum_category = "development"


class OpenAIDevCommunityProvider(_DiscourseForumProvider):
    forum_id = "openai-community"
    forum_name = "OpenAI Developer Community"
    forum_host = "community.openai.com"
    forum_category = "tech"


class DiscourseMetaProvider(_DiscourseForumProvider):
    forum_id = "discourse-meta"
    forum_name = "Discourse Meta"
    forum_host = "meta.discourse.org"
    forum_category = "tech"


class PythonDiscourseProvider(_DiscourseForumProvider):
    forum_id = "python-discourse"
    forum_name = "Python Discourse"
    forum_host = "discuss.python.org"
    forum_category = "development"


class FastAIForumProvider(_DiscourseForumProvider):
    forum_id = "fastai-forum"
    forum_name = "fast.ai Forums"
    forum_host = "forums.fast.ai"
    forum_category = "data"


class PyTorchForumProvider(_DiscourseForumProvider):
    forum_id = "pytorch-forum"
    forum_name = "PyTorch Forums"
    forum_host = "discuss.pytorch.org"
    forum_category = "data"


class KotlinDiscussionsProvider(_DiscourseForumProvider):
    forum_id = "kotlin-discussions"
    forum_name = "Kotlin Discussions"
    forum_host = "discuss.kotlinlang.org"
    forum_category = "development"


class GrafanaCommunityProvider(_DiscourseForumProvider):
    forum_id = "grafana-community"
    forum_name = "Grafana Community"
    forum_host = "community.grafana.com"
    forum_category = "tech"


class INaturalistForumProvider(_DiscourseForumProvider):
    forum_id = "inaturalist-forum"
    forum_name = "iNaturalist Forum"
    forum_host = "forum.inaturalist.org"
    forum_category = "knowledge"


class ArduinoForumProvider(_DiscourseForumProvider):
    forum_id = "arduino-forum"
    forum_name = "Arduino Forum"
    forum_host = "forum.arduino.cc"
    forum_category = "tech"


class CursorForumProvider(_DiscourseForumProvider):
    forum_id = "cursor-forum"
    forum_name = "Cursor Forum"
    forum_host = "forum.cursor.com"
    forum_category = "development"


class CloudflareCommunityProvider(_DiscourseForumProvider):
    forum_id = "cloudflare-community"
    forum_name = "Cloudflare Community"
    forum_host = "community.cloudflare.com"
    forum_category = "tech"


class FedoraDiscussionProvider(_DiscourseForumProvider):
    forum_id = "fedora-discussion"
    forum_name = "Fedora Discussion"
    forum_host = "discussion.fedoraproject.org"
    forum_category = "tech"


class EndeavourOSForumProvider(_DiscourseForumProvider):
    forum_id = "endeavouros-forum"
    forum_name = "EndeavourOS Forum"
    forum_host = "forum.endeavouros.com"
    forum_category = "tech"


class BitwardenCommunityProvider(_DiscourseForumProvider):
    forum_id = "bitwarden-community"
    forum_name = "Bitwarden Community"
    forum_host = "community.bitwarden.com"
    forum_category = "security"


class SignalCommunityProvider(_DiscourseForumProvider):
    forum_id = "signal-community"
    forum_name = "Signal Community"
    forum_host = "community.signalusers.org"
    forum_category = "security"


class ElasticDiscussProvider(_DiscourseForumProvider):
    forum_id = "elastic-discuss"
    forum_name = "Elastic Discuss"
    forum_host = "discuss.elastic.co"
    forum_category = "tech"


class LetsEncryptCommunityProvider(_DiscourseForumProvider):
    forum_id = "letsencrypt-community"
    forum_name = "Let's Encrypt Community"
    forum_host = "community.letsencrypt.org"
    forum_category = "security"


class HuggingFaceForumProvider(_DiscourseForumProvider):
    forum_id = "huggingface-forum"
    forum_name = "Hugging Face Forum"
    forum_host = "discuss.huggingface.co"
    forum_category = "data"


class RasaForumProvider(_DiscourseForumProvider):
    forum_id = "rasa-forum"
    forum_name = "Rasa Forum"
    forum_host = "forum.rasa.com"
    forum_category = "data"


class WapplerCommunityProvider(_DiscourseForumProvider):
    forum_id = "wappler-community"
    forum_name = "Wappler Community"
    forum_host = "community.wappler.io"
    forum_category = "development"


class GarudaLinuxForumProvider(_DiscourseForumProvider):
    forum_id = "garuda-forum"
    forum_name = "Garuda Linux Forum"
    forum_host = "forum.garudalinux.org"
    forum_category = "tech"


class CachyOSForumProvider(_DiscourseForumProvider):
    forum_id = "cachyos-forum"
    forum_name = "CachyOS Forum"
    forum_host = "discuss.cachyos.org"
    forum_category = "tech"


class GitGudProvider(_GitLabInstanceProvider):
    instance_id = "gitgud"
    instance_name = "GitGud.io"
    instance_host = "gitgud.io"


class AlpineGitLabProvider(_GitLabInstanceProvider):
    instance_id = "alpine-gitlab"
    instance_name = "Alpine Linux GitLab"
    instance_host = "gitlab.alpinelinux.org"


class TorGitLabProvider(_GitLabInstanceProvider):
    instance_id = "tor-gitlab"
    instance_name = "Tor Project GitLab"
    instance_host = "gitlab.torproject.org"


class TailsGitLabProvider(_GitLabInstanceProvider):
    instance_id = "tails-gitlab"
    instance_name = "Tails GitLab"
    instance_host = "gitlab.tails.net"
    instance_category = "security"


class OpenCodeGitLabProvider(_GitLabInstanceProvider):
    instance_id = "opencode-gitlab"
    instance_name = "openCode GitLab"
    instance_host = "gitlab.opencode.de"


class InriaGitLabProvider(_GitLabInstanceProvider):
    instance_id = "inria-gitlab"
    instance_name = "Inria GitLab"
    instance_host = "gitlab.inria.fr"


class AboGitLabProvider(_GitLabInstanceProvider):
    instance_id = "abo-gitlab"
    instance_name = "Abo Akademi GitLab"
    instance_host = "gitlab.abo.fi"


class GwdgGitLabProvider(_GitLabInstanceProvider):
    instance_id = "gwdg-gitlab"
    instance_name = "GWDG GitLab"
    instance_host = "gitlab.gwdg.de"


class HeidelbergGitLabProvider(_GitLabInstanceProvider):
    instance_id = "heidelberg-gitlab"
    instance_name = "Heidelberg University GitLab"
    instance_host = "gitlab.ub.uni-heidelberg.de"


class SduGitLabProvider(_GitLabInstanceProvider):
    instance_id = "sdu-gitlab"
    instance_name = "University of Southern Denmark GitLab"
    instance_host = "gitlab.sdu.dk"


class AarhusGitLabProvider(_GitLabInstanceProvider):
    instance_id = "au-gitlab"
    instance_name = "Aarhus University GitLab"
    instance_host = "gitlab.au.dk"


class JyuGitLabProvider(_GitLabInstanceProvider):
    instance_id = "jyu-gitlab"
    instance_name = "University of Jyvaskyla GitLab"
    instance_host = "gitlab.jyu.fi"


class TuwienGitLabProvider(_GitLabInstanceProvider):
    instance_id = "tuwien-gitlab"
    instance_name = "TU Wien GitLab"
    instance_host = "gitlab.tuwien.ac.at"


class EpflGitLabProvider(_GitLabInstanceProvider):
    instance_id = "epfl-gitlab"
    instance_name = "EPFL GitLab"
    instance_host = "gitlab.epfl.ch"


class TelecomParisGitLabProvider(_GitLabInstanceProvider):
    instance_id = "telecom-paris-gitlab"
    instance_name = "Telecom Paris GitLab"
    instance_host = "gitlab.telecom-paris.fr"


class MpiSwsGitLabProvider(_GitLabInstanceProvider):
    instance_id = "mpi-sws-gitlab"
    instance_name = "MPI-SWS GitLab"
    instance_host = "gitlab.mpi-sws.org"


class LilleGitLabProvider(_GitLabInstanceProvider):
    instance_id = "lille-gitlab"
    instance_name = "University of Lille GitLab"
    instance_host = "gitlab.univ-lille.fr"


class NantesGitLabProvider(_GitLabInstanceProvider):
    instance_id = "nantes-gitlab"
    instance_name = "Nantes Universite GitLab"
    instance_host = "gitlab.univ-nantes.fr"


class UtcGitLabProvider(_GitLabInstanceProvider):
    instance_id = "utc-gitlab"
    instance_name = "UTC Compiegne GitLab"
    instance_host = "gitlab.utc.fr"


class TuBerlinGitLabProvider(_GitLabInstanceProvider):
    instance_id = "tu-berlin-gitlab"
    instance_name = "TU Berlin GitLab"
    instance_host = "git.tu-berlin.de"


class UniBonnGitLabProvider(_GitLabInstanceProvider):
    instance_id = "uni-bonn-gitlab"
    instance_name = "University of Bonn GitLab"
    instance_host = "gitlab.uni-bonn.de"


class KitGitLabProvider(_GitLabInstanceProvider):
    instance_id = "kit-gitlab"
    instance_name = "KIT GitLab"
    instance_host = "gitlab.kit.edu"


class AskUbuntuProvider(_StackExchangeSiteProvider):
    se_id = "askubuntu"
    se_name = "Ask Ubuntu"
    se_host = "askubuntu.com"
    se_site = "askubuntu"
    se_category = "tech"


class SuperUserProvider(_StackExchangeSiteProvider):
    se_id = "superuser"
    se_name = "Super User"
    se_host = "superuser.com"
    se_site = "superuser"
    se_category = "tech"


class UnixStackExchangeProvider(_StackExchangeSiteProvider):
    se_id = "unix-stackexchange"
    se_name = "Unix & Linux Stack Exchange"
    se_host = "unix.stackexchange.com"
    se_site = "unix"
    se_category = "tech"


class _PeerTubeInstanceProvider(JsonProvider):
    """PeerTube instance account lookup via the public `/api/v1/accounts/` API."""

    pt_id: str
    pt_name: str
    pt_host: str
    pt_category: str = "video"

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self.pt_id,
            name=self.pt_name,
            category=self.pt_category,
            site_url=f"https://{self.pt_host}",
            profile_url_template=f"https://{self.pt_host}/accounts/{{username}}",
            method=QueryMethod.JSON_MARKERS,
            notes="Checks this PeerTube instance's public account API only.",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://{self.pt_host}/api/v1/accounts/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="PeerTube API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        if data.get("name") or data.get("id"):
            name = data.get("name") or data.get("displayName") or self.normalize_username(username)
            return self.found(
                profile_url=profile_url,
                reason="PeerTube API returned an account.",
                evidence=f"name={name}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify PeerTube response."
        )


class TilvidsProvider(_PeerTubeInstanceProvider):
    pt_id = "tilvids"
    pt_name = "Tilvids (PeerTube)"
    pt_host = "tilvids.com"


class BlenderPeerTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-blender"
    pt_name = "Blender PeerTube"
    pt_host = "video.blender.org"


class PeerTubeUnoProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-uno"
    pt_name = "PeerTube.uno"
    pt_host = "peertube.uno"


class DiodeZoneProvider(_PeerTubeInstanceProvider):
    pt_id = "diode-zone"
    pt_name = "Diode Zone"
    pt_host = "diode.zone"


class TchncsTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "tchncs-tube"
    pt_name = "tchncs tube"
    pt_host = "tube.tchncs.de"


class PeerTubePartyProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-party"
    pt_name = "PeerTube.party"
    pt_host = "peertube.party"


class PeerTubeTvProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-tv"
    pt_name = "PeerTube.tv"
    pt_host = "peertube.tv"


class PeerTubeCpyProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-cpy"
    pt_name = "PeerTube.cpy.re"
    pt_host = "peertube.cpy.re"


class AceDeecInspeBretagneFrProvider(_PeerTubeInstanceProvider):
    pt_id = "ace-deec-inspe-bretagne-fr"
    pt_name = "ace-deec.inspe-bretagne.fr (PeerTube)"
    pt_host = "ace-deec.inspe-bretagne.fr"


class AipiVideoProvider(_PeerTubeInstanceProvider):
    pt_id = "aipi-video"
    pt_name = "aipi.video (PeerTube)"
    pt_host = "aipi.video"


class AitvHuloSiteProvider(_PeerTubeInstanceProvider):
    pt_id = "aitv-hulo-site"
    pt_name = "aitv.hulo.site (PeerTube)"
    pt_host = "aitv.hulo.site"


class AnarchyTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "anarchy-tube"
    pt_name = "anarchy.tube (PeerTube)"
    pt_host = "anarchy.tube"


class AperiTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "aperi-tube"
    pt_name = "aperi.tube (PeerTube)"
    pt_host = "aperi.tube"


class AstrotubeUfeObspmFrProvider(_PeerTubeInstanceProvider):
    pt_id = "astrotube-ufe-obspm-fr"
    pt_name = "astrotube-ufe.obspm.fr (PeerTube)"
    pt_host = "astrotube-ufe.obspm.fr"


class AstrotubeObspmFrProvider(_PeerTubeInstanceProvider):
    pt_id = "astrotube-obspm-fr"
    pt_name = "astrotube.obspm.fr (PeerTube)"
    pt_host = "astrotube.obspm.fr"


class BlurtMediaProvider(_PeerTubeInstanceProvider):
    pt_id = "blurt-media"
    pt_name = "blurt.media (PeerTube)"
    pt_host = "blurt.media"


class CanardTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "canard-tube"
    pt_name = "canard.tube (PeerTube)"
    pt_host = "canard.tube"


class CaseyandbrosWalkerIdProvider(_PeerTubeInstanceProvider):
    pt_id = "caseyandbros-walker-id"
    pt_name = "caseyandbros.walker.id (PeerTube)"
    pt_host = "caseyandbros.walker.id"


class CecPtubeMpuEduMoProvider(_PeerTubeInstanceProvider):
    pt_id = "cec-ptube-mpu-edu-mo"
    pt_name = "cec-ptube.mpu.edu.mo (PeerTube)"
    pt_host = "cec-ptube.mpu.edu.mo"


class ClasseIroUmontrealCaProvider(_PeerTubeInstanceProvider):
    pt_id = "classe-iro-umontreal-ca"
    pt_name = "classe.iro.umontreal.ca (PeerTube)"
    pt_host = "classe.iro.umontreal.ca"


class CreemoseducacioninclusivaUmaEsProvider(_PeerTubeInstanceProvider):
    pt_id = "creemoseducacioninclusiva-uma-es"
    pt_name = "creemoseducacioninclusiva.uma.es (PeerTube)"
    pt_host = "creemoseducacioninclusiva.uma.es"


class DanglyPartsProvider(_PeerTubeInstanceProvider):
    pt_id = "dangly-parts"
    pt_name = "dangly.parts (PeerTube)"
    pt_host = "dangly.parts"


class DilerTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "diler-tube"
    pt_name = "diler.tube (PeerTube)"
    pt_host = "diler.tube"


class DjtvEsProvider(_PeerTubeInstanceProvider):
    pt_id = "djtv-es"
    pt_name = "djtv.es (PeerTube)"
    pt_host = "djtv.es"


class EspertuboEuProvider(_PeerTubeInstanceProvider):
    pt_id = "espertubo-eu"
    pt_name = "espertubo.eu (PeerTube)"
    pt_host = "espertubo.eu"


class FedimovieComProvider(_PeerTubeInstanceProvider):
    pt_id = "fedimovie-com"
    pt_name = "fedimovie.com (PeerTube)"
    pt_host = "fedimovie.com"


class FlipboardVideoProvider(_PeerTubeInstanceProvider):
    pt_id = "flipboard-video"
    pt_name = "flipboard.video (PeerTube)"
    pt_host = "flipboard.video"


class FrancetubeInfojournalFrProvider(_PeerTubeInstanceProvider):
    pt_id = "francetube-infojournal-fr"
    pt_name = "francetube.infojournal.fr (PeerTube)"
    pt_host = "francetube.infojournal.fr"


class GarrTvProvider(_PeerTubeInstanceProvider):
    pt_id = "garr-tv"
    pt_name = "garr.tv (PeerTube)"
    pt_host = "garr.tv"


class GreatviewVideoProvider(_PeerTubeInstanceProvider):
    pt_id = "greatview-video"
    pt_name = "greatview.video (PeerTube)"
    pt_host = "greatview.video"


class GrypstubeUniGreifswaldDeProvider(_PeerTubeInstanceProvider):
    pt_id = "grypstube-uni-greifswald-de"
    pt_name = "grypstube.uni-greifswald.de (PeerTube)"
    pt_host = "grypstube.uni-greifswald.de"


class HiveTubeF5HtwBerlinDeProvider(_PeerTubeInstanceProvider):
    pt_id = "hive-tube-f5-htw-berlin-de"
    pt_name = "hive-tube.f5.htw-berlin.de (PeerTube)"
    pt_host = "hive-tube.f5.htw-berlin.de"


class HyperrealTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "hyperreal-tube"
    pt_name = "hyperreal.tube (PeerTube)"
    pt_host = "hyperreal.tube"


class IbbwstreamSchuleBwDeProvider(_PeerTubeInstanceProvider):
    pt_id = "ibbwstream-schule-bw-de"
    pt_name = "ibbwstream.schule-bw.de (PeerTube)"
    pt_host = "ibbwstream.schule-bw.de"


class IndymotionFrProvider(_PeerTubeInstanceProvider):
    pt_id = "indymotion-fr"
    pt_name = "indymotion.fr (PeerTube)"
    pt_host = "indymotion.fr"


class ItvplusIiensNetProvider(_PeerTubeInstanceProvider):
    pt_id = "itvplus-iiens-net"
    pt_name = "itvplus.iiens.net (PeerTube)"
    pt_host = "itvplus.iiens.net"


class KPop22x22RuProvider(_PeerTubeInstanceProvider):
    pt_id = "k-pop-22x22-ru"
    pt_name = "k-pop.22x22.ru (PeerTube)"
    pt_host = "k-pop.22x22.ru"


class KadrasLiveProvider(_PeerTubeInstanceProvider):
    pt_id = "kadras-live"
    pt_name = "kadras.live (PeerTube)"
    pt_host = "kadras.live"


class LiveZawiyaOneProvider(_PeerTubeInstanceProvider):
    pt_id = "live-zawiya-one"
    pt_name = "live.zawiya.one (PeerTube)"
    pt_host = "live.zawiya.one"


class LokalmedialDeProvider(_PeerTubeInstanceProvider):
    pt_id = "lokalmedial-de"
    pt_name = "lokalmedial.de (PeerTube)"
    pt_host = "lokalmedial.de"


class MediaInteriorEduUyProvider(_PeerTubeInstanceProvider):
    pt_id = "media-interior-edu-uy"
    pt_name = "media.interior.edu.uy (PeerTube)"
    pt_host = "media.interior.edu.uy"


class MediaMwitAcThProvider(_PeerTubeInstanceProvider):
    pt_id = "media-mwit-ac-th"
    pt_name = "media.mwit.ac.th (PeerTube)"
    pt_host = "media.mwit.ac.th"


class MediaRepeatIsProvider(_PeerTubeInstanceProvider):
    pt_id = "media-repeat-is"
    pt_name = "media.repeat.is (PeerTube)"
    pt_host = "media.repeat.is"


class MediasDebrouillonetOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "medias-debrouillonet-org"
    pt_name = "medias.debrouillonet.org (PeerTube)"
    pt_host = "medias.debrouillonet.org"


class MerciLaPoliceFrProvider(_PeerTubeInstanceProvider):
    pt_id = "merci-la-police-fr"
    pt_name = "merci-la-police.fr (PeerTube)"
    pt_host = "merci-la-police.fr"


class MeyonComYeProvider(_PeerTubeInstanceProvider):
    pt_id = "meyon-com-ye"
    pt_name = "meyon.com.ye (PeerTube)"
    pt_host = "meyon.com.ye"


class MinecraftvideosNetProvider(_PeerTubeInstanceProvider):
    pt_id = "minecraftvideos-net"
    pt_name = "minecraftvideos.net (PeerTube)"
    pt_host = "minecraftvideos.net"


class OpenmediaEdunovaItProvider(_PeerTubeInstanceProvider):
    pt_id = "openmedia-edunova-it"
    pt_name = "openmedia.edunova.it (PeerTube)"
    pt_host = "openmedia.edunova.it"


class OutcastAmProvider(_PeerTubeInstanceProvider):
    pt_id = "outcast-am"
    pt_name = "outcast.am (PeerTube)"
    pt_host = "outcast.am"


class PartnersEqtubeOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "partners-eqtube-org"
    pt_name = "partners.eqtube.org (PeerTube)"
    pt_host = "partners.eqtube.org"


class PbvideoRuProvider(_PeerTubeInstanceProvider):
    pt_id = "pbvideo-ru"
    pt_name = "pbvideo.ru (PeerTube)"
    pt_host = "pbvideo.ru"


class PeerAdaltaSocialProvider(_PeerTubeInstanceProvider):
    pt_id = "peer-adalta-social"
    pt_name = "peer.adalta.social (PeerTube)"
    pt_host = "peer.adalta.social"


class PeerMadiatorCloudProvider(_PeerTubeInstanceProvider):
    pt_id = "peer-madiator-cloud"
    pt_name = "peer.madiator.cloud (PeerTube)"
    pt_host = "peer.madiator.cloud"


class PeertubeCasuallyCatProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-casually-cat"
    pt_name = "peertube.casually.cat (PeerTube)"
    pt_host = "peertube.casually.cat"


class PeertubeCommunecterOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-communecter-org"
    pt_name = "peertube.communecter.org (PeerTube)"
    pt_host = "peertube.communecter.org"


class PeertubeDebianSocialProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-debian-social"
    pt_name = "peertube.debian.social (PeerTube)"
    pt_host = "peertube.debian.social"


class PeertubeDoronichiComProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-doronichi-com"
    pt_name = "peertube.doronichi.com (PeerTube)"
    pt_host = "peertube.doronichi.com"


class PeertubeEqverSeProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-eqver-se"
    pt_name = "peertube.eqver.se (PeerTube)"
    pt_host = "peertube.eqver.se"


class PeertubeEthiboxFrProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-ethibox-fr"
    pt_name = "peertube.ethibox.fr (PeerTube)"
    pt_host = "peertube.ethibox.fr"


class PeertubeEuropeanPiratesEuProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-european-pirates-eu"
    pt_name = "peertube.european-pirates.eu (PeerTube)"
    pt_host = "peertube.european-pirates.eu"


class PeertubeEusProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-eus"
    pt_name = "peertube.eus (PeerTube)"
    pt_host = "peertube.eus"


class PeertubeGegewebEuProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-gegeweb-eu"
    pt_name = "peertube.gegeweb.eu (PeerTube)"
    pt_host = "peertube.gegeweb.eu"


class PeertubeGraafschapcollegeNlProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-graafschapcollege-nl"
    pt_name = "peertube.graafschapcollege.nl (PeerTube)"
    pt_host = "peertube.graafschapcollege.nl"


class PeertubeGsugambitComProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-gsugambit-com"
    pt_name = "peertube.gsugambit.com (PeerTube)"
    pt_host = "peertube.gsugambit.com"


class PeertubeGymnasiumDitzingenDeProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-gymnasium-ditzingen-de"
    pt_name = "peertube.gymnasium-ditzingen.de (PeerTube)"
    pt_host = "peertube.gymnasium-ditzingen.de"


class PeertubeKatholischSocialProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-katholisch-social"
    pt_name = "peertube.katholisch.social (PeerTube)"
    pt_host = "peertube.katholisch.social"


class PeertubeLaasFrProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-laas-fr"
    pt_name = "peertube.laas.fr (PeerTube)"
    pt_host = "peertube.laas.fr"


class PeertubeLacambreBeProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-lacambre-be"
    pt_name = "peertube.lacambre.be (PeerTube)"
    pt_host = "peertube.lacambre.be"


class PeertubeLeCemComProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-le-cem-com"
    pt_name = "peertube.le-cem.com (PeerTube)"
    pt_host = "peertube.le-cem.com"


class PeertubeLibreticFrProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-libretic-fr"
    pt_name = "peertube.libretic.fr (PeerTube)"
    pt_host = "peertube.libretic.fr"


class PeertubeLivespottingComProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-livespotting-com"
    pt_name = "peertube.livespotting.com (PeerTube)"
    pt_host = "peertube.livespotting.com"


class PeertubeLuantiRuProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-luanti-ru"
    pt_name = "peertube.luanti.ru (PeerTube)"
    pt_host = "peertube.luanti.ru"


class PeertubeLyclpgIterevaPfProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-lyclpg-itereva-pf"
    pt_name = "peertube.lyclpg.itereva.pf (PeerTube)"
    pt_host = "peertube.lyclpg.itereva.pf"


class PeertubeMdgHamburgDeProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-mdg-hamburg-de"
    pt_name = "peertube.mdg-hamburg.de (PeerTube)"
    pt_host = "peertube.mdg-hamburg.de"


class PeertubeMeditationstepsOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-meditationsteps-org"
    pt_name = "peertube.meditationsteps.org (PeerTube)"
    pt_host = "peertube.meditationsteps.org"


class PeertubeMpuEduMoProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-mpu-edu-mo"
    pt_name = "peertube.mpu.edu.mo (PeerTube)"
    pt_host = "peertube.mpu.edu.mo"


class PeertubeNomagicUkProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-nomagic-uk"
    pt_name = "peertube.nomagic.uk (PeerTube)"
    pt_host = "peertube.nomagic.uk"


class PeertubePlataformessOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-plataformess-org"
    pt_name = "peertube.plataformess.org (PeerTube)"
    pt_host = "peertube.plataformess.org"


class PeertubePnpdeSocialProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-pnpde-social"
    pt_name = "peertube.pnpde.social (PeerTube)"
    pt_host = "peertube.pnpde.social"


class PeertubeR2EnstFrProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-r2-enst-fr"
    pt_name = "peertube.r2.enst.fr (PeerTube)"
    pt_host = "peertube.r2.enst.fr"


class PeertubeResearchinstituteAtProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-researchinstitute-at"
    pt_name = "peertube.researchinstitute.at (PeerTube)"
    pt_host = "peertube.researchinstitute.at"


class PeertubeRezelNetProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-rezel-net"
    pt_name = "peertube.rezel.net (PeerTube)"
    pt_host = "peertube.rezel.net"


class PeertubeS2sVideoProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-s2s-video"
    pt_name = "peertube.s2s.video (PeerTube)"
    pt_host = "peertube.s2s.video"


class PeertubeSctPfProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-sct-pf"
    pt_name = "peertube.sct.pf (PeerTube)"
    pt_host = "peertube.sct.pf"


class PeertubeSlatOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-slat-org"
    pt_name = "peertube.slat.org (PeerTube)"
    pt_host = "peertube.slat.org"


class PeertubeTechProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-tech"
    pt_name = "peertube.tech (PeerTube)"
    pt_host = "peertube.tech"


class PeertubeTiennotNetProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-tiennot-net"
    pt_name = "peertube.tiennot.net (PeerTube)"
    pt_host = "peertube.tiennot.net"


class PeertubeTinksicComProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-tinksic-com"
    pt_name = "peertube.tinksic.com (PeerTube)"
    pt_host = "peertube.tinksic.com"


class PeertubeTnProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-tn"
    pt_name = "peertube.tn (PeerTube)"
    pt_host = "peertube.tn"


class PeertubeVideoformesComProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-videoformes-com"
    pt_name = "peertube.videoformes.com (PeerTube)"
    pt_host = "peertube.videoformes.com"


class PeertubeWeKeysFrProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-we-keys-fr"
    pt_name = "peertube.we-keys.fr (PeerTube)"
    pt_host = "peertube.we-keys.fr"


class PeertubeWirenboardComProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-wirenboard-com"
    pt_name = "peertube.wirenboard.com (PeerTube)"
    pt_host = "peertube.wirenboard.com"


class PeertubeWvsSchuleProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube-wvs-schule"
    pt_name = "peertube.wvs.schule (PeerTube)"
    pt_host = "peertube.wvs.schule"


class Peertube2AssomptionBzhProvider(_PeerTubeInstanceProvider):
    pt_id = "peertube2-assomption-bzh"
    pt_name = "peertube2.assomption.bzh (PeerTube)"
    pt_host = "peertube2.assomption.bzh"


class PeervideoRuProvider(_PeerTubeInstanceProvider):
    pt_id = "peervideo-ru"
    pt_name = "peervideo.ru (PeerTube)"
    pt_host = "peervideo.ru"


class PhijkchuComProvider(_PeerTubeInstanceProvider):
    pt_id = "phijkchu-com"
    pt_name = "phijkchu.com (PeerTube)"
    pt_host = "phijkchu.com"


class PhpcTvProvider(_PeerTubeInstanceProvider):
    pt_id = "phpc-tv"
    pt_name = "phpc.tv (PeerTube)"
    pt_host = "phpc.tv"


class PlayCotvOrgBrProvider(_PeerTubeInstanceProvider):
    pt_id = "play-cotv-org-br"
    pt_name = "play.cotv.org.br (PeerTube)"
    pt_host = "play.cotv.org.br"


class PlayKrytaAppProvider(_PeerTubeInstanceProvider):
    pt_id = "play-kryta-app"
    pt_name = "play.kryta.app (PeerTube)"
    pt_host = "play.kryta.app"


class PlayerOjamajoMoeProvider(_PeerTubeInstanceProvider):
    pt_id = "player-ojamajo-moe"
    pt_name = "player.ojamajo.moe (PeerTube)"
    pt_host = "player.ojamajo.moe"


class PortalDigilabNfaCzProvider(_PeerTubeInstanceProvider):
    pt_id = "portal-digilab-nfa-cz"
    pt_name = "portal.digilab.nfa.cz (PeerTube)"
    pt_host = "portal.digilab.nfa.cz"


class PrunedepruneFrProvider(_PeerTubeInstanceProvider):
    pt_id = "prunedeprune-fr"
    pt_name = "prunedeprune.fr (PeerTube)"
    pt_host = "prunedeprune.fr"


class PtIlyamikcoderComProvider(_PeerTubeInstanceProvider):
    pt_id = "pt-ilyamikcoder-com"
    pt_name = "pt.ilyamikcoder.com (PeerTube)"
    pt_host = "pt.ilyamikcoder.com"


class Pt01LehrerfortbildungBwDeProvider(_PeerTubeInstanceProvider):
    pt_id = "pt01-lehrerfortbildung-bw-de"
    pt_name = "pt01.lehrerfortbildung-bw.de (PeerTube)"
    pt_host = "pt01.lehrerfortbildung-bw.de"


class RitatubeRitacollegeBeProvider(_PeerTubeInstanceProvider):
    pt_id = "ritatube-ritacollege-be"
    pt_name = "ritatube.ritacollege.be (PeerTube)"
    pt_host = "ritatube.ritacollege.be"


class SekaPonaLaProvider(_PeerTubeInstanceProvider):
    pt_id = "seka-pona-la"
    pt_name = "seka.pona.la (PeerTube)"
    pt_host = "seka.pona.la"


class ShareTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "share-tube"
    pt_name = "share.tube (PeerTube)"
    pt_host = "share.tube"


class SkeptikonFrProvider(_PeerTubeInstanceProvider):
    pt_id = "skeptikon-fr"
    pt_name = "skeptikon.fr (PeerTube)"
    pt_host = "skeptikon.fr"


class SkilltechTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "skilltech-tube"
    pt_name = "skilltech.tube (PeerTube)"
    pt_host = "skilltech.tube"


class SpookTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "spook-tube"
    pt_name = "spook.tube (PeerTube)"
    pt_host = "spook.tube"


class StreamIndieagoraComProvider(_PeerTubeInstanceProvider):
    pt_id = "stream-indieagora-com"
    pt_name = "stream.indieagora.com (PeerTube)"
    pt_host = "stream.indieagora.com"


class StreamLiteraToolsProvider(_PeerTubeInstanceProvider):
    pt_id = "stream-litera-tools"
    pt_name = "stream.litera.tools (PeerTube)"
    pt_host = "stream.litera.tools"


class StreamUdkBerlinDeProvider(_PeerTubeInstanceProvider):
    pt_id = "stream-udk-berlin-de"
    pt_name = "stream.udk-berlin.de (PeerTube)"
    pt_host = "stream.udk-berlin.de"


class ToobnixOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "toobnix-org"
    pt_name = "toobnix.org (PeerTube)"
    pt_host = "toobnix.org"


class TrailersDdigestComProvider(_PeerTubeInstanceProvider):
    pt_id = "trailers-ddigest-com"
    pt_name = "trailers.ddigest.com (PeerTube)"
    pt_host = "trailers.ddigest.com"


class TubeActionEducativeAppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-action-educative-apps-education-fr"
    pt_name = "tube-action-educative.apps.education.fr (PeerTube)"
    pt_host = "tube-action-educative.apps.education.fr"


class TubeArtsLettresSciencesHumainesAppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-arts-lettres-sciences-humaines-apps-education-fr"
    pt_name = "tube-arts-lettres-sciences-humaines.apps.education.fr (PeerTube)"
    pt_host = "tube-arts-lettres-sciences-humaines.apps.education.fr"


class TubeCycle2AppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-cycle-2-apps-education-fr"
    pt_name = "tube-cycle-2.apps.education.fr (PeerTube)"
    pt_host = "tube-cycle-2.apps.education.fr"


class TubeCycle3AppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-cycle-3-apps-education-fr"
    pt_name = "tube-cycle-3.apps.education.fr (PeerTube)"
    pt_host = "tube-cycle-3.apps.education.fr"


class TubeEducationPhysiqueEtSportiveAppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-education-physique-et-sportive-apps-education-fr"
    pt_name = "tube-education-physique-et-sportive.apps.education.fr (PeerTube)"
    pt_host = "tube-education-physique-et-sportive.apps.education.fr"


class TubeEnseignementProfessionnelAppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-enseignement-professionnel-apps-education-fr"
    pt_name = "tube-enseignement-professionnel.apps.education.fr (PeerTube)"
    pt_host = "tube-enseignement-professionnel.apps.education.fr"


class TubeInstitutionnelAppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-institutionnel-apps-education-fr"
    pt_name = "tube-institutionnel.apps.education.fr (PeerTube)"
    pt_host = "tube-institutionnel.apps.education.fr"


class TubeLanguesVivantesAppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-langues-vivantes-apps-education-fr"
    pt_name = "tube-langues-vivantes.apps.education.fr (PeerTube)"
    pt_host = "tube-langues-vivantes.apps.education.fr"


class TubeMaternelleAppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-maternelle-apps-education-fr"
    pt_name = "tube-maternelle.apps.education.fr (PeerTube)"
    pt_host = "tube-maternelle.apps.education.fr"


class TubeNumeriqueEducatifAppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-numerique-educatif-apps-education-fr"
    pt_name = "tube-numerique-educatif.apps.education.fr (PeerTube)"
    pt_host = "tube-numerique-educatif.apps.education.fr"


class TubeSciencesTechnologiesAppsEducationFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-sciences-technologies-apps-education-fr"
    pt_name = "tube-sciences-technologies.apps.education.fr (PeerTube)"
    pt_host = "tube-sciences-technologies.apps.education.fr"


class TubeAsmuRuProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-asmu-ru"
    pt_name = "tube.asmu.ru (PeerTube)"
    pt_host = "tube.asmu.ru"


class TubeAzbykaRuProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-azbyka-ru"
    pt_name = "tube.azbyka.ru (PeerTube)"
    pt_host = "tube.azbyka.ru"


class TubeBluebenNetProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-blueben-net"
    pt_name = "tube.blueben.net (PeerTube)"
    pt_host = "tube.blueben.net"


class TubeCalculateSocialProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-calculate-social"
    pt_name = "tube.calculate.social (PeerTube)"
    pt_host = "tube.calculate.social"


class TubeCchgeuRuProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-cchgeu-ru"
    pt_name = "tube.cchgeu.ru (PeerTube)"
    pt_host = "tube.cchgeu.ru"


class TubeContactsplusLiveProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-contactsplus-live"
    pt_name = "tube.contactsplus.live (PeerTube)"
    pt_host = "tube.contactsplus.live"


class TubeDistrilabFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-distrilab-fr"
    pt_name = "tube.distrilab.fr (PeerTube)"
    pt_host = "tube.distrilab.fr"


class TubeExtinctionrebellionFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-extinctionrebellion-fr"
    pt_name = "tube.extinctionrebellion.fr (PeerTube)"
    pt_host = "tube.extinctionrebellion.fr"


class TubeFoiHrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-foi-hr"
    pt_name = "tube.foi.hr (PeerTube)"
    pt_host = "tube.foi.hr"


class TubeFutureticFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-futuretic-fr"
    pt_name = "tube.futuretic.fr (PeerTube)"
    pt_host = "tube.futuretic.fr"


class TubeGrinHuProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-grin-hu"
    pt_name = "tube.grin.hu (PeerTube)"
    pt_host = "tube.grin.hu"


class TubeInteriorEduUyProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-interior-edu-uy"
    pt_name = "tube.interior.edu.uy (PeerTube)"
    pt_host = "tube.interior.edu.uy"


class TubeKhBerlinDeProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-kh-berlin-de"
    pt_name = "tube.kh-berlin.de (PeerTube)"
    pt_host = "tube.kh-berlin.de"


class TubeKherNlProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-kher-nl"
    pt_name = "tube.kher.nl (PeerTube)"
    pt_host = "tube.kher.nl"


class TubeMgppuRuProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-mgppu-ru"
    pt_name = "tube.mgppu.ru (PeerTube)"
    pt_host = "tube.mgppu.ru"


class TubeMoncollegeValdoiseFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-moncollege-valdoise-fr"
    pt_name = "tube.moncollege-valdoise.fr (PeerTube)"
    pt_host = "tube.moncollege-valdoise.fr"


class TubeNumeriqueGouvFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-numerique-gouv-fr"
    pt_name = "tube.numerique.gouv.fr (PeerTube)"
    pt_host = "tube.numerique.gouv.fr"


class TubePicasoftNetProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-picasoft-net"
    pt_name = "tube.picasoft.net (PeerTube)"
    pt_host = "tube.picasoft.net"


class TubePustuleOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-pustule-org"
    pt_name = "tube.pustule.org (PeerTube)"
    pt_host = "tube.pustule.org"


class TubeRebellionGlobalProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-rebellion-global"
    pt_name = "tube.rebellion.global (PeerTube)"
    pt_host = "tube.rebellion.global"


class TubeReseauCanopeFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-reseau-canope-fr"
    pt_name = "tube.reseau-canope.fr (PeerTube)"
    pt_host = "tube.reseau-canope.fr"


class TubeRhythmsOfResistanceOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-rhythms-of-resistance-org"
    pt_name = "tube.rhythms-of-resistance.org (PeerTube)"
    pt_host = "tube.rhythms-of-resistance.org"


class TubeRsiCnrItProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-rsi-cnr-it"
    pt_name = "tube.rsi.cnr.it (PeerTube)"
    pt_host = "tube.rsi.cnr.it"


class TubeSafegrowEuProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-safegrow-eu"
    pt_name = "tube.safegrow.eu (PeerTube)"
    pt_host = "tube.safegrow.eu"


class TubeSysterserverNetProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-systerserver-net"
    pt_name = "tube.systerserver.net (PeerTube)"
    pt_host = "tube.systerserver.net"


class TubeVirtuellePhAtProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-virtuelle-ph-at"
    pt_name = "tube.virtuelle-ph.at (PeerTube)"
    pt_host = "tube.virtuelle-ph.at"


class TubeWebcontactDeProvider(_PeerTubeInstanceProvider):
    pt_id = "tube-webcontact-de"
    pt_name = "tube.webcontact.de (PeerTube)"
    pt_host = "tube.webcontact.de"


class TubeduOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "tubedu-org"
    pt_name = "tubedu.org (PeerTube)"
    pt_host = "tubedu.org"


class TubocatodicoBidaImProvider(_PeerTubeInstanceProvider):
    pt_id = "tubocatodico-bida-im"
    pt_name = "tubocatodico.bida.im (PeerTube)"
    pt_host = "tubocatodico.bida.im"


class TubulusOpenlatinOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "tubulus-openlatin-org"
    pt_name = "tubulus.openlatin.org (PeerTube)"
    pt_host = "tubulus.openlatin.org"


class TutosVideoAtd16FrProvider(_PeerTubeInstanceProvider):
    pt_id = "tutos-video-atd16-fr"
    pt_name = "tutos-video.atd16.fr (PeerTube)"
    pt_host = "tutos-video.atd16.fr"


class TvLumbungSpaceProvider(_PeerTubeInstanceProvider):
    pt_id = "tv-lumbung-space"
    pt_name = "tv.lumbung.space (PeerTube)"
    pt_host = "tv.lumbung.space"


class TvNizikaTvProvider(_PeerTubeInstanceProvider):
    pt_id = "tv-nizika-tv"
    pt_name = "tv.nizika.tv (PeerTube)"
    pt_host = "tv.nizika.tv"


class TvPiratiCzProvider(_PeerTubeInstanceProvider):
    pt_id = "tv-pirati-cz"
    pt_name = "tv.pirati.cz (PeerTube)"
    pt_host = "tv.pirati.cz"


class TvTerrapretaOrgBrProvider(_PeerTubeInstanceProvider):
    pt_id = "tv-terrapreta-org-br"
    pt_name = "tv.terrapreta.org.br (PeerTube)"
    pt_host = "tv.terrapreta.org.br"


class TvUnderscoReProvider(_PeerTubeInstanceProvider):
    pt_id = "tv-undersco-re"
    pt_name = "tv.undersco.re (PeerTube)"
    pt_host = "tv.undersco.re"


class TvUrsalNlProvider(_PeerTubeInstanceProvider):
    pt_id = "tv-ursal-nl"
    pt_name = "tv.ursal.nl (PeerTube)"
    pt_host = "tv.ursal.nl"


class TvculturavivaOrgBrProvider(_PeerTubeInstanceProvider):
    pt_id = "tvculturaviva-org-br"
    pt_name = "tvculturaviva.org.br (PeerTube)"
    pt_host = "tvculturaviva.org.br"


class Tvn7flixFrProvider(_PeerTubeInstanceProvider):
    pt_id = "tvn7flix-fr"
    pt_name = "tvn7flix.fr (PeerTube)"
    pt_host = "tvn7flix.fr"


class U2beOvhProvider(_PeerTubeInstanceProvider):
    pt_id = "u2be-ovh"
    pt_name = "u2be.ovh (PeerTube)"
    pt_host = "u2be.ovh"


class UfasofilmebiNetProvider(_PeerTubeInstanceProvider):
    pt_id = "ufasofilmebi-net"
    pt_name = "ufasofilmebi.net (PeerTube)"
    pt_host = "ufasofilmebi.net"


class UrbanistsVideoProvider(_PeerTubeInstanceProvider):
    pt_id = "urbanists-video"
    pt_name = "urbanists.video (PeerTube)"
    pt_host = "urbanists.video"


class VarisTvProvider(_PeerTubeInstanceProvider):
    pt_id = "varis-tv"
    pt_name = "varis.tv (PeerTube)"
    pt_host = "varis.tv"


class Video383SuProvider(_PeerTubeInstanceProvider):
    pt_id = "video-383-su"
    pt_name = "video.383.su (PeerTube)"
    pt_host = "video.383.su"


class VideoAltertekOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "video-altertek-org"
    pt_name = "video.altertek.org (PeerTube)"
    pt_host = "video.altertek.org"


class VideoAntopieOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "video-antopie-org"
    pt_name = "video.antopie.org (PeerTube)"
    pt_host = "video.antopie.org"


class VideoAudiovisuelParticipatifOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "video-audiovisuel-participatif-org"
    pt_name = "video.audiovisuel-participatif.org (PeerTube)"
    pt_host = "video.audiovisuel-participatif.org"


class VideoBilecikEduTrProvider(_PeerTubeInstanceProvider):
    pt_id = "video-bilecik-edu-tr"
    pt_name = "video.bilecik.edu.tr (PeerTube)"
    pt_host = "video.bilecik.edu.tr"


class VideoComuneTrentoItProvider(_PeerTubeInstanceProvider):
    pt_id = "video-comune-trento-it"
    pt_name = "video.comune.trento.it (PeerTube)"
    pt_host = "video.comune.trento.it"


class VideoCoopProvider(_PeerTubeInstanceProvider):
    pt_id = "video-coop"
    pt_name = "video.coop (PeerTube)"
    pt_host = "video.coop"


class VideoDavdufNetProvider(_PeerTubeInstanceProvider):
    pt_id = "video-davduf-net"
    pt_name = "video.davduf.net (PeerTube)"
    pt_host = "video.davduf.net"


class VideoDigisprongBeProvider(_PeerTubeInstanceProvider):
    pt_id = "video-digisprong-be"
    pt_name = "video.digisprong.be (PeerTube)"
    pt_host = "video.digisprong.be"


class VideoDresdenNetworkProvider(_PeerTubeInstanceProvider):
    pt_id = "video-dresden-network"
    pt_name = "video.dresden.network (PeerTube)"
    pt_host = "video.dresden.network"


class VideoEduNlProvider(_PeerTubeInstanceProvider):
    pt_id = "video-edu-nl"
    pt_name = "video.edu.nl (PeerTube)"
    pt_host = "video.edu.nl"


class VideoElfhostedComProvider(_PeerTubeInstanceProvider):
    pt_id = "video-elfhosted-com"
    pt_name = "video.elfhosted.com (PeerTube)"
    pt_host = "video.elfhosted.com"


class VideoHardlimitComProvider(_PeerTubeInstanceProvider):
    pt_id = "video-hardlimit-com"
    pt_name = "video.hardlimit.com (PeerTube)"
    pt_host = "video.hardlimit.com"


class VideoHoouDeProvider(_PeerTubeInstanceProvider):
    pt_id = "video-hoou-de"
    pt_name = "video.hoou.de (PeerTube)"
    pt_host = "video.hoou.de"


class VideoIgemOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "video-igem-org"
    pt_name = "video.igem.org (PeerTube)"
    pt_host = "video.igem.org"


class VideoLernLinkProvider(_PeerTubeInstanceProvider):
    pt_id = "video-lern-link"
    pt_name = "video.lern.link (PeerTube)"
    pt_host = "video.lern.link"


class VideoLernadoBaseRuProvider(_PeerTubeInstanceProvider):
    pt_id = "video-lernado-base-ru"
    pt_name = "video.lernado-base.ru (PeerTube)"
    pt_host = "video.lernado-base.ru"


class VideoLibertaVipProvider(_PeerTubeInstanceProvider):
    pt_id = "video-liberta-vip"
    pt_name = "video.liberta.vip (PeerTube)"
    pt_host = "video.liberta.vip"


class VideoMacverOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "video-macver-org"
    pt_name = "video.macver.org (PeerTube)"
    pt_host = "video.macver.org"


class VideoMarcorennmausDeProvider(_PeerTubeInstanceProvider):
    pt_id = "video-marcorennmaus-de"
    pt_name = "video.marcorennmaus.de (PeerTube)"
    pt_host = "video.marcorennmaus.de"


class VideoMpeiRuProvider(_PeerTubeInstanceProvider):
    pt_id = "video-mpei-ru"
    pt_name = "video.mpei.ru (PeerTube)"
    pt_host = "video.mpei.ru"


class VideoNaProstemSiProvider(_PeerTubeInstanceProvider):
    pt_id = "video-na-prostem-si"
    pt_name = "video.na-prostem.si (PeerTube)"
    pt_host = "video.na-prostem.si"


class VideoOcsNuProvider(_PeerTubeInstanceProvider):
    pt_id = "video-ocs-nu"
    pt_name = "video.ocs.nu (PeerTube)"
    pt_host = "video.ocs.nu"


class VideoOlos311OrgProvider(_PeerTubeInstanceProvider):
    pt_id = "video-olos311-org"
    pt_name = "video.olos311.org (PeerTube)"
    pt_host = "video.olos311.org"


class VideoOsgeoOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "video-osgeo-org"
    pt_name = "video.osgeo.org (PeerTube)"
    pt_host = "video.osgeo.org"


class VideoPavelEnglishRuProvider(_PeerTubeInstanceProvider):
    pt_id = "video-pavel-english-ru"
    pt_name = "video.pavel-english.ru (PeerTube)"
    pt_host = "video.pavel-english.ru"


class VideoPcfFrProvider(_PeerTubeInstanceProvider):
    pt_id = "video-pcf-fr"
    pt_name = "video.pcf.fr (PeerTube)"
    pt_host = "video.pcf.fr"


class VideoQlubSocialProvider(_PeerTubeInstanceProvider):
    pt_id = "video-qlub-social"
    pt_name = "video.qlub.social (PeerTube)"
    pt_host = "video.qlub.social"


class VideoRhizomeOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "video-rhizome-org"
    pt_name = "video.rhizome.org (PeerTube)"
    pt_host = "video.rhizome.org"


class VideoRijnijsselNlProvider(_PeerTubeInstanceProvider):
    pt_id = "video-rijnijssel-nl"
    pt_name = "video.rijnijssel.nl (PeerTube)"
    pt_host = "video.rijnijssel.nl"


class VideoRsEinrichDeProvider(_PeerTubeInstanceProvider):
    pt_id = "video-rs-einrich-de"
    pt_name = "video.rs-einrich.de (PeerTube)"
    pt_host = "video.rs-einrich.de"


class VideoStrathspeyOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "video-strathspey-org"
    pt_name = "video.strathspey.org (PeerTube)"
    pt_host = "video.strathspey.org"


class VideoStwstAtProvider(_PeerTubeInstanceProvider):
    pt_id = "video-stwst-at"
    pt_name = "video.stwst.at (PeerTube)"
    pt_host = "video.stwst.at"


class VideoTelemillevachesNetProvider(_PeerTubeInstanceProvider):
    pt_id = "video-telemillevaches-net"
    pt_name = "video.telemillevaches.net (PeerTube)"
    pt_host = "video.telemillevaches.net"


class VideoUnigeItProvider(_PeerTubeInstanceProvider):
    pt_id = "video-unige-it"
    pt_name = "video.unige.it (PeerTube)"
    pt_host = "video.unige.it"


class VideoValmeIoProvider(_PeerTubeInstanceProvider):
    pt_id = "video-valme-io"
    pt_name = "video.valme.io (PeerTube)"
    pt_host = "video.valme.io"


class VideosLibrEsProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-libr-es"
    pt_name = "videos-libr.es (PeerTube)"
    pt_host = "videos-libr.es"


class VideosColetivosOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-coletivos-org"
    pt_name = "videos.coletivos.org (PeerTube)"
    pt_host = "videos.coletivos.org"


class VideosDomainepublicNetProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-domainepublic-net"
    pt_name = "videos.domainepublic.net (PeerTube)"
    pt_host = "videos.domainepublic.net"


class VideosErgBeProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-erg-be"
    pt_name = "videos.erg.be (PeerTube)"
    pt_host = "videos.erg.be"


class VideosEvoludataComProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-evoludata-com"
    pt_name = "videos.evoludata.com (PeerTube)"
    pt_host = "videos.evoludata.com"


class VideosFsciInProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-fsci-in"
    pt_name = "videos.fsci.in (PeerTube)"
    pt_host = "videos.fsci.in"


class VideosGlobenetOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-globenet-org"
    pt_name = "videos.globenet.org (PeerTube)"
    pt_host = "videos.globenet.org"


class VideosIutOrsayFrProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-iut-orsay-fr"
    pt_name = "videos.iut-orsay.fr (PeerTube)"
    pt_host = "videos.iut-orsay.fr"


class VideosLivewyreOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-livewyre-org"
    pt_name = "videos.livewyre.org (PeerTube)"
    pt_host = "videos.livewyre.org"


class VideosMaitregeekEuProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-maitregeek-eu"
    pt_name = "videos.maitregeek.eu (PeerTube)"
    pt_host = "videos.maitregeek.eu"


class VideosMgnosvOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-mgnosv-org"
    pt_name = "videos.mgnosv.org (PeerTube)"
    pt_host = "videos.mgnosv.org"


class VideosRightsNinjaProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-rights-ninja"
    pt_name = "videos.rights.ninja (PeerTube)"
    pt_host = "videos.rights.ninja"


class VideosScanlinesXyzProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-scanlines-xyz"
    pt_name = "videos.scanlines.xyz (PeerTube)"
    pt_host = "videos.scanlines.xyz"


class VideosYeswikiNetProvider(_PeerTubeInstanceProvider):
    pt_id = "videos-yeswiki-net"
    pt_name = "videos.yeswiki.net (PeerTube)"
    pt_host = "videos.yeswiki.net"


class VideothequeUnessFrProvider(_PeerTubeInstanceProvider):
    pt_id = "videotheque-uness-fr"
    pt_name = "videotheque.uness.fr (PeerTube)"
    pt_host = "videotheque.uness.fr"


class VidsStaryPcPlProvider(_PeerTubeInstanceProvider):
    pt_id = "vids-stary-pc-pl"
    pt_name = "vids.stary.pc.pl (PeerTube)"
    pt_host = "vids.stary.pc.pl"


class VstationHsuEduHkProvider(_PeerTubeInstanceProvider):
    pt_id = "vstation-hsu-edu-hk"
    pt_name = "vstation.hsu.edu.hk (PeerTube)"
    pt_host = "vstation.hsu.edu.hk"


class VulgarisationInformatiqueFrProvider(_PeerTubeInstanceProvider):
    pt_id = "vulgarisation-informatique-fr"
    pt_name = "vulgarisation-informatique.fr (PeerTube)"
    pt_host = "vulgarisation-informatique.fr"


class WatchTacticaltechOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "watch-tacticaltech-org"
    pt_name = "watch.tacticaltech.org (PeerTube)"
    pt_host = "watch.tacticaltech.org"


class WiwiVideoProvider(_PeerTubeInstanceProvider):
    pt_id = "wiwi-video"
    pt_name = "wiwi.video (PeerTube)"
    pt_host = "wiwi.video"


class WorldofvidsComProvider(_PeerTubeInstanceProvider):
    pt_id = "worldofvids-com"
    pt_name = "worldofvids.com (PeerTube)"
    pt_host = "worldofvids.com"


class WwwNovatubeNetProvider(_PeerTubeInstanceProvider):
    pt_id = "novatube-net"
    pt_name = "www.novatube.net (PeerTube)"
    pt_host = "www.novatube.net"


class WwwPonyTubeProvider(_PeerTubeInstanceProvider):
    pt_id = "pony-tube"
    pt_name = "www.pony.tube (PeerTube)"
    pt_host = "www.pony.tube"


class WwwYinyOrgProvider(_PeerTubeInstanceProvider):
    pt_id = "yiny-org"
    pt_name = "www.yiny.org (PeerTube)"
    pt_host = "www.yiny.org"


class ZenskyPjComProvider(_PeerTubeInstanceProvider):
    pt_id = "zensky-pj-com"
    pt_name = "zensky-pj.com (PeerTube)"
    pt_host = "zensky-pj.com"


class _LemmyInstanceProvider(JsonProvider):
    """Lemmy instance lookup via the public `/api/v3/user?username=` endpoint."""

    lemmy_id: str
    lemmy_name: str
    lemmy_host: str
    lemmy_category: str = "social"

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self.lemmy_id,
            name=self.lemmy_name,
            category=self.lemmy_category,
            site_url=f"https://{self.lemmy_host}",
            profile_url_template=f"https://{self.lemmy_host}/u/{{username}}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the instance's public Lemmy API (exact username match).",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://{self.lemmy_host}/api/v3/user?username={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, str) and "couldnt_find_person" in error.lower():
            # Lemmy instances answer a missing user with 400 on some versions
            # (lemmy.ml) and 404 on others; both carry the same error payload.
            return self.not_found(reason="Lemmy API reported no matching user.")
        if status_code == 404:
            return self.not_found(reason="Lemmy API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        person_view = data.get("person_view")
        person = person_view.get("person") if isinstance(person_view, dict) else data.get("person")
        if isinstance(person, dict) and (person.get("id") or person.get("name")):
            name = str(person.get("name") or "")
            if name.lower() == self.normalize_username(username).lower():
                return self.found(
                    profile_url=profile_url,
                    reason="Lemmy API returned a matching user.",
                    evidence=f"name={name}",
                )
            return self.unknown(
                profile_url=profile_url, reason="Lemmy API returned a different username."
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Lemmy response."
        )


class LemmyWorldProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-world"
    lemmy_name = "Lemmy World"
    lemmy_host = "lemmy.world"


class LemmyMlProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-ml"
    lemmy_name = "Lemmy.ml"
    lemmy_host = "lemmy.ml"


class ProgrammingDevProvider(_LemmyInstanceProvider):
    lemmy_id = "programming-dev"
    lemmy_name = "Programming.dev"
    lemmy_host = "programming.dev"
    lemmy_category = "development"


class FedditProvider(_LemmyInstanceProvider):
    lemmy_id = "feddit-org"
    lemmy_name = "feddit.org"
    lemmy_host = "feddit.org"


class HexbearProvider(_LemmyInstanceProvider):
    lemmy_id = "hexbear"
    lemmy_name = "Hexbear"
    lemmy_host = "hexbear.net"


class TildesProvider(StatusCodeProvider):
    not_found_statuses = (404, 410)

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="tildes",
            name="Tildes",
            category="social",
            site_url="https://tildes.net",
            profile_url_template="https://tildes.net/user/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Checks public Tildes user pages.",
        )


class NeocitiesProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="neocities",
            name="Neocities",
            category="blogging",
            site_url="https://neocities.org",
            profile_url_template="https://neocities.org/site/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class KattisProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="kattis",
            name="Kattis",
            category="development",
            site_url="https://open.kattis.com",
            profile_url_template="https://open.kattis.com/users/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class FigmaProvider(StatusCodeProvider):
    # Figma rejects non-browser User-Agents with HTTP 403 before routing.
    default_headers = {
        **StatusCodeProvider.default_headers,
        "User-Agent": _BROWSER_USER_AGENT,
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="figma",
            name="Figma",
            category="creative",
            site_url="https://www.figma.com",
            profile_url_template="https://www.figma.com/@{username}",
            method=QueryMethod.STATUS_CODE,
        )


class StackBlitzProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="stackblitz",
            name="StackBlitz",
            category="development",
            site_url="https://stackblitz.com",
            profile_url_template="https://stackblitz.com/@{username}",
            method=QueryMethod.STATUS_CODE,
        )


class StoryGraphProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="storygraph",
            name="The StoryGraph",
            category="social",
            site_url="https://app.thestorygraph.com",
            profile_url_template="https://app.thestorygraph.com/profile/{username}",
            method=QueryMethod.BODY_MARKERS,
            notes="Distinguishes profile pages from the Not Found page title.",
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        profile_url = self.profile_url(username)
        if status_code in (404, 410):
            return self.not_found(reason=f"HTTP {status_code} response.")
        if status_code == 200:
            lower = body.lower()
            if (
                "<title>not found | the storygraph" in lower
                or "not found | the storygraph</title>" in lower
            ):
                return self.not_found(reason="The StoryGraph returned its Not Found profile page.")
            slug = self.normalize_username(username).lower()
            if f"{slug} | the storygraph" in lower:
                return self.found(
                    profile_url=profile_url,
                    reason="The StoryGraph profile page title matches the username.",
                    confidence=Confidence.MEDIUM,
                )
            return self.unknown(
                profile_url=profile_url,
                reason="The StoryGraph response was ambiguous.",
            )
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class AudiusProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="audius",
            name="Audius",
            category="creative",
            site_url="https://audius.co",
            profile_url_template="https://audius.co/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the Audius public discovery API (handle lookup).",
        )

    def build_request(self, username: str):
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://discoveryprovider.audius.co/v1/users/handle/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Audius API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        user = data.get("data")
        if isinstance(user, dict):
            handle = str(user.get("handle") or "")
            if handle.lower() == self.normalize_username(username).lower():
                return self.found(
                    profile_url=profile_url,
                    reason="Audius API returned a matching handle.",
                    evidence=f"handle={handle}",
                )
            return self.unknown(
                profile_url=profile_url, reason="Audius API returned a different handle."
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Audius response."
        )


class HackerRankProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="hackerrank",
            name="HackerRank",
            category="development",
            site_url="https://www.hackerrank.com",
            profile_url_template="https://www.hackerrank.com/profile/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public HackerRank profile REST endpoint.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://www.hackerrank.com/rest/contests/master/hackers/{safe}/profile",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="HackerRank API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        model = data.get("model")
        if isinstance(model, dict) and model.get("username"):
            handle = str(model.get("username"))
            if handle.lower() == self.normalize_username(username).lower():
                return self.found(
                    profile_url=profile_url,
                    reason="HackerRank API returned a matching profile.",
                    evidence=f"username={handle}",
                )
            return self.unknown(
                profile_url=profile_url, reason="HackerRank API returned a different username."
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify HackerRank response."
        )


class ExercismProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="exercism",
            name="Exercism",
            category="development",
            site_url="https://exercism.org",
            profile_url_template="https://exercism.org/profiles/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public Exercism users API.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://exercism.org/api/v2/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Exercism API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        handle = data.get("handle")
        if handle:
            handle = str(handle)
            if handle.lower() == self.normalize_username(username).lower():
                return self.found(
                    profile_url=profile_url,
                    reason="Exercism API returned a matching handle.",
                    evidence=f"handle={handle}",
                )
            return self.unknown(
                profile_url=profile_url, reason="Exercism API returned a different handle."
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Exercism response."
        )


class KickProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="kick",
            name="Kick",
            category="video",
            site_url="https://kick.com",
            profile_url_template="https://kick.com/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public Kick channel API.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://kick.com/api/v2/channels/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Kick API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        slug = data.get("slug")
        if slug:
            slug = str(slug)
            if slug.lower() == self.normalize_username(username).lower():
                return self.found(
                    profile_url=profile_url,
                    reason="Kick API returned a matching channel.",
                    evidence=f"slug={slug}",
                )
            return self.unknown(
                profile_url=profile_url, reason="Kick API returned a different channel."
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Kick response."
        )


class MixcloudProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="mixcloud",
            name="Mixcloud",
            category="creative",
            site_url="https://www.mixcloud.com",
            profile_url_template="https://www.mixcloud.com/{username}/",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public Mixcloud user API.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://api.mixcloud.com/{safe}/",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Mixcloud API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        handle = data.get("username")
        if handle:
            handle = str(handle)
            if handle.lower() == self.normalize_username(username).lower():
                return self.found(
                    profile_url=profile_url,
                    reason="Mixcloud API returned a matching user.",
                    evidence=f"username={handle}",
                )
            return self.unknown(
                profile_url=profile_url, reason="Mixcloud API returned a different username."
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Mixcloud response."
        )


class GravatarProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="gravatar",
            name="Gravatar",
            category="social",
            site_url="https://gravatar.com",
            profile_url_template="https://gravatar.com/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the legacy Gravatar username JSON endpoint.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://en.gravatar.com/{safe}.json",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Gravatar returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        entries = data.get("entry")
        if isinstance(entries, list):
            if not entries:
                return self.not_found(reason="Gravatar returned no profile entries.")
            first = entries[0] if isinstance(entries[0], dict) else {}
            handle = str(first.get("preferredUsername") or username)
            return self.found(
                profile_url=profile_url,
                reason="Gravatar returned a profile entry.",
                evidence=f"preferredUsername={handle}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Could not confidently classify Gravatar response."
        )


class WriteAsProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="writeas",
            name="Write.as",
            category="blogging",
            site_url="https://write.as",
            profile_url_template="https://write.as/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Checks public Write.as blog pages.",
        )


class LinktreeProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="linktree",
            name="Linktree",
            category="social",
            site_url="https://linktr.ee",
            profile_url_template="https://linktr.ee/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Checks public Linktree profile pages.",
        )


class ObservableHQProvider(StatusCodeProvider):
    not_found_markers = ("page not found | observable",)

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="observablehq",
            name="Observable",
            category="data",
            site_url="https://observablehq.com",
            profile_url_template="https://observablehq.com/@{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Distinguishes Observable profiles from the Page not found title.",
        )


class TwitchProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="twitch",
            name="Twitch",
            category="video",
            site_url="https://www.twitch.tv",
            profile_url_template="https://www.twitch.tv/{username}",
            method=QueryMethod.BODY_MARKERS,
            notes="Reads the channel page title: existing channels end in ' - Twitch'.",
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        profile_url = self.profile_url(username)
        if status_code in (404, 410):
            return self.not_found(reason=f"HTTP {status_code} response.")
        if status_code == 200:
            match = re.search(
                r"<title[^>]*>(.*?)</title>", body[:100_000], re.IGNORECASE | re.DOTALL
            )
            if match is None:
                return self.unknown(profile_url=profile_url, reason="Twitch response had no title.")
            title = " ".join(match.group(1).split()).lower()
            if title == "twitch" or "page not found" in title:
                return self.not_found(reason="Twitch returned its generic or missing channel page.")
            if title.endswith(" - twitch"):
                return self.found(
                    profile_url=profile_url,
                    reason="Twitch channel page title matched.",
                    evidence=f"title={match.group(1).strip()[:80]}",
                )
            return self.unknown(
                profile_url=profile_url, reason="Could not confidently classify Twitch page title."
            )
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )


class HomeAssistantCommunityProvider(_DiscourseForumProvider):
    forum_id = "home-assistant-community"
    forum_name = "Home Assistant Community"
    forum_host = "community.home-assistant.io"
    forum_category = "tech"


class ObsidianForumProvider(_DiscourseForumProvider):
    forum_id = "obsidian-forum"
    forum_name = "Obsidian Forum"
    forum_host = "forum.obsidian.md"
    forum_category = "tech"


class DgraphDiscussProvider(_DiscourseForumProvider):
    forum_id = "dgraph-discuss"
    forum_name = "Dgraph Discuss"
    forum_host = "discuss.dgraph.io"
    forum_category = "development"


class TailscaleForumProvider(_DiscourseForumProvider):
    forum_id = "tailscale-forum"
    forum_name = "Tailscale Forum"
    forum_host = "forum.tailscale.com"
    forum_category = "tech"


class KiCadForumProvider(_DiscourseForumProvider):
    forum_id = "kicad-forum"
    forum_name = "KiCad Forum"
    forum_host = "forum.kicad.info"
    forum_category = "tech"


class BlenderArtistsProvider(_DiscourseForumProvider):
    forum_id = "blenderartists"
    forum_name = "Blender Artists"
    forum_host = "blenderartists.org"
    forum_category = "creative"


class GodotForumProvider(_DiscourseForumProvider):
    forum_id = "godot-forum"
    forum_name = "Godot Forum"
    forum_host = "forum.godotengine.org"
    forum_category = "development"


class UnityDiscussionsProvider(_DiscourseForumProvider):
    forum_id = "unity-discussions"
    forum_name = "Unity Discussions"
    forum_host = "discussions.unity.com"
    forum_category = "development"


class FlyCommunityProvider(_DiscourseForumProvider):
    forum_id = "fly-community"
    forum_name = "Fly.io Community"
    forum_host = "community.fly.io"
    forum_category = "tech"


class NixOSDiscourseProvider(_DiscourseForumProvider):
    forum_id = "nixos-discourse"
    forum_name = "NixOS Discourse"
    forum_host = "discourse.nixos.org"
    forum_category = "tech"


class LLVMDiscourseProvider(_DiscourseForumProvider):
    forum_id = "llvm-discourse"
    forum_name = "LLVM Discourse"
    forum_host = "discourse.llvm.org"
    forum_category = "development"


class JuliaLangDiscourseProvider(_DiscourseForumProvider):
    forum_id = "julialang-discourse"
    forum_name = "JuliaLang Discourse"
    forum_host = "discourse.julialang.org"
    forum_category = "development"


class RailsForumProvider(_DiscourseForumProvider):
    forum_id = "rubyonrails-forum"
    forum_name = "Ruby on Rails Forum"
    forum_host = "discuss.rubyonrails.org"
    forum_category = "development"


class ElmDiscourseProvider(_DiscourseForumProvider):
    forum_id = "elm-discourse"
    forum_name = "Elm Discourse"
    forum_host = "discourse.elm-lang.org"
    forum_category = "development"


class PostmanCommunityProvider(_DiscourseForumProvider):
    forum_id = "postman-community"
    forum_name = "Postman Community"
    forum_host = "community.postman.com"
    forum_category = "development"


class KritaArtistsProvider(_DiscourseForumProvider):
    forum_id = "krita-artists"
    forum_name = "Krita Artists"
    forum_host = "krita-artists.org"
    forum_category = "creative"


class SecurityStackExchangeProvider(_StackExchangeSiteProvider):
    se_id = "security-stackexchange"
    se_name = "Information Security Stack Exchange"
    se_host = "security.stackexchange.com"
    se_site = "security"
    se_category = "security"


class ServerFaultProvider(_StackExchangeSiteProvider):
    se_id = "serverfault"
    se_name = "Server Fault"
    se_host = "serverfault.com"
    se_site = "serverfault"
    se_category = "tech"


class AskDifferentProvider(_StackExchangeSiteProvider):
    se_id = "askdifferent"
    se_name = "Ask Different"
    se_host = "apple.stackexchange.com"
    se_site = "askdifferent"
    se_category = "tech"


class MathStackExchangeProvider(_StackExchangeSiteProvider):
    se_id = "math-stackexchange"
    se_name = "Mathematics Stack Exchange"
    se_host = "math.stackexchange.com"
    se_site = "math"
    se_category = "education"


class GamingStackExchangeProvider(_StackExchangeSiteProvider):
    se_id = "gaming-stackexchange"
    se_name = "Arqade (Gaming Stack Exchange)"
    se_host = "gaming.stackexchange.com"
    se_site = "gaming"
    se_category = "gaming"


class LemmyDbzer0Provider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-dbzer0"
    lemmy_name = "Lemmy.dbzer0.com"
    lemmy_host = "lemmy.dbzer0.com"


class ShItJustWorksProvider(_LemmyInstanceProvider):
    lemmy_id = "sh-itjust-works"
    lemmy_name = "sh.itjust.works"
    lemmy_host = "sh.itjust.works"


class LemmyCaProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-ca"
    lemmy_name = "Lemmy.ca"
    lemmy_host = "lemmy.ca"


class BeehawProvider(_LemmyInstanceProvider):
    lemmy_id = "beehaw"
    lemmy_name = "Beehaw"
    lemmy_host = "beehaw.org"


class LemmyGradProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmygrad"
    lemmy_name = "Lemmygrad"
    lemmy_host = "lemmygrad.ml"


class LemmySdfProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-sdf"
    lemmy_name = "SDF Lemmy"
    lemmy_host = "lemmy.sdf.org"


class TchncsLemmyProvider(_LemmyInstanceProvider):
    lemmy_id = "tchncs-lemmy"
    lemmy_name = "tchncs Lemmy"
    lemmy_host = "discuss.tchncs.de"
    lemmy_category = "tech"


class LemmyCafeProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-cafe"
    lemmy_name = "Lemmy Cafe"
    lemmy_host = "lemmy.cafe"


class LemmyTodayProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-today"
    lemmy_name = "Lemmy Today"
    lemmy_host = "lemmy.today"


class FedditItProvider(_LemmyInstanceProvider):
    lemmy_id = "feddit-it"
    lemmy_name = "Feddit.it"
    lemmy_host = "feddit.it"


class FedditNlProvider(_LemmyInstanceProvider):
    lemmy_id = "feddit-nl"
    lemmy_name = "Feddit.nl"
    lemmy_host = "feddit.nl"


class LemmyZipProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-zip"
    lemmy_name = "Lemmy.zip"
    lemmy_host = "lemmy.zip"


class LemmyPtProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-pt"
    lemmy_name = "Lemmy.pt"
    lemmy_host = "lemmy.pt"


class LemmyBlahajProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-blahaj"
    lemmy_name = "Lemmy Blahaj Zone"
    lemmy_host = "lemmy.blahaj.zone"


class SopuliProvider(_LemmyInstanceProvider):
    lemmy_id = "sopuli"
    lemmy_name = "Sopuli"
    lemmy_host = "sopuli.xyz"


class MidwestSocialProvider(_LemmyInstanceProvider):
    lemmy_id = "midwest-social"
    lemmy_name = "Midwest Social"
    lemmy_host = "midwest.social"


class FedditUkProvider(_LemmyInstanceProvider):
    lemmy_id = "feddit-uk"
    lemmy_name = "Feddit UK"
    lemmy_host = "feddit.uk"


class LiteratureCafeProvider(_LemmyInstanceProvider):
    lemmy_id = "literature-cafe"
    lemmy_name = "Literature.Cafe"
    lemmy_host = "literature.cafe"
    lemmy_category = "knowledge"


class InfosecPubProvider(_LemmyInstanceProvider):
    lemmy_id = "infosec-pub"
    lemmy_name = "Infosec.Pub"
    lemmy_host = "infosec.pub"
    lemmy_category = "security"


class DiscussOnlineProvider(_LemmyInstanceProvider):
    lemmy_id = "discuss-online"
    lemmy_name = "Discuss Online"
    lemmy_host = "discuss.online"


class PawbSocialProvider(_LemmyInstanceProvider):
    lemmy_id = "pawb-social"
    lemmy_name = "Pawb.Social"
    lemmy_host = "pawb.social"


class LemmyEusProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-eus"
    lemmy_name = "Lemmy.eus"
    lemmy_host = "lemmy.eus"


class LemmyNzProvider(_LemmyInstanceProvider):
    lemmy_id = "lemmy-nz"
    lemmy_name = "Lemmy.nz"
    lemmy_host = "lemmy.nz"


class FedditClProvider(_LemmyInstanceProvider):
    lemmy_id = "feddit-cl"
    lemmy_name = "Feddit.cl"
    lemmy_host = "feddit.cl"


class SlrpnkProvider(_LemmyInstanceProvider):
    lemmy_id = "slrpnk"
    lemmy_name = "SLRPNK"
    lemmy_host = "slrpnk.net"


class InventKdeGitLabProvider(_GitLabInstanceProvider):
    instance_id = "invent-kde"
    instance_name = "KDE Invent GitLab"
    instance_host = "invent.kde.org"


class FramagitProvider(_GitLabInstanceProvider):
    instance_id = "framagit"
    instance_name = "Framagit"
    instance_host = "framagit.org"


class SalsaDebianGitLabProvider(_GitLabInstanceProvider):
    instance_id = "salsa-debian"
    instance_name = "Debian Salsa GitLab"
    instance_host = "salsa.debian.org"


class QiitaProvider(JsonProvider):
    default_headers = {
        **JsonProvider.default_headers,
        "User-Agent": _BROWSER_USER_AGENT,
        "Accept": "application/json",
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="qiita",
            name="Qiita",
            category="development",
            site_url="https://qiita.com",
            profile_url_template="https://qiita.com/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public Qiita users API (exact id match).",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://qiita.com/api/v2/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Qiita API returned 404.")
        if status_code == 429:
            return self.unknown(
                profile_url=profile_url, reason="Qiita rate-limited the profile lookup."
            )
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        handle = str(data.get("id") or "")
        if handle.lower() == self.normalize_username(username).lower():
            return self.found(
                profile_url=profile_url,
                reason="Qiita API returned a matching user.",
                evidence=f"id={handle}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Qiita API returned a different user or no id."
        )


class ZennProvider(JsonProvider):
    default_headers = {
        **JsonProvider.default_headers,
        "User-Agent": _BROWSER_USER_AGENT,
        "Accept": "application/json",
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="zenn",
            name="Zenn",
            category="blogging",
            site_url="https://zenn.dev",
            profile_url_template="https://zenn.dev/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public Zenn users API (exact username match).",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://zenn.dev/api/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="Zenn API returned 404.")
        if status_code == 429:
            return self.unknown(
                profile_url=profile_url, reason="Zenn rate-limited the profile lookup."
            )
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        user = data.get("user")
        handle = str(user.get("username") or "") if isinstance(user, dict) else ""
        if handle.lower() == self.normalize_username(username).lower():
            return self.found(
                profile_url=profile_url,
                reason="Zenn API returned a matching user.",
                evidence=f"username={handle}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Zenn API returned a different user or no username."
        )


class NoteProvider(JsonProvider):
    default_headers = {
        **JsonProvider.default_headers,
        "User-Agent": _BROWSER_USER_AGENT,
        "Accept": "application/json",
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="note",
            name="note",
            category="blogging",
            site_url="https://note.com",
            profile_url_template="https://note.com/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the public note.com creators API (exact urlname match).",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://note.com/api/v2/creators/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="note.com API returned 404.")
        if status_code == 429:
            return self.unknown(
                profile_url=profile_url, reason="note.com rate-limited the profile lookup."
            )
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        payload = data.get("data")
        handle = str(payload.get("urlname") or "") if isinstance(payload, dict) else ""
        if handle.lower() == self.normalize_username(username).lower():
            return self.found(
                profile_url=profile_url,
                reason="note.com API returned a matching creator.",
                evidence=f"urlname={handle}",
            )
        return self.unknown(
            profile_url=profile_url,
            reason="note.com API returned a different creator or no urlname.",
        )


class RoadmapShProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="roadmapsh",
            name="roadmap.sh",
            category="development",
            site_url="https://roadmap.sh",
            profile_url_template="https://roadmap.sh/u/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Checks public roadmap.sh user profiles.",
        )


class TapasProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="tapas",
            name="Tapas",
            category="creative",
            site_url="https://tapas.io",
            profile_url_template="https://tapas.io/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class FlipboardProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="flipboard",
            name="Flipboard",
            category="news",
            site_url="https://flipboard.com",
            profile_url_template="https://flipboard.com/@{username}",
            method=QueryMethod.STATUS_CODE,
        )


class WakeletProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="wakelet",
            name="Wakelet",
            category="social",
            site_url="https://wakelet.com",
            profile_url_template="https://wakelet.com/@{username}",
            method=QueryMethod.STATUS_CODE,
        )


class GabProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="gab",
            name="Gab",
            category="social",
            site_url="https://gab.com",
            profile_url_template="https://gab.com/{username}",
            method=QueryMethod.STATUS_CODE,
        )


class _MisskeyInstanceProvider(JsonProvider):
    """Misskey instance lookup via the public POST `/api/users/show` endpoint."""

    instance_id: str
    instance_name: str
    instance_host: str
    instance_category: str = "social"

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self.instance_id,
            name=self.instance_name,
            category=self.instance_category,
            site_url=f"https://{self.instance_host}",
            profile_url_template=f"https://{self.instance_host}/@{{username}}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the instance's public Misskey API (exact username match).",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        headers = dict(self.default_headers)
        headers["Accept"] = "application/json"
        headers["Content-Type"] = "application/json"
        return ProbeRequest(
            url=f"https://{self.instance_host}/api/users/show",
            method="POST",
            headers=headers,
            json_body={"username": safe},
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict) and str(error.get("code") or "").upper() == "NO_SUCH_USER":
            return self.not_found(reason="Misskey API reported no matching user.")
        if status_code == 404:
            return self.not_found(reason="Misskey API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        handle = str(data.get("username") or "")
        if handle.lower() == self.normalize_username(username).lower():
            return self.found(
                profile_url=profile_url,
                reason="Misskey API returned a matching user.",
                evidence=f"username={handle}",
            )
        return self.unknown(
            profile_url=profile_url, reason="Misskey API returned a different user."
        )


class MisskeyIoProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-io"
    instance_name = "Misskey.io"
    instance_host = "misskey.io"


class MisskeyDesignProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-design"
    instance_name = "Misskey.design"
    instance_host = "misskey.design"


class MisskeyArtProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-art"
    instance_name = "Misskey.art"
    instance_host = "misskey.art"
    instance_category = "creative"


class TakusukiProvider(_MisskeyInstanceProvider):
    instance_id = "takusuki"
    instance_name = "Takusuki"
    instance_host = "takusuki.com"


class NijimissProvider(_MisskeyInstanceProvider):
    instance_id = "nijimiss"
    instance_name = "Nijimiss.moe"
    instance_host = "nijimiss.moe"


class MisskeySquareProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-square"
    instance_name = "Misskey Square"
    instance_host = "misskey-square.net"


class MisskeyGameloreProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-gamelore"
    instance_name = "Misskey Gamelore"
    instance_host = "misskey.gamelore.fun"


class VoskeyProvider(_MisskeyInstanceProvider):
    instance_id = "voskey"
    instance_name = "Voskey"
    instance_host = "voskey.icalo.net"


class MisskeyYukinekoProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-yukineko"
    instance_name = "Misskey Yukineko"
    instance_host = "misskey.yukineko.me"


class MivatterProvider(_MisskeyInstanceProvider):
    instance_id = "mivatter"
    instance_name = "Mivatter"
    instance_host = "mivatter.com"


class SushiSkiProvider(_MisskeyInstanceProvider):
    instance_id = "sushi-ski"
    instance_name = "Sushi.ski"
    instance_host = "sushi.ski"


class LiveTheaterProvider(_MisskeyInstanceProvider):
    instance_id = "live-theater"
    instance_name = "Live Theater"
    instance_host = "live-theater.net"


class NocSkiProvider(_MisskeyInstanceProvider):
    instance_id = "noc-ski"
    instance_name = "Nocturne Ski"
    instance_host = "noc.ski"


class SideMisskeyProductionsProvider(_MisskeyInstanceProvider):
    instance_id = "side-misskey-productions"
    instance_name = "Side Misskey Productions"
    instance_host = "side.misskey.productions"


class OekakiskeyProvider(_MisskeyInstanceProvider):
    instance_id = "oekakiskey"
    instance_name = "Oekakiskey"
    instance_host = "oekakiskey.com"
    instance_category = "creative"


class Ug4vProvider(_MisskeyInstanceProvider):
    instance_id = "ug4v"
    instance_name = "ug4v"
    instance_host = "ug4v.com"


class TorikagoSukiProvider(_MisskeyInstanceProvider):
    instance_id = "torikago-suki"
    instance_name = "Torikago-suki"
    instance_host = "torikago-suki.net"


class MisskeyNiriProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-niri"
    instance_name = "Misskey Niri"
    instance_host = "misskey.niri.la"


class MisskeyNoellaboProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-noellabo"
    instance_name = "Misskey Noellabo"
    instance_host = "misskey.noellabo.jp"


class MisskeyPmProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-pm"
    instance_name = "Misskey.pm"
    instance_host = "misskey.pm"


class MisskeySystemsProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-systems"
    instance_name = "Misskey Systems"
    instance_host = "misskey.systems"


class MisskeyRanranProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-ranran"
    instance_name = "Misskey Ranranhome"
    instance_host = "misskey.ranranhome.info"


class Sukey45Provider(_MisskeyInstanceProvider):
    instance_id = "45sukey"
    instance_name = "45sukey"
    instance_host = "45sukey.com"


class AzkeyProvider(_MisskeyInstanceProvider):
    instance_id = "azkey"
    instance_name = "Azkey"
    instance_host = "azkey.azuki.blue"


class BlueArchitoughProvider(_MisskeyInstanceProvider):
    instance_id = "bluearchitough"
    instance_name = "Blue Architough"
    instance_host = "bluearchitough.net"


class BuichaSocialProvider(_MisskeyInstanceProvider):
    instance_id = "buicha"
    instance_name = "Buicha"
    instance_host = "buicha.social"


class ChunchunWorldProvider(_MisskeyInstanceProvider):
    instance_id = "chunchun"
    instance_name = "Chunchun World"
    instance_host = "chunchun.world"


class KgMisskeyProvider(_MisskeyInstanceProvider):
    instance_id = "kg-misskey"
    instance_name = "KG Misskey"
    instance_host = "d.kg-misskey.net"


class DrdrClubProvider(_MisskeyInstanceProvider):
    instance_id = "drdr"
    instance_name = "DRDR Club"
    instance_host = "drdr.club"


class FreaksonlyProvider(_MisskeyInstanceProvider):
    instance_id = "freaksonly"
    instance_name = "Freaksonly"
    instance_host = "freaksonly.space"


class FreeskiProvider(_MisskeyInstanceProvider):
    instance_id = "freeski"
    instance_name = "Freeski"
    instance_host = "freeski.msnis.net"


class TsukimiClubProvider(_MisskeyInstanceProvider):
    instance_id = "tsukimi"
    instance_name = "Tsukimi Club"
    instance_host = "gp.tsukimi.club"


class HiyashiProvider(_MisskeyInstanceProvider):
    instance_id = "hiyashi"
    instance_name = "Hiyashi"
    instance_host = "hiyashi.net"


class HoniClubProvider(_MisskeyInstanceProvider):
    instance_id = "honi"
    instance_name = "Honi Club"
    instance_host = "honi.club"


class HoushindaiProvider(_MisskeyInstanceProvider):
    instance_id = "houshindai"
    instance_name = "Houshindai"
    instance_host = "houshindai.net"


class IkaskeyProvider(_MisskeyInstanceProvider):
    instance_id = "ikaskey"
    instance_name = "Ikaskey"
    instance_host = "ikaskey.bktsk.com"


class JaktenProvider(_MisskeyInstanceProvider):
    instance_id = "jakten"
    instance_name = "Jakten"
    instance_host = "jakten.mis.st"


class KanikamadaisukiclubProvider(_MisskeyInstanceProvider):
    instance_id = "kanikamadaisukiclub"
    instance_name = "Kanikamadaisukiclub"
    instance_host = "kanikamadaisukiclub.xsns.jp"


class WovsProvider(_MisskeyInstanceProvider):
    instance_id = "wovs"
    instance_name = "WOVS Lab"
    instance_host = "labo.wovs.tk"


class LokyoskiProvider(_MisskeyInstanceProvider):
    instance_id = "lokyoski"
    instance_name = "Lokyoski"
    instance_host = "lokyoski.casacamelia.xyz"


class EskeyProvider(_MisskeyInstanceProvider):
    instance_id = "eskey"
    instance_name = "Eskey"
    instance_host = "m.eskey.click"


class ItsukeyProvider(_MisskeyInstanceProvider):
    instance_id = "itsukey"
    instance_name = "Itsukey"
    instance_host = "m.itsukey.jp"


class MancProvider(_MisskeyInstanceProvider):
    instance_id = "manc"
    instance_name = "Manc"
    instance_host = "manc.xsns.jp"


class ManiakeyProvider(_MisskeyInstanceProvider):
    instance_id = "maniakey"
    instance_name = "Maniakey"
    instance_host = "maniakey.com"


class ManiakeyHomesProvider(_MisskeyInstanceProvider):
    instance_id = "maniakey-homes"
    instance_name = "Maniakey Homes"
    instance_host = "maniakey.homes"


class MattyaskiProvider(_MisskeyInstanceProvider):
    instance_id = "mattyaski"
    instance_name = "Mattyaski"
    instance_host = "mattyaski.co"


class MiAonoProvider(_MisskeyInstanceProvider):
    instance_id = "mi-aono"
    instance_name = "mi.aono.space"
    instance_host = "mi.aono.space"


class MiMashiroProvider(_MisskeyInstanceProvider):
    instance_id = "mi-mashiro"
    instance_name = "mi.mashiro.site"
    instance_host = "mi.mashiro.site"


class MiTaichanProvider(_MisskeyInstanceProvider):
    instance_id = "mi-taichan"
    instance_name = "mi.taichan.site"
    instance_host = "mi.taichan.site"


class Misskey04Provider(_MisskeyInstanceProvider):
    instance_id = "misskey-04"
    instance_name = "Misskey 04"
    instance_host = "misskey.04.si"


class Misskey7kaProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-7ka"
    instance_name = "Misskey 7ka"
    instance_host = "misskey.7ka.org"


class MisskeyAssaultliProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-assaultli"
    instance_name = "Misskey Assaultli"
    instance_host = "misskey.assaultli.ly"


class MisskeyCloudProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-cloud"
    instance_name = "Misskey Cloud"
    instance_host = "misskey.cloud"


class MisskeyDogProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-dog"
    instance_name = "Misskey Dog"
    instance_host = "misskey.dog"


class MisskeyDoujinProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-doujin"
    instance_name = "Misskey Doujin Games"
    instance_host = "misskey.doujin.games"


class MisskeyGgProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-gg"
    instance_name = "Misskey GG"
    instance_host = "misskey.gg"


class MisskeyKatasumiProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-katasumi"
    instance_name = "Misskey Katasumi"
    instance_host = "misskey.katasumi.net"


class MisskeyLifeProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-life"
    instance_name = "Misskey Life"
    instance_host = "misskey.life"


class MisskeyLimiaProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-limia"
    instance_name = "Misskey Limia"
    instance_host = "misskey.limia-branks.jp"


class MisskeyMoeskeyProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-moeskey"
    instance_name = "Misskey Moeskey"
    instance_host = "misskey.moeskey.com"


class MisskeyNukumoriProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-nukumori"
    instance_name = "Misskey Nukumori"
    instance_host = "misskey.nukumori-sky.net"


class MisskeyPalmieProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-palmie"
    instance_name = "Misskey Palmie"
    instance_host = "misskey.palmie.jp"


class MisskeyRockcutterProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-rockcutter"
    instance_name = "Misskey Rockcutter"
    instance_host = "misskey.rockcutter.jp"


class MisskeySocialProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-social"
    instance_name = "Misskey.social"
    instance_host = "misskey.social"


class MisskeySodaProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-soda"
    instance_name = "Misskey Soda"
    instance_host = "misskey.soda-net.com"


class MisskeyStreamProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-stream"
    instance_name = "Misskey Stream"
    instance_host = "misskey.stream"


class MisskeySwesheloProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-sweshelo"
    instance_name = "Misskey Sweshelo"
    instance_host = "misskey.sweshelo.jp"


class MisskeyTakehiProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-takehi"
    instance_name = "Misskey Takehi"
    instance_host = "misskey.takehi.to"


class MisskeyVipProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-vip"
    instance_name = "Misskey VIP"
    instance_host = "misskey.vip"


class MisskeymintProvider(_MisskeyInstanceProvider):
    instance_id = "misskeymint"
    instance_name = "Misskeymint"
    instance_host = "misskeymint.net"


class MisskeyTsfProvider(_MisskeyInstanceProvider):
    instance_id = "misskeytsf"
    instance_name = "Misskey TSF"
    instance_host = "misskeytsf.love"


class MisskiraraProvider(_MisskeyInstanceProvider):
    instance_id = "misskirara"
    instance_name = "Misskirara"
    instance_host = "misskirara.net"


class MkCommojunProvider(_MisskeyInstanceProvider):
    instance_id = "mk-commojun"
    instance_name = "MK Commojun"
    instance_host = "mk.commojun.com"


class MkPuzzlesskeyProvider(_MisskeyInstanceProvider):
    instance_id = "mk-puzzlesskey"
    instance_name = "MK Puzzlesskey"
    instance_host = "mk.puzzlesskey.com"


class ShrimpiaProvider(_MisskeyInstanceProvider):
    instance_id = "shrimpia"
    instance_name = "Shrimpia Network"
    instance_host = "mk.shrimpia.network"


class Mk2BeretskyProvider(_MisskeyInstanceProvider):
    instance_id = "mk2-beretsky"
    instance_name = "MK2 Beretsky"
    instance_host = "mk2.beretsky.net"


class MkJuiceProvider(_MisskeyInstanceProvider):
    instance_id = "mk-juice"
    instance_name = "MK Juice"
    instance_host = "mk-juice.dev"


class MskIlnkProvider(_MisskeyInstanceProvider):
    instance_id = "msk-ilnk"
    instance_name = "MSK ILNK"
    instance_host = "msk.ilnk.info"


class MskKitazawaProvider(_MisskeyInstanceProvider):
    instance_id = "msk-kitazawa"
    instance_name = "MSK Kitazawa"
    instance_host = "msk.kitazawa.me"


class MskyHaibalaProvider(_MisskeyInstanceProvider):
    instance_id = "msky-haibala"
    instance_name = "MSKY Haibala"
    instance_host = "msky.haibala.com"


class NekoBlueProvider(_MisskeyInstanceProvider):
    instance_id = "neko-blue"
    instance_name = "Neko Blue"
    instance_host = "neko.blue"


class NextMisskeyIoProvider(_MisskeyInstanceProvider):
    instance_id = "next-misskey-io"
    instance_name = "Next Misskey.io"
    instance_host = "next.misskey.io"


class NicomedkeyProvider(_MisskeyInstanceProvider):
    instance_id = "nicomedkey"
    instance_name = "Nicomedkey"
    instance_host = "nicomedkey.cc"


class NKaiwaiProvider(_MisskeyInstanceProvider):
    instance_id = "n-kaiwai"
    instance_name = "N-Kaiwai"
    instance_host = "n-kaiwai.work"


class NoyaskeyProvider(_MisskeyInstanceProvider):
    instance_id = "noyaskey"
    instance_name = "Noyaskey"
    instance_host = "open.noyaskey.net"


class OtomadProvider(_MisskeyInstanceProvider):
    instance_id = "otomad"
    instance_name = "Otomad"
    instance_host = "otomad.site"


class PaneworldProvider(_MisskeyInstanceProvider):
    instance_id = "paneworld"
    instance_name = "Paneworld"
    instance_host = "paneworld.life"


class PrismisskeyProvider(_MisskeyInstanceProvider):
    instance_id = "prismisskey"
    instance_name = "Prismisskey"
    instance_host = "prismisskey.space"


class RhythmisskeyProvider(_MisskeyInstanceProvider):
    instance_id = "rhythmisskey"
    instance_name = "Rhythmisskey"
    instance_host = "rhythmisskey.games"


class ShusukiProvider(_MisskeyInstanceProvider):
    instance_id = "shusuki"
    instance_name = "Shusuki"
    instance_host = "shusuki.fd-sns.com"


class SignalskeyProvider(_MisskeyInstanceProvider):
    instance_id = "signalskey"
    instance_name = "Signalskey"
    instance_host = "signalskey.signal-st.com"


class OurtAiProvider(_MisskeyInstanceProvider):
    instance_id = "ourt-ai"
    instance_name = "OURT-AI SNS"
    instance_host = "sns.ourt-ai.work"


class SoukunProvider(_MisskeyInstanceProvider):
    instance_id = "soukun"
    instance_name = "Soukun"
    instance_host = "soukun.io"


class StormskeyProvider(_MisskeyInstanceProvider):
    instance_id = "stormskey"
    instance_name = "Stormskey"
    instance_host = "stormskey.works"


class SubmarinProvider(_MisskeyInstanceProvider):
    instance_id = "submarin"
    instance_name = "Submarin"
    instance_host = "submarin.online"


class SupernekoProvider(_MisskeyInstanceProvider):
    instance_id = "superneko"
    instance_name = "Superneko"
    instance_host = "superneko.net"


class UneuneProvider(_MisskeyInstanceProvider):
    instance_id = "uneune"
    instance_name = "Uneune"
    instance_host = "uneune.one"


class UtaskeyProvider(_MisskeyInstanceProvider):
    instance_id = "utaskey"
    instance_name = "Utaskey"
    instance_host = "utaskey.net"


class UttaeruyoProvider(_MisskeyInstanceProvider):
    instance_id = "uttaeruyo"
    instance_name = "Uttaeruyo"
    instance_host = "uttaeruyo.com"


class WaffSkeyProvider(_MisskeyInstanceProvider):
    instance_id = "waff-skey"
    instance_name = "Waff-skey"
    instance_host = "waff-skey.net"


class Wake0amProvider(_MisskeyInstanceProvider):
    instance_id = "wake-0am"
    instance_name = "Wake 0am"
    instance_host = "wake.0am.jp"


class WarpdayProvider(_MisskeyInstanceProvider):
    instance_id = "warpday"
    instance_name = "Warpday"
    instance_host = "warpday.net"


class YumesukiProvider(_MisskeyInstanceProvider):
    instance_id = "yumesuki"
    instance_name = "Yumesuki"
    instance_host = "yumesuki.net"


class FeelsMoeProvider(_MisskeyInstanceProvider):
    instance_id = "feels"
    instance_name = "Feels.moe"
    instance_host = "feels.moe"


class HotoMoeProvider(_MisskeyInstanceProvider):
    instance_id = "hoto"
    instance_name = "Hoto.moe"
    instance_host = "hoto.moe"


class ChiranoteProvider(_MisskeyInstanceProvider):
    instance_id = "chiranote"
    instance_name = "Chiranote"
    instance_host = "chiranote.com"


class InvillageOutvillageProvider(_MisskeyInstanceProvider):
    instance_id = "invillage-outvillage"
    instance_name = "Invillage Outvillage"
    instance_host = "invillage-outvillage.com"


class MiIkkakuProvider(_MisskeyInstanceProvider):
    instance_id = "mi-ikkaku"
    instance_name = "mi.ikkaku.me"
    instance_host = "mi.ikkaku.me"


class MiNekonetProvider(_MisskeyInstanceProvider):
    instance_id = "mi-nekonet"
    instance_name = "mi.nekonet.cyou"
    instance_host = "mi.nekonet.cyou"


class MisskeyFavskeyProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-favskey"
    instance_name = "Misskey Favskey"
    instance_host = "misskey.favskey.online"


class MisskeyY2eProvider(_MisskeyInstanceProvider):
    instance_id = "misskey-y2e"
    instance_name = "Misskey y2e"
    instance_host = "misskey.y2e.org"


class PosskeyProvider(_MisskeyInstanceProvider):
    instance_id = "posskey"
    instance_name = "Posskey"
    instance_host = "posskey.com"


class PremisProvider(_MisskeyInstanceProvider):
    instance_id = "premis"
    instance_name = "Premis"
    instance_host = "premis.one"


class YoruNocSkiProvider(_MisskeyInstanceProvider):
    instance_id = "yoru-noc-ski"
    instance_name = "Yoru Nocturne Ski"
    instance_host = "yoru.noc.ski"


class _MediaWikiUserProvider(JsonProvider):
    """MediaWiki user lookup via the site's public users API."""

    wiki_id: str
    wiki_name: str
    wiki_host: str
    wiki_site_url: str
    wiki_category: str = "knowledge"

    default_headers = {
        **JsonProvider.default_headers,
        "User-Agent": _WIKIPEDIA_USER_AGENT,
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id=self.wiki_id,
            name=self.wiki_name,
            category=self.wiki_category,
            site_url=self.wiki_site_url,
            profile_url_template=f"{self.wiki_site_url}/wiki/User:{{username}}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses the MediaWiki users API with a descriptive User-Agent.",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        headers = dict(self.default_headers)
        headers["Accept"] = "application/json"
        return ProbeRequest(
            url=(
                f"https://{self.wiki_host}/w/api.php?action=query&list=users"
                f"&ususers={safe}&format=json&formatversion=2"
            ),
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="MediaWiki API returned 404.")
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(
                profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response."
            )
        query = data.get("query")
        users = query.get("users") if isinstance(query, dict) else None
        if isinstance(users, list):
            for user in users:
                if not isinstance(user, dict):
                    continue
                if user.get("missing") is not None or user.get("invalid") is not None:
                    return self.not_found(
                        reason=f"{self.wiki_name} API reports no such user.",
                        evidence=f"name={user.get('name', self.normalize_username(username))}",
                    )
                if user.get("userid") or user.get("name"):
                    return self.found(
                        profile_url=profile_url,
                        reason=f"{self.wiki_name} API returned the user.",
                        evidence=f"name={user.get('name')}",
                    )
        return self.unknown(
            profile_url=profile_url,
            reason=f"{self.wiki_name} API returned no user records.",
        )


class WikiQuoteProvider(_MediaWikiUserProvider):
    wiki_id = "wikiquote"
    wiki_name = "Wikiquote"
    wiki_host = "en.wikiquote.org"
    wiki_site_url = "https://en.wikiquote.org"


class WikiSourceProvider(_MediaWikiUserProvider):
    wiki_id = "wikisource"
    wiki_name = "Wikisource"
    wiki_host = "en.wikisource.org"
    wiki_site_url = "https://en.wikisource.org"


class WiktionaryProvider(_MediaWikiUserProvider):
    wiki_id = "wiktionary"
    wiki_name = "Wiktionary"
    wiki_host = "en.wiktionary.org"
    wiki_site_url = "https://en.wiktionary.org"


class WikiBooksProvider(_MediaWikiUserProvider):
    wiki_id = "wikibooks"
    wiki_name = "Wikibooks"
    wiki_host = "en.wikibooks.org"
    wiki_site_url = "https://en.wikibooks.org"


class WikiNewsProvider(_MediaWikiUserProvider):
    wiki_id = "wikinews"
    wiki_name = "Wikinews"
    wiki_host = "en.wikinews.org"
    wiki_site_url = "https://en.wikinews.org"
    wiki_category = "news"


class WikiVersityProvider(_MediaWikiUserProvider):
    wiki_id = "wikiversity"
    wiki_name = "Wikiversity"
    wiki_host = "en.wikiversity.org"
    wiki_site_url = "https://en.wikiversity.org"
    wiki_category = "education"


class WikiVoyageProvider(_MediaWikiUserProvider):
    wiki_id = "wikivoyage"
    wiki_name = "Wikivoyage"
    wiki_host = "en.wikivoyage.org"
    wiki_site_url = "https://en.wikivoyage.org"


class StravaProvider(StatusCodeProvider):
    default_headers = {
        **StatusCodeProvider.default_headers,
        "User-Agent": _BROWSER_USER_AGENT,
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="strava",
            name="Strava",
            category="social",
            site_url="https://www.strava.com",
            profile_url_template="https://www.strava.com/athletes/{username}",
            method=QueryMethod.STATUS_CODE,
        )


# Public web client id used by imgur.com itself; the API requires it even for
# anonymous account lookups.
_IMGUR_CLIENT_ID = "546c25a59c58ad7"


class ImgurProvider(StatusCodeProvider):
    default_headers = {
        **StatusCodeProvider.default_headers,
        "Accept": "application/json",
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="imgur",
            name="Imgur",
            category="social",
            site_url="https://imgur.com",
            profile_url_template="https://imgur.com/user/{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Checks the public Imgur account API (200 = account, 404 = missing).",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        headers = dict(self.default_headers)
        headers["Authorization"] = f"Client-ID {_IMGUR_CLIENT_ID}"
        return ProbeRequest(
            url=f"https://api.imgur.com/3/account/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )


class TikTokProvider(StatusCodeProvider):
    default_headers = {
        **StatusCodeProvider.default_headers,
        "User-Agent": _BROWSER_USER_AGENT,
        "Accept": "application/json",
    }

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="tiktok",
            name="TikTok",
            category="social",
            site_url="https://www.tiktok.com",
            profile_url_template="https://www.tiktok.com/@{username}",
            method=QueryMethod.STATUS_CODE,
            notes="Uses the public TikTok oEmbed endpoint (200 = profile, 400 = missing).",
        )

    def build_request(self, username: str):
        safe = quote(self.normalize_username(username), safe="._-")
        return ProbeRequest(
            url=f"https://www.tiktok.com/oembed?url=https://www.tiktok.com/@{safe}",
            method="GET",
            headers=dict(self.default_headers),
            allow_redirects=True,
        )

    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body=None,
    ):
        profile_url = self.profile_url(username)
        challenge = find_body_challenge_marker(body, status_code=status_code)
        if challenge:
            return self.unknown(
                profile_url=profile_url,
                reason="Blocked by anti-bot challenge page.",
                evidence=challenge,
            )
        data = json_body if json_body is not None else self.parse_json(body)
        if status_code == 200:
            author_url = str(data.get("author_url") or "") if isinstance(data, dict) else ""
            handle = self.normalize_username(username).lstrip("@").lower()
            if author_url and handle in author_url.lower():
                return self.found(
                    profile_url=profile_url,
                    reason="TikTok oEmbed returned the creator profile.",
                    evidence=f"author_url={author_url}",
                )
            return self.unknown(
                profile_url=profile_url,
                reason="TikTok oEmbed response did not identify the requested creator.",
            )
        if status_code == 400:
            # oEmbed answers 400 {"message":"Something went wrong","code":400}
            # for handles that do not exist.
            if (isinstance(data, dict) and data.get("code") == 400) or (
                "something went wrong" in body.lower()
            ):
                return self.not_found(reason="TikTok oEmbed reports no such user.")
            return self.unknown(
                profile_url=profile_url,
                reason="TikTok oEmbed rejected the lookup (HTTP 400).",
            )
        return super().evaluate(
            username=username,
            status_code=status_code,
            headers=headers,
            body=body,
            url=url,
            json_body=json_body,
        )
