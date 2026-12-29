from __future__ import annotations

import pytest

from unforgotten.core.models import MatchStatus
from unforgotten.providers.catalog import (
    AlpineGitLabProvider,
    ArduinoForumProvider,
    AskUbuntuProvider,
    AudiusProvider,
    BeehawProvider,
    BitwardenCommunityProvider,
    BlenderPeerTubeProvider,
    CachyOSForumProvider,
    CloudflareCommunityProvider,
    CursorForumProvider,
    DiscourseMetaProvider,
    DiscussOnlineProvider,
    ElasticDiscussProvider,
    EndeavourOSForumProvider,
    FastAIForumProvider,
    FedditClProvider,
    FedditItProvider,
    FedditNlProvider,
    FedditProvider,
    FedditUkProvider,
    FedoraDiscussionProvider,
    FigmaProvider,
    GarudaLinuxForumProvider,
    GitGudProvider,
    GitLabProvider,
    GrafanaCommunityProvider,
    HexbearProvider,
    HuggingFaceForumProvider,
    INaturalistForumProvider,
    InfosecPubProvider,
    KattisProvider,
    KotlinDiscussionsProvider,
    LemmyBlahajProvider,
    LemmyCafeProvider,
    LemmyEusProvider,
    LemmyGradProvider,
    LemmyMlProvider,
    LemmyNzProvider,
    LemmyPtProvider,
    LemmySdfProvider,
    LemmyTodayProvider,
    LemmyWorldProvider,
    LemmyZipProvider,
    LetsEncryptCommunityProvider,
    LiteratureCafeProvider,
    MidwestSocialProvider,
    NeocitiesProvider,
    PawbSocialProvider,
    ProgrammingDevProvider,
    PyTorchForumProvider,
    RasaForumProvider,
    SignalCommunityProvider,
    SlrpnkProvider,
    SopuliProvider,
    StackBlitzProvider,
    StackOverflowProvider,
    StoryGraphProvider,
    SuperUserProvider,
    TchncsLemmyProvider,
    TildesProvider,
    TilvidsProvider,
    TorGitLabProvider,
    UnixStackExchangeProvider,
    WapplerCommunityProvider,
)
from unforgotten.providers.registry import builtin_providers


@pytest.mark.parametrize(
    "provider_cls",
    [
        FigmaProvider,
        KattisProvider,
        NeocitiesProvider,
        StackBlitzProvider,
        TildesProvider,
    ],
)
def test_status_provider_found_missing_and_ambiguous(provider_cls):
    provider = provider_cls()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="profile",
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


def test_figma_sends_browser_user_agent():
    request = FigmaProvider().build_request("alice")
    assert request.url == "https://www.figma.com/@alice"
    assert request.headers["User-Agent"].startswith("Mozilla/5.0")


def test_storygraph_title_rules():
    provider = StoryGraphProvider()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><head><title>alice | The StoryGraph</title></head></html>",
        url="https://app.thestorygraph.com/profile/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><head><title>Not Found | The StoryGraph</title></head></html>",
        url="https://app.thestorygraph.com/profile/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    wrong_user = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><head><title>bob | The StoryGraph</title></head></html>",
        url="https://app.thestorygraph.com/profile/alice",
    )
    assert wrong_user.status == MatchStatus.UNKNOWN


def test_audius_api_request_and_outcomes():
    provider = AudiusProvider()
    request = provider.build_request("alice")
    assert request.url == "https://discoveryprovider.audius.co/v1/users/handle/alice"
    assert request.headers["Accept"] == "application/json"

    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"id": "1", "handle": "alice"}},
        profile_url="https://audius.co/alice",
    )
    assert found.status == MatchStatus.FOUND
    mismatch = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"id": "1", "handle": "aliceband"}},
        profile_url="https://audius.co/alice",
    )
    assert mismatch.status == MatchStatus.UNKNOWN
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data=None,
        profile_url="https://audius.co/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND


@pytest.mark.parametrize(
    "provider_cls,host",
    [
        (TilvidsProvider, "tilvids.com"),
        (BlenderPeerTubeProvider, "video.blender.org"),
    ],
)
def test_peertube_instances(provider_cls, host):
    provider = provider_cls()
    request = provider.build_request("alice")
    assert request.url == f"https://{host}/api/v1/accounts/alice"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"id": 1, "name": "alice"},
        profile_url=f"https://{host}/accounts/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data=None,
        profile_url=f"https://{host}/accounts/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND


@pytest.mark.parametrize(
    "provider_cls,host",
    [
        (LemmyWorldProvider, "lemmy.world"),
        (LemmyMlProvider, "lemmy.ml"),
        (ProgrammingDevProvider, "programming.dev"),
        (FedditProvider, "feddit.org"),
        (HexbearProvider, "hexbear.net"),
        (BeehawProvider, "beehaw.org"),
        (LemmyGradProvider, "lemmygrad.ml"),
        (LemmySdfProvider, "lemmy.sdf.org"),
        (TchncsLemmyProvider, "discuss.tchncs.de"),
        (LemmyCafeProvider, "lemmy.cafe"),
        (LemmyTodayProvider, "lemmy.today"),
        (FedditItProvider, "feddit.it"),
        (FedditNlProvider, "feddit.nl"),
        (LemmyZipProvider, "lemmy.zip"),
        (LemmyPtProvider, "lemmy.pt"),
        (LemmyBlahajProvider, "lemmy.blahaj.zone"),
        (SopuliProvider, "sopuli.xyz"),
        (MidwestSocialProvider, "midwest.social"),
        (FedditUkProvider, "feddit.uk"),
        (LiteratureCafeProvider, "literature.cafe"),
        (InfosecPubProvider, "infosec.pub"),
        (DiscussOnlineProvider, "discuss.online"),
        (PawbSocialProvider, "pawb.social"),
        (LemmyEusProvider, "lemmy.eus"),
        (LemmyNzProvider, "lemmy.nz"),
        (FedditClProvider, "feddit.cl"),
        (SlrpnkProvider, "slrpnk.net"),
    ],
)
def test_lemmy_instances(provider_cls, host):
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
    mismatch = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"person_view": {"person": {"id": 1, "name": "bob"}}},
        profile_url=f"https://{host}/u/alice",
    )
    assert mismatch.status == MatchStatus.UNKNOWN
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data={"error": "couldnt_find_person"},
        profile_url=f"https://{host}/u/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    missing_400 = provider.evaluate_json(
        username="alice",
        status_code=400,
        data={"error": "couldnt_find_person"},
        profile_url=f"https://{host}/u/alice",
    )
    assert missing_400.status == MatchStatus.NOT_FOUND
    unexpected_400 = provider.evaluate_json(
        username="alice",
        status_code=400,
        data={"error": "rate_limit_error"},
        profile_url=f"https://{host}/u/alice",
    )
    assert unexpected_400.status == MatchStatus.UNKNOWN


