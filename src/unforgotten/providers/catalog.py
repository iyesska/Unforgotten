from __future__ import annotations

from unforgotten.core.models import Confidence, ProviderMetadata, QueryMethod
from unforgotten.providers.base import JsonProvider, StatusCodeProvider


class GitHubProvider(JsonProvider):
    not_found_markers = ("not found", "page not found")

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
        from urllib.parse import quote
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/vnd.github+json"
        return req.__class__(
            url=f"https://api.github.com/users/{safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate(self, *, username: str, status_code: int, headers: dict[str, str], body: str, url: str, json_body=None):
        data = json_body if json_body is not None else self.parse_json(body)
        profile_url = self.profile_url(username)
        if isinstance(data, dict) and ("login" in data or "message" in data):
            return self.evaluate_json(username=username, status_code=status_code, data=data, profile_url=profile_url)
        # Fallback for non-API/HTML responses.
        if status_code == 404:
            return self.not_found(reason=f"HTTP {status_code} response.")
        if status_code in (401, 403, 429, 500, 502, 503):
            return self.unknown(profile_url=profile_url, reason=f"Ambiguous HTTP {status_code} response.")
        marker = self.body_contains_any(body, self.not_found_markers)
        if status_code == 200 and marker:
            return self.not_found(reason="Response body indicates missing profile.", evidence=marker)
        if status_code == 200:
            return self.found(profile_url=profile_url, reason=f"HTTP {status_code} response.")
        return self.unknown(profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response.")

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="GitHub API returned 404.")
        if status_code != 200:
            return self.unknown(profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response.")
        if isinstance(data, dict) and data.get("login"):
            return self.found(
                profile_url=str(data.get("html_url") or profile_url),
                reason="GitHub API returned a user profile.",
                evidence=f"login={data.get('login')}",
            )
        return self.unknown(profile_url=profile_url, reason="Could not confidently classify GitHub response.")


class GitLabProvider(JsonProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="gitlab",
            name="GitLab",
            category="development",
            site_url="https://gitlab.com",
            profile_url_template="https://gitlab.com/{username}",
            method=QueryMethod.JSON_MARKERS,
            notes="Uses GitLab public users API (username query).",
        )

    def build_request(self, username: str):
        from urllib.parse import quote
        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://gitlab.com/api/v4/users?username={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code != 200:
            return self.unknown(profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response.")
        if isinstance(data, list):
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
        return self.unknown(profile_url=profile_url, reason="Unexpected GitLab API response format.")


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
            return self.unknown(profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response.")
        if isinstance(data, dict) and (data.get("username") or data.get("display_name") or data.get("nickname")):
            uname = data.get("username") or data.get("nickname") or data.get("display_name")
            return self.found(profile_url=profile_url, reason="Bitbucket API returned a user/workspace.", evidence=f"username={uname}")
        return self.unknown(profile_url=profile_url, reason="Could not confidently classify Bitbucket response.")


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
            return self.unknown(profile_url=profile_url, reason=f"Codeberg returned HTTP {status_code} (blocked/rate-limited).")
        if status_code != 200:
            return self.unknown(profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response.")
        if isinstance(data, dict) and data.get("login"):
            return self.found(profile_url=str(data.get("html_url") or profile_url), reason="Codeberg API returned a user profile.", evidence=f"login={data.get('login')}")
        return self.unknown(profile_url=profile_url, reason="Could not confidently classify Codeberg response.")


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
            return self.unknown(profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response.")
        if isinstance(data, dict) and data.get("username"):
            return self.found(profile_url=profile_url, reason="DEV API returned a user profile.", evidence=f"username={data.get('username')}")
        return self.unknown(profile_url=profile_url, reason="Could not confidently classify DEV response.")


class PyPIProvider(StatusCodeProvider):
    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="pypi",
            name="PyPI",
            category="development",
            site_url="https://pypi.org",
            profile_url_template="https://pypi.org/user/{username}/",
            method=QueryMethod.STATUS_CODE,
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
            return self.unknown(profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response.")
        if isinstance(data, dict) and (data.get("username") or data.get("id")):
            return self.found(profile_url=profile_url, reason="Docker Hub API returned a user profile.", evidence=f"username={data.get('username') or data.get('id')}")
        return self.unknown(profile_url=profile_url, reason="Could not confidently classify Docker Hub response.")


class LaunchpadProvider(StatusCodeProvider):
    not_found_markers = ("page not found", "does not exist")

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
    not_found_markers = ("page not found", "the page you were looking for cannot be found")

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="sourceforge",
            name="SourceForge",
            category="development",
            site_url="https://sourceforge.net",
            profile_url_template="https://sourceforge.net/u/{username}/profile/",
            method=QueryMethod.STATUS_CODE,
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

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code == 404:
            return self.not_found(reason="HTTP 404 response.")
        if status_code in (403, 429):
            return self.unknown(
                profile_url=profile_url, reason=f"Ambiguous HTTP {status_code} response (possible anti-bot block)."
            )
        if isinstance(data, dict):
            if data.get("error") == 404:
                return self.not_found(reason="API returned error 404.")
            kind = data.get("kind")
            name = (
                (data.get("data") or {}).get("name") if isinstance(data.get("data"), dict) else None
            )
            if kind == "t2" or name:
                return self.found(
                    profile_url=profile_url,
                    reason="Reddit profile API returned account data.",
                    evidence=str(name or "t2"),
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

    @property
    def metadata(self) -> ProviderMetadata:
        return ProviderMetadata(
            id="wikipedia",
            name="Wikipedia",
            category="knowledge",
            site_url="https://en.wikipedia.org",
            profile_url_template="https://en.wikipedia.org/wiki/User:{username}",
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
        from unforgotten.core.models import Confidence

        profile_url = self.profile_url(username)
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
    not_found_markers = ("we can't find that page", "not found")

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
    not_found_markers = ("page not found", "we couldn't find that page")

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
    not_found_markers = ("page not found", "404", "out of nothing")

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
    not_found_markers = ("we seem to have lost this page", "page not found")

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
    not_found_markers = ("whoops! our server is scratching its head", "we couldn't find the page")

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
            return self.unknown(profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response.")
        if isinstance(data, dict) and isinstance(data.get("user"), dict) and data["user"].get("login"):
            return self.found(profile_url=profile_url, reason="crates.io API returned a user record.", evidence=f"login={data['user'].get('login')}")
        return self.unknown(profile_url=profile_url, reason="Could not confidently classify crates.io response.")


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
    not_found_markers = ("page not found", "doesn't exist", "404")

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
    not_found_markers = ("page not found", "doesn't exist", "we couldn't find")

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
    not_found_markers = ("not found", "404", "user not found")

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
        from urllib.parse import quote

        safe = quote(self.normalize_username(username), safe="._-")
        req = super().build_request(username)
        headers = dict(req.headers)
        headers["Accept"] = "application/json"
        return req.__class__(
            url=f"https://api.roblox.com/users/get-by-username?username={safe}",
            method="GET",
            headers=headers,
            allow_redirects=True,
        )

    def evaluate_json(self, *, username: str, status_code: int, data, profile_url: str):
        if status_code != 200 or not isinstance(data, dict):
            return self.unknown(profile_url=profile_url, reason=f"Unexpected HTTP {status_code} response.")
        if data.get("success") is False or data.get("errorMessage"):
            return self.not_found(reason="Roblox API reported no matching user.")
        if data.get("Id") or data.get("id"):
            user_id = data.get("Id") or data.get("id")
            return self.found(
                profile_url=f"https://www.roblox.com/users/{user_id}/profile",
                reason="Roblox API returned user data.",
                evidence=f"id={user_id}",
            )
        return self.unknown(profile_url=profile_url, reason="Could not confidently classify Roblox response.")


class SourceHutProvider(StatusCodeProvider):
    not_found_markers = ("not found",)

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
    not_found_markers = ("sorry, we can't find the page you are looking for", "404")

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
    not_found_markers = ("the page you are looking for isn't here", "not found")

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


class PinterestProvider(StatusCodeProvider):
    not_found_markers = ("page not found", "we couldn't find")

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

    def evaluate(self, *, username: str, status_code: int, headers: dict[str, str], body: str, url: str, json_body=None):
        profile_url = self.profile_url(username)
        lower = body.lower()
        if status_code == 200:
            if "tgme_page_title" in lower and "tgme_page_extra" in lower:
                return self.found(profile_url=profile_url, reason="Telegram public page markers found.", confidence=Confidence.MEDIUM)
            if "if you have <strong>telegram</strong>" in lower and "tgme_page_extra" not in lower:
                return self.not_found(reason="Telegram returned a generic landing page.")
            return self.unknown(profile_url=profile_url, reason="Telegram response is ambiguous for existence checks.")
        return super().evaluate(username=username, status_code=status_code, headers=headers, body=body, url=url, json_body=json_body)
