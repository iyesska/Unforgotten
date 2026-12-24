from __future__ import annotations

from unforgotten.core.contracts import Provider
from unforgotten.core.errors import ProviderError
from unforgotten.providers.catalog import (
    AboutMeProvider,
    AniListProvider,
    AsciinemaProvider,
    AtCoderProvider,
    BitbucketProvider,
    BlueskyProvider,
    ChessComProvider,
    CodebergProvider,
    CodecademyProvider,
    CodeChefProvider,
    CodeforcesProvider,
    CodewarsProvider,
    CratesProvider,
    DeviantArtProvider,
    DevToProvider,
    DiscourseMetaProvider,
    DisqusProvider,
    DockerHubProvider,
    DribbbleProvider,
    DuolingoProvider,
    FramatubeProvider,
    FreeCodeCampProvider,
    FreelancerProvider,
    FreesoundProvider,
    GeocachingProvider,
    GiphyProvider,
    GistProvider,
    GiteaProvider,
    GiteeProvider,
    GitHubProvider,
    GitLabProvider,
    GumroadProvider,
    HackerEarthProvider,
    HackerNewsProvider,
    HackerOneProvider,
    HashnodeProvider,
    HuggingFaceProvider,
    IFTTTProvider,
    InstructablesProvider,
    ItchIoProvider,
    KaggleProvider,
    KeybaseProvider,
    KitsuProvider,
    LaunchpadProvider,
    LeetCodeProvider,
    LiberapayProvider,
    LichessProvider,
    LobstersProvider,
    MastodonProvider,
    MediumProvider,
    MinecraftProvider,
    ModrinthProvider,
    MonkeytypeProvider,
    MyAnimeListProvider,
    MyspaceProvider,
    NpmProvider,
    OpenAIDevCommunityProvider,
    OpenBuildServiceProvider,
    OpenCollectiveProvider,
    OpenLibraryProvider,
    OpenStreetMapProvider,
    OsuProvider,
    PackagistProvider,
    PastebinProvider,
    PatreonProvider,
    PinterestProvider,
    PixelfedProvider,
    ProductHuntProvider,
    PyPIProvider,
    PythonDiscourseProvider,
    RedditProvider,
    ReplitProvider,
    RobloxProvider,
    RubyGemsProvider,
    RustUsersForumProvider,
    ScratchProvider,
    SlidesProvider,
    SoundCloudProvider,
    SourceForgeProvider,
    SourceHutProvider,
    SpeakerDeckProvider,
    SpeedrunComProvider,
    StackOverflowProvider,
    SteamProvider,
    SubstackProvider,
    TelegramProvider,
    TradingViewProvider,
    TryHackMeProvider,
    VimeoProvider,
    VKProvider,
    WattpadProvider,
    WikipediaProvider,
    WordPressProvider,
    YouTubeProvider,
)


def builtin_providers() -> list[Provider]:
    """Return the built-in provider set."""
    return [
        GitHubProvider(),
        GistProvider(),
        GitLabProvider(),
        BitbucketProvider(),
        CodebergProvider(),
        GiteaProvider(),
        DevToProvider(),
        PyPIProvider(),
        NpmProvider(),
        DockerHubProvider(),
        LaunchpadProvider(),
        SourceForgeProvider(),
        SourceHutProvider(),
        AsciinemaProvider(),
        CodewarsProvider(),
        HackerNewsProvider(),
        RedditProvider(),
        MastodonProvider(),
        PixelfedProvider(),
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
        OsuProvider(),
        ReplitProvider(),
        RobloxProvider(),
        SteamProvider(),
        ItchIoProvider(),
        MonkeytypeProvider(),
        SpeedrunComProvider(),
        ModrinthProvider(),
        HuggingFaceProvider(),
        PinterestProvider(),
        OpenStreetMapProvider(),
        MyspaceProvider(),
        VKProvider(),
        DisqusProvider(),
        WattpadProvider(),
        DeviantArtProvider(),
        FreesoundProvider(),
        SoundCloudProvider(),
        GumroadProvider(),
        PastebinProvider(),
        SlidesProvider(),
        IFTTTProvider(),
        TradingViewProvider(),
        FreelancerProvider(),
        LobstersProvider(),
        GeocachingProvider(),
        LiberapayProvider(),
        OpenCollectiveProvider(),
        WordPressProvider(),
        InstructablesProvider(),
        FreeCodeCampProvider(),
        OpenLibraryProvider(),
        DuolingoProvider(),
        BlueskyProvider(),
        SpeakerDeckProvider(),
        OpenBuildServiceProvider(),
        FramatubeProvider(),
        CodeforcesProvider(),
        LeetCodeProvider(),
        StackOverflowProvider(),
        HackerEarthProvider(),
        GiteeProvider(),
        AtCoderProvider(),
        CodeChefProvider(),
        MinecraftProvider(),
        KitsuProvider(),
        MyAnimeListProvider(),
        AniListProvider(),
        VimeoProvider(),
        YouTubeProvider(),
        DribbbleProvider(),
        GiphyProvider(),
        AboutMeProvider(),
        CodecademyProvider(),
        PatreonProvider(),
        TryHackMeProvider(),
        RustUsersForumProvider(),
        OpenAIDevCommunityProvider(),
        DiscourseMetaProvider(),
        PythonDiscourseProvider(),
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
        search: str | None = None,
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
        if search and search.strip():
            needle = search.strip().lower()
            selected = [
                p
                for p in selected
                if needle in p.metadata.id.lower()
                or needle in p.metadata.name.lower()
                or needle in p.metadata.category.lower()
                or needle in p.metadata.site_url.lower()
                or needle in p.metadata.notes.lower()
            ]
        return sorted(
            selected, key=lambda p: (p.metadata.category.lower(), p.metadata.name.lower())
        )

    def categories(self) -> list[str]:
        return sorted({p.metadata.category for p in self._providers.values()})