@pytest.mark.parametrize(
    "provider_cls,host",
    [
        (GitLabProvider, "gitlab.com"),
        (GitGudProvider, "gitgud.io"),
        (AlpineGitLabProvider, "gitlab.alpinelinux.org"),
        (TorGitLabProvider, "gitlab.torproject.org"),
    ],
)
def test_gitlab_instance_api(provider_cls, host):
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
    assert found.profile_url == f"https://{host}/alice"
    missing = provider.evaluate_json(
        username="alice",
        status_code=200,
        data=[],
        profile_url=f"https://{host}/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate_json(
        username="alice",
        status_code=503,
        data=None,
        profile_url=f"https://{host}/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


@pytest.mark.parametrize(
    "provider_cls,site,host",
    [
        (StackOverflowProvider, "stackoverflow", "stackoverflow.com"),
        (AskUbuntuProvider, "askubuntu", "askubuntu.com"),
        (SuperUserProvider, "superuser", "superuser.com"),
        (UnixStackExchangeProvider, "unix", "unix.stackexchange.com"),
    ],
)
def test_stack_exchange_sites(provider_cls, site, host):
    provider = provider_cls()
    request = provider.build_request("alice")
    assert f"site={site}&filter=default" in request.url
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={
            "items": [
                {"display_name": "Alice Smith", "link": f"https://{host}/users/2/alice"},
                {"display_name": "Alice", "link": f"https://{host}/users/1/alice"},
            ]
        },
        profile_url=f"https://{host}/users/alice",
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == f"https://{host}/users/1/alice"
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


NEW_DISCOURSE = [
    (FastAIForumProvider, "forums.fast.ai"),
    (PyTorchForumProvider, "discuss.pytorch.org"),
    (KotlinDiscussionsProvider, "discuss.kotlinlang.org"),
    (GrafanaCommunityProvider, "community.grafana.com"),
    (INaturalistForumProvider, "forum.inaturalist.org"),
    (ArduinoForumProvider, "forum.arduino.cc"),
    (CursorForumProvider, "forum.cursor.com"),
    (CloudflareCommunityProvider, "community.cloudflare.com"),
    (FedoraDiscussionProvider, "discussion.fedoraproject.org"),
    (EndeavourOSForumProvider, "forum.endeavouros.com"),
    (BitwardenCommunityProvider, "community.bitwarden.com"),
    (SignalCommunityProvider, "community.signalusers.org"),
    (ElasticDiscussProvider, "discuss.elastic.co"),
    (LetsEncryptCommunityProvider, "community.letsencrypt.org"),
    (HuggingFaceForumProvider, "discuss.huggingface.co"),
    (RasaForumProvider, "forum.rasa.com"),
    (WapplerCommunityProvider, "community.wappler.io"),
    (GarudaLinuxForumProvider, "forum.garudalinux.org"),
    (CachyOSForumProvider, "discuss.cachyos.org"),
]


@pytest.mark.parametrize(
    "provider_cls,host",
    NEW_DISCOURSE + [(DiscourseMetaProvider, "meta.discourse.org")],
)
def test_discourse_instances(provider_cls, host):
    provider = provider_cls()
    request = provider.build_request("alice")
    assert request.url == f"https://{host}/u/alice.json"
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


def test_catalog_expanded_provider_set():
    providers = builtin_providers()
    ids = {p.metadata.id for p in providers}
    assert len(providers) == len(ids) == 1784
    expected = {
        "alpine-gitlab",
        "arduino-forum",
        "askubuntu",
        "audius",
        "bitwarden-community",
        "cachyos-forum",
        "cloudflare-community",
        "cursor-forum",
        "elastic-discuss",
        "endeavouros-forum",
        "fastai-forum",
        "flipboard",
        "feddit-org",
        "fedora-discussion",
        "figma",
        "gab",
        "garuda-forum",
        "gitgud",
        "grafana-community",
        "hexbear",
        "huggingface-forum",
        "inaturalist-forum",
        "kattis",
        "kotlin-discussions",
        "lemmy-ml",
        "lemmy-world",
        "letsencrypt-community",
        "neocities",
        "note",
        "peertube-blender",
        "programming-dev",
        "pytorch-forum",
        "qiita",
        "rasa-forum",
        "roadmapsh",
        "signal-community",
        "stackblitz",
        "storygraph",
        "superuser",
        "tapas",
        "tildes",
        "tilvids",
        "tor-gitlab",
        "unix-stackexchange",
        "wakelet",
        "wappler-community",
        "zenn",
    }
    assert expected <= ids
