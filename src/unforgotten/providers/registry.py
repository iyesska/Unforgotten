from __future__ import annotations

from unforgotten.core.contracts import Provider
from unforgotten.core.errors import ProviderError
from unforgotten.providers.catalog import (
    BitbucketProvider,
    ChessComProvider,
    CodebergProvider,
    CratesProvider,
    DevToProvider,
    DockerHubProvider,
    GitHubProvider,
    GitLabProvider,
    HackerNewsProvider,
    HackerOneProvider,
    HashnodeProvider,
    HuggingFaceProvider,
    KaggleProvider,
    KeybaseProvider,
    LaunchpadProvider,
    LichessProvider,
    MastodonProvider,
    MediumProvider,
    NpmProvider,
    PackagistProvider,
    PinterestProvider,
    ProductHuntProvider,
    PyPIProvider,
    RedditProvider,
    ReplitProvider,
    RobloxProvider,
    RubyGemsProvider,
    ScratchProvider,
    SourceForgeProvider,
    SourceHutProvider,
    SubstackProvider,
    TelegramProvider,
    WikipediaProvider,
)


def builtin_providers() -> list[Provider]:
    """Return the built-in provider set."""
    return [
        GitHubProvider(),
        GitLabProvider(),
        BitbucketProvider(),
        CodebergProvider(),
        DevToProvider(),
        PyPIProvider(),
        NpmProvider(),
        DockerHubProvider(),
        LaunchpadProvider(),
        SourceForgeProvider(),
        SourceHutProvider(),
        HackerNewsProvider(),
        RedditProvider(),
        MastodonProvider(),
        TelegramProvider(),
        KeybaseProvider(),
        WikipediaProvider(),
        KaggleProvider(),
        HackerOneProvider(),
        MediumProvider(),
        ProductHuntProvider(),
        ScratchProvider(),
        RubyGemsProvider(),
        CratesProvider(),
        PackagistProvider(),
        HashnodeProvider(),
        SubstackProvider(),
        ChessComProvider(),
        LichessProvider(),
        ReplitProvider(),
        RobloxProvider(),
        HuggingFaceProvider(),
        PinterestProvider(),
    ]


class ProviderRegistry:
    """Registry for available providers."""

    def __init__(self, providers: list[Provider] | None = None) -> None:
        self._providers: dict[str, Provider] = {}
        for provider in providers or builtin_providers():
            self.register(provider)

    def register(self, provider: Provider) -> None:
        provider_id = provider.metadata.id.strip().lower()
        if not provider_id:
            raise ProviderError("Provider id cannot be empty.")
        if provider_id in self._providers:
            raise ProviderError(f"Duplicate provider id: {provider_id}")
        self._providers[provider_id] = provider

    def get(self, provider_id: str) -> Provider:
        key = provider_id.strip().lower()
        try:
            return self._providers[key]
        except KeyError as exc:
            raise ProviderError(f"Unknown provider: {provider_id}") from exc

    def list(
        self,
        *,
        category: str | None = None,
        ids: list[str] | None = None,
        include_nsfw: bool = False,
    ) -> list[Provider]:
        selected = list(self._providers.values())
        if not include_nsfw:
            selected = [p for p in selected if not p.metadata.supports_nsfw]
        if category:
            needle = category.strip().lower()
            selected = [p for p in selected if p.metadata.category.lower() == needle]
        if ids:
            wanted = {item.strip().lower() for item in ids if item.strip()}
            selected = [p for p in selected if p.metadata.id.lower() in wanted]
        return sorted(
            selected, key=lambda p: (p.metadata.category.lower(), p.metadata.name.lower())
        )

    def categories(self) -> list[str]:
        return sorted({p.metadata.category for p in self._providers.values()})
