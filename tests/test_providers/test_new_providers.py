from __future__ import annotations

import pytest

from unforgotten.core.models import MatchStatus
from unforgotten.providers.catalog import (
    AboutMeProvider,
    AniListProvider,
    AtCoderProvider,
    CodecademyProvider,
    CodeChefProvider,
    CodeforcesProvider,
    DeviantArtProvider,
    DiscourseMetaProvider,
    DribbbleProvider,
    FlipboardProvider,
    GabProvider,
    GiphyProvider,
    GiteeProvider,
    HackerEarthProvider,
    HashnodeProvider,
    HuggingFaceProvider,
    ImgurProvider,
    KitsuProvider,
    LeetCodeProvider,
    MinecraftProvider,
    MisskeyIoProvider,
    MyAnimeListProvider,
    NoteProvider,
    OneTwoThreeRFProvider,
    OpenAIDevCommunityProvider,
    PatreonProvider,
    PubDevProvider,
    PythonDiscourseProvider,
    QiitaProvider,
    RoadmapShProvider,
    RustUsersForumProvider,
    SlidesProvider,
    StackOverflowProvider,
    StravaProvider,
    TapasProvider,
    TikTokProvider,
    TradingViewProvider,
    TryHackMeProvider,
    VimeoProvider,
    WakeletProvider,
    WikiBooksProvider,
    WikiNewsProvider,
    WikiQuoteProvider,
    WikiSourceProvider,
    WikiVersityProvider,
    WikiVoyageProvider,
    WiktionaryProvider,
    YouTubeProvider,
    ZennProvider,
)
from unforgotten.providers.registry import ProviderRegistry, builtin_providers


@pytest.mark.parametrize(
    "provider_cls",
    [
        AboutMeProvider,
        AtCoderProvider,
        DribbbleProvider,
        GiteeProvider,
        HackerEarthProvider,
        MyAnimeListProvider,
        PatreonProvider,
        VimeoProvider,
        YouTubeProvider,
    ],
)
def test_status_provider_found_missing_and_ambiguous(provider_cls):
    provider = provider_cls()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="profile page",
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
        status_code=429,
        headers={},
        body="slow down",
        url="https://example.test/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_vimeo_treats_410_as_not_found():
    outcome = VimeoProvider().evaluate(
        username="alice",
        status_code=410,
        headers={},
        body="gone",
        url="https://vimeo.com/alice",
    )
    assert outcome.status == MatchStatus.NOT_FOUND


def test_youtube_consent_page_is_unknown_not_found():
    outcome = YouTubeProvider().evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html>Before you continue to YouTube</html>",
        url="https://www.youtube.com/@alice",
    )
    assert outcome.status == MatchStatus.UNKNOWN


def test_codecademy_missing_marker():
    provider = CodecademyProvider()
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>Profile Not Found | Codecademy</title>",
        url="https://www.codecademy.com/profiles/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>alice's profile | Codecademy</title>",
        url="https://www.codecademy.com/profiles/alice",
    )
    assert found.status == MatchStatus.FOUND


def test_giphy_profile_and_explore_redirect():
    provider = GiphyProvider()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>Alice GIFs on GIPHY - Be Animated</title>",
        url="https://giphy.com/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>Alice GIFs - Find &amp; Share on GIPHY</title>",
        url="https://giphy.com/explore/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_tryhackme_profile_api():
    provider = TryHackMeProvider()
    request = provider.build_request("alice")
    assert request.url == "https://tryhackme.com/api/v2/public-profile?username=alice"
    assert request.headers["Accept"] == "application/json"
    assert request.headers["User-Agent"].startswith("Mozilla/5.0")
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"status": "success", "data": {"username": "alice", "level": 1}},
        profile_url="https://tryhackme.com/p/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data={"status": "error", "message": "Profile not found"},
        profile_url="https://tryhackme.com/p/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    missing_message = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"status": "error", "message": "Profile not found"},
        profile_url="https://tryhackme.com/p/alice",
    )
    assert missing_message.status == MatchStatus.NOT_FOUND
    different = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"status": "success", "data": {"username": "bob"}},
        profile_url="https://tryhackme.com/p/alice",
    )
    assert different.status == MatchStatus.UNKNOWN
    limited = provider.evaluate_json(
        username="alice", status_code=429, data=None, profile_url="https://tryhackme.com/p/alice"
    )
    assert limited.status == MatchStatus.UNKNOWN
    assert "rate" in limited.reason.lower()
    ambiguous = provider.evaluate_json(
        username="alice", status_code=200, data={"status": "weird"}, profile_url="https://x.test/a"
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_codechef_profile_and_homepage_redirect():
    provider = CodeChefProvider()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>alice | CodeChef User Profile for Alice | CodeChef</title>",
        url="https://www.codechef.com/users/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>CodeChef - Learn and Practice Coding with Problems</title>",
        url="https://www.codechef.com/",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_hashnode_ignores_generic_404_text_in_bundles():
    provider = HashnodeProvider()
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<script>const code = 404; // page not found strings in bundle</script>"
        "<title>Alice (@alice) | Hashnode</title>",
        url="https://hashnode.com/@alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<title>User not found | Hashnode</title>",
        url="https://hashnode.com/@alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND


@pytest.mark.parametrize(
    "provider_cls",
    [
        DeviantArtProvider,
        HuggingFaceProvider,
        SlidesProvider,
        TradingViewProvider,
    ],
)
def test_real_profile_pages_with_generic_404_text_are_found(provider_cls):
    # These sites embed "404"/"not found"/"browse art" in client bundles and
    # navigation on real profile pages. Missing profiles are signalled by HTTP
    # 404, so a 200 page must not be downgraded by body markers.
    provider = provider_cls()
    outcome = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><title>alice</title><script>route404 = '404 page not found'</script>"
        "<nav>Browse art</nav></html>",
        url=provider.profile_url("alice"),
    )
    assert outcome.status == MatchStatus.FOUND

    missing = provider.evaluate(
        username="alice",
        status_code=404,
        headers={},
        body="<html><title>404</title></html>",
        url=provider.profile_url("alice"),
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_imgur_uses_account_api_and_pretty_profile_url():
    provider = ImgurProvider()
    request = provider.build_request("alice")
    assert request.url == "https://api.imgur.com/3/account/alice"
    assert request.headers["Authorization"].startswith("Client-ID ")

    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body='{"data":{"url":"alice"}}',
        url=request.url,
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://imgur.com/user/alice"

    missing = provider.evaluate(
        username="alice", status_code=404, headers={}, body="", url=request.url
    )
    assert missing.status == MatchStatus.NOT_FOUND

    ambiguous = provider.evaluate(
        username="alice", status_code=403, headers={}, body="", url=request.url
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_tiktok_oembed_classifies_found_missing_and_ambiguous():
    provider = TikTokProvider()
    request = provider.build_request("alice")
    assert request.url == "https://www.tiktok.com/oembed?url=https://www.tiktok.com/@alice"

    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        url=request.url,
        json_body={
            "title": "Alice's Creator Profile",
            "author_url": "https://www.tiktok.com/@alice",
        },
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://www.tiktok.com/@alice"

    wrong_user = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        url=request.url,
        json_body={"author_url": "https://www.tiktok.com/@bob"},
    )
    assert wrong_user.status == MatchStatus.UNKNOWN

    missing = provider.evaluate(
        username="alice",
        status_code=400,
        headers={},
        body='{"message":"Something went wrong","code":400}',
        url=request.url,
    )
    assert missing.status == MatchStatus.NOT_FOUND

    blocked = provider.evaluate(
        username="alice",
        status_code=429,
        headers={},
        body="",
        url=request.url,
    )
    assert blocked.status == MatchStatus.UNKNOWN


def test_misskey_instance_posts_username_and_classifies_response():
    provider = MisskeyIoProvider()
    request = provider.build_request("alice")
    assert request.url == "https://misskey.io/api/users/show"
    assert request.method == "POST"
    assert request.json_body == {"username": "alice"}
    assert provider.profile_url("alice") == "https://misskey.io/@alice"

    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        url=request.url,
        json_body={"username": "alice", "id": "abc"},
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://misskey.io/@alice"

    missing = provider.evaluate(
        username="alice",
        status_code=404,
        headers={},
        body="",
        url=request.url,
        json_body={"error": {"code": "NO_SUCH_USER"}},
    )
    assert missing.status == MatchStatus.NOT_FOUND

    mismatched = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        url=request.url,
        json_body={"username": "bob"},
    )
    assert mismatched.status == MatchStatus.UNKNOWN


@pytest.mark.parametrize(
    ("provider_id", "host"),
    [
        ("misskey-gamelore", "misskey.gamelore.fun"),
        ("takusuki", "takusuki.com"),
        ("misskey-square", "misskey-square.net"),
        ("live-theater", "live-theater.net"),
        ("noc-ski", "noc.ski"),
        ("torikago-suki", "torikago-suki.net"),
        ("misskey-systems", "misskey.systems"),
        ("nijimiss", "nijimiss.moe"),
        ("ug4v", "ug4v.com"),
        ("misskey-pm", "misskey.pm"),
        ("misskey-niri", "misskey.niri.la"),
        ("misskey-noellabo", "misskey.noellabo.jp"),
        ("mivatter", "mivatter.com"),
        ("side-misskey-productions", "side.misskey.productions"),
        ("oekakiskey", "oekakiskey.com"),
        ("misskey-ranran", "misskey.ranranhome.info"),
        ("voskey", "voskey.icalo.net"),
        ("misskey-yukineko", "misskey.yukineko.me"),
        ("sushi-ski", "sushi.ski"),
        ("45sukey", "45sukey.com"),
        ("azkey", "azkey.azuki.blue"),
        ("bluearchitough", "bluearchitough.net"),
        ("buicha", "buicha.social"),
        ("chunchun", "chunchun.world"),
        ("kg-misskey", "d.kg-misskey.net"),
        ("drdr", "drdr.club"),
        ("freaksonly", "freaksonly.space"),
        ("freeski", "freeski.msnis.net"),
        ("tsukimi", "gp.tsukimi.club"),
        ("hiyashi", "hiyashi.net"),
        ("honi", "honi.club"),
        ("houshindai", "houshindai.net"),
        ("ikaskey", "ikaskey.bktsk.com"),
        ("jakten", "jakten.mis.st"),
        ("kanikamadaisukiclub", "kanikamadaisukiclub.xsns.jp"),
        ("wovs", "labo.wovs.tk"),
        ("lokyoski", "lokyoski.casacamelia.xyz"),
        ("eskey", "m.eskey.click"),
        ("itsukey", "m.itsukey.jp"),
        ("manc", "manc.xsns.jp"),
        ("maniakey", "maniakey.com"),
        ("maniakey-homes", "maniakey.homes"),
        ("mattyaski", "mattyaski.co"),
        ("mi-aono", "mi.aono.space"),
        ("mi-mashiro", "mi.mashiro.site"),
        ("mi-taichan", "mi.taichan.site"),
        ("misskey-04", "misskey.04.si"),
        ("misskey-7ka", "misskey.7ka.org"),
        ("misskey-assaultli", "misskey.assaultli.ly"),
        ("misskey-cloud", "misskey.cloud"),
        ("misskey-dog", "misskey.dog"),
        ("misskey-doujin", "misskey.doujin.games"),
        ("misskey-gg", "misskey.gg"),
        ("misskey-katasumi", "misskey.katasumi.net"),
        ("misskey-life", "misskey.life"),
        ("misskey-limia", "misskey.limia-branks.jp"),
        ("misskey-moeskey", "misskey.moeskey.com"),
        ("misskey-nukumori", "misskey.nukumori-sky.net"),
        ("misskey-palmie", "misskey.palmie.jp"),
        ("misskey-rockcutter", "misskey.rockcutter.jp"),
        ("misskey-social", "misskey.social"),
        ("misskey-soda", "misskey.soda-net.com"),
        ("misskey-stream", "misskey.stream"),
        ("misskey-sweshelo", "misskey.sweshelo.jp"),
        ("misskey-takehi", "misskey.takehi.to"),
        ("misskey-vip", "misskey.vip"),
        ("misskeymint", "misskeymint.net"),
        ("misskeytsf", "misskeytsf.love"),
        ("misskirara", "misskirara.net"),
        ("mk-commojun", "mk.commojun.com"),
        ("mk-puzzlesskey", "mk.puzzlesskey.com"),
        ("shrimpia", "mk.shrimpia.network"),
        ("mk2-beretsky", "mk2.beretsky.net"),
        ("mk-juice", "mk-juice.dev"),
        ("msk-ilnk", "msk.ilnk.info"),
        ("msk-kitazawa", "msk.kitazawa.me"),
        ("msky-haibala", "msky.haibala.com"),
        ("neko-blue", "neko.blue"),
        ("next-misskey-io", "next.misskey.io"),
        ("nicomedkey", "nicomedkey.cc"),
        ("n-kaiwai", "n-kaiwai.work"),
        ("noyaskey", "open.noyaskey.net"),
        ("otomad", "otomad.site"),
        ("paneworld", "paneworld.life"),
        ("prismisskey", "prismisskey.space"),
        ("rhythmisskey", "rhythmisskey.games"),
        ("shusuki", "shusuki.fd-sns.com"),
        ("signalskey", "signalskey.signal-st.com"),
        ("ourt-ai", "sns.ourt-ai.work"),
        ("soukun", "soukun.io"),
        ("stormskey", "stormskey.works"),
        ("submarin", "submarin.online"),
        ("superneko", "superneko.net"),
        ("uneune", "uneune.one"),
        ("utaskey", "utaskey.net"),
        ("uttaeruyo", "uttaeruyo.com"),
        ("waff-skey", "waff-skey.net"),
        ("wake-0am", "wake.0am.jp"),
        ("warpday", "warpday.net"),
        ("yumesuki", "yumesuki.net"),
        ("feels", "feels.moe"),
        ("hoto", "hoto.moe"),
        ("chiranote", "chiranote.com"),
        ("invillage-outvillage", "invillage-outvillage.com"),
        ("mi-ikkaku", "mi.ikkaku.me"),
        ("mi-nekonet", "mi.nekonet.cyou"),
        ("misskey-favskey", "misskey.favskey.online"),
        ("misskey-y2e", "misskey.y2e.org"),
        ("posskey", "posskey.com"),
        ("premis", "premis.one"),
        ("yoru-noc-ski", "yoru.noc.ski"),
    ],
)
def test_additional_misskey_instances_use_users_show(provider_id, host):
    providers = {provider.metadata.id: provider for provider in builtin_providers()}
    provider = providers[provider_id]
    request = provider.build_request("alice")
    assert request.url == f"https://{host}/api/users/show"
    assert request.method == "POST"
    assert request.json_body == {"username": "alice"}
    assert provider.profile_url("alice") == f"https://{host}/@alice"


@pytest.mark.parametrize(
    ("provider_id", "host"),
    [
        ("peertube-uno", "peertube.uno"),
        ("diode-zone", "diode.zone"),
        ("tchncs-tube", "tube.tchncs.de"),
        ("peertube-party", "peertube.party"),
        ("peertube-tv", "peertube.tv"),
        ("peertube-cpy", "peertube.cpy.re"),
        ("ace-deec-inspe-bretagne-fr", "ace-deec.inspe-bretagne.fr"),
        ("aipi-video", "aipi.video"),
        ("aitv-hulo-site", "aitv.hulo.site"),
        ("anarchy-tube", "anarchy.tube"),
        ("aperi-tube", "aperi.tube"),
        ("astrotube-ufe-obspm-fr", "astrotube-ufe.obspm.fr"),
        ("astrotube-obspm-fr", "astrotube.obspm.fr"),
        ("blurt-media", "blurt.media"),
        ("canard-tube", "canard.tube"),
        ("caseyandbros-walker-id", "caseyandbros.walker.id"),
        ("cec-ptube-mpu-edu-mo", "cec-ptube.mpu.edu.mo"),
        ("classe-iro-umontreal-ca", "classe.iro.umontreal.ca"),
        ("creemoseducacioninclusiva-uma-es", "creemoseducacioninclusiva.uma.es"),
        ("dangly-parts", "dangly.parts"),
        ("diler-tube", "diler.tube"),
        ("djtv-es", "djtv.es"),
        ("espertubo-eu", "espertubo.eu"),
        ("fedimovie-com", "fedimovie.com"),
        ("flipboard-video", "flipboard.video"),
        ("francetube-infojournal-fr", "francetube.infojournal.fr"),
        ("garr-tv", "garr.tv"),
        ("greatview-video", "greatview.video"),
        ("grypstube-uni-greifswald-de", "grypstube.uni-greifswald.de"),
        ("hive-tube-f5-htw-berlin-de", "hive-tube.f5.htw-berlin.de"),
        ("hyperreal-tube", "hyperreal.tube"),
        ("ibbwstream-schule-bw-de", "ibbwstream.schule-bw.de"),
        ("indymotion-fr", "indymotion.fr"),
        ("itvplus-iiens-net", "itvplus.iiens.net"),
        ("k-pop-22x22-ru", "k-pop.22x22.ru"),
        ("kadras-live", "kadras.live"),
        ("live-zawiya-one", "live.zawiya.one"),
        ("lokalmedial-de", "lokalmedial.de"),
        ("media-interior-edu-uy", "media.interior.edu.uy"),
        ("media-mwit-ac-th", "media.mwit.ac.th"),
        ("media-repeat-is", "media.repeat.is"),
        ("medias-debrouillonet-org", "medias.debrouillonet.org"),
        ("merci-la-police-fr", "merci-la-police.fr"),
        ("meyon-com-ye", "meyon.com.ye"),
        ("minecraftvideos-net", "minecraftvideos.net"),
        ("openmedia-edunova-it", "openmedia.edunova.it"),
        ("outcast-am", "outcast.am"),
        ("partners-eqtube-org", "partners.eqtube.org"),
        ("pbvideo-ru", "pbvideo.ru"),
        ("peer-adalta-social", "peer.adalta.social"),
        ("peer-madiator-cloud", "peer.madiator.cloud"),
        ("peertube-casually-cat", "peertube.casually.cat"),
        ("peertube-communecter-org", "peertube.communecter.org"),
        ("peertube-debian-social", "peertube.debian.social"),
        ("peertube-doronichi-com", "peertube.doronichi.com"),
        ("peertube-eqver-se", "peertube.eqver.se"),
        ("peertube-ethibox-fr", "peertube.ethibox.fr"),
        ("peertube-european-pirates-eu", "peertube.european-pirates.eu"),
        ("peertube-eus", "peertube.eus"),
        ("peertube-gegeweb-eu", "peertube.gegeweb.eu"),
        ("peertube-graafschapcollege-nl", "peertube.graafschapcollege.nl"),
        ("peertube-gsugambit-com", "peertube.gsugambit.com"),
        ("peertube-gymnasium-ditzingen-de", "peertube.gymnasium-ditzingen.de"),
        ("peertube-katholisch-social", "peertube.katholisch.social"),
        ("peertube-laas-fr", "peertube.laas.fr"),
        ("peertube-lacambre-be", "peertube.lacambre.be"),
        ("peertube-le-cem-com", "peertube.le-cem.com"),
        ("peertube-libretic-fr", "peertube.libretic.fr"),
        ("peertube-livespotting-com", "peertube.livespotting.com"),
        ("peertube-luanti-ru", "peertube.luanti.ru"),
        ("peertube-lyclpg-itereva-pf", "peertube.lyclpg.itereva.pf"),
        ("peertube-mdg-hamburg-de", "peertube.mdg-hamburg.de"),
        ("peertube-meditationsteps-org", "peertube.meditationsteps.org"),
        ("peertube-mpu-edu-mo", "peertube.mpu.edu.mo"),
        ("peertube-nomagic-uk", "peertube.nomagic.uk"),
        ("peertube-plataformess-org", "peertube.plataformess.org"),
        ("peertube-pnpde-social", "peertube.pnpde.social"),
        ("peertube-r2-enst-fr", "peertube.r2.enst.fr"),
        ("peertube-researchinstitute-at", "peertube.researchinstitute.at"),
        ("peertube-rezel-net", "peertube.rezel.net"),
        ("peertube-s2s-video", "peertube.s2s.video"),
        ("peertube-sct-pf", "peertube.sct.pf"),
        ("peertube-slat-org", "peertube.slat.org"),
        ("peertube-tech", "peertube.tech"),
        ("peertube-tiennot-net", "peertube.tiennot.net"),
        ("peertube-tinksic-com", "peertube.tinksic.com"),
        ("peertube-tn", "peertube.tn"),
        ("peertube-videoformes-com", "peertube.videoformes.com"),
        ("peertube-we-keys-fr", "peertube.we-keys.fr"),
        ("peertube-wirenboard-com", "peertube.wirenboard.com"),
        ("peertube-wvs-schule", "peertube.wvs.schule"),
        ("peertube2-assomption-bzh", "peertube2.assomption.bzh"),
        ("peervideo-ru", "peervideo.ru"),
        ("phijkchu-com", "phijkchu.com"),
        ("phpc-tv", "phpc.tv"),
        ("play-cotv-org-br", "play.cotv.org.br"),
        ("play-kryta-app", "play.kryta.app"),
        ("player-ojamajo-moe", "player.ojamajo.moe"),
        ("portal-digilab-nfa-cz", "portal.digilab.nfa.cz"),
        ("prunedeprune-fr", "prunedeprune.fr"),
        ("pt-ilyamikcoder-com", "pt.ilyamikcoder.com"),
        ("pt01-lehrerfortbildung-bw-de", "pt01.lehrerfortbildung-bw.de"),
        ("ritatube-ritacollege-be", "ritatube.ritacollege.be"),
        ("seka-pona-la", "seka.pona.la"),
        ("share-tube", "share.tube"),
        ("skeptikon-fr", "skeptikon.fr"),
        ("skilltech-tube", "skilltech.tube"),
        ("spook-tube", "spook.tube"),
        ("stream-indieagora-com", "stream.indieagora.com"),
        ("stream-litera-tools", "stream.litera.tools"),
        ("stream-udk-berlin-de", "stream.udk-berlin.de"),
        ("toobnix-org", "toobnix.org"),
        ("trailers-ddigest-com", "trailers.ddigest.com"),
        ("tube-action-educative-apps-education-fr", "tube-action-educative.apps.education.fr"),
        (
            "tube-arts-lettres-sciences-humaines-apps-education-fr",
            "tube-arts-lettres-sciences-humaines.apps.education.fr",
        ),
        ("tube-cycle-2-apps-education-fr", "tube-cycle-2.apps.education.fr"),
        ("tube-cycle-3-apps-education-fr", "tube-cycle-3.apps.education.fr"),
        (
            "tube-education-physique-et-sportive-apps-education-fr",
            "tube-education-physique-et-sportive.apps.education.fr",
        ),
        (
            "tube-enseignement-professionnel-apps-education-fr",
            "tube-enseignement-professionnel.apps.education.fr",
        ),
        ("tube-institutionnel-apps-education-fr", "tube-institutionnel.apps.education.fr"),
        ("tube-langues-vivantes-apps-education-fr", "tube-langues-vivantes.apps.education.fr"),
        ("tube-maternelle-apps-education-fr", "tube-maternelle.apps.education.fr"),
        ("tube-numerique-educatif-apps-education-fr", "tube-numerique-educatif.apps.education.fr"),
        (
            "tube-sciences-technologies-apps-education-fr",
            "tube-sciences-technologies.apps.education.fr",
        ),
        ("tube-asmu-ru", "tube.asmu.ru"),
        ("tube-azbyka-ru", "tube.azbyka.ru"),
        ("tube-blueben-net", "tube.blueben.net"),
        ("tube-calculate-social", "tube.calculate.social"),
        ("tube-cchgeu-ru", "tube.cchgeu.ru"),
        ("tube-contactsplus-live", "tube.contactsplus.live"),
        ("tube-distrilab-fr", "tube.distrilab.fr"),
        ("tube-extinctionrebellion-fr", "tube.extinctionrebellion.fr"),
        ("tube-foi-hr", "tube.foi.hr"),
        ("tube-futuretic-fr", "tube.futuretic.fr"),
        ("tube-grin-hu", "tube.grin.hu"),
        ("tube-interior-edu-uy", "tube.interior.edu.uy"),
        ("tube-kh-berlin-de", "tube.kh-berlin.de"),
        ("tube-kher-nl", "tube.kher.nl"),
        ("tube-mgppu-ru", "tube.mgppu.ru"),
        ("tube-moncollege-valdoise-fr", "tube.moncollege-valdoise.fr"),
        ("tube-numerique-gouv-fr", "tube.numerique.gouv.fr"),
        ("tube-picasoft-net", "tube.picasoft.net"),
        ("tube-pustule-org", "tube.pustule.org"),
        ("tube-rebellion-global", "tube.rebellion.global"),
        ("tube-reseau-canope-fr", "tube.reseau-canope.fr"),
        ("tube-rhythms-of-resistance-org", "tube.rhythms-of-resistance.org"),
        ("tube-rsi-cnr-it", "tube.rsi.cnr.it"),
        ("tube-safegrow-eu", "tube.safegrow.eu"),
        ("tube-systerserver-net", "tube.systerserver.net"),
        ("tube-virtuelle-ph-at", "tube.virtuelle-ph.at"),
        ("tube-webcontact-de", "tube.webcontact.de"),
        ("tubedu-org", "tubedu.org"),
        ("tubocatodico-bida-im", "tubocatodico.bida.im"),
        ("tubulus-openlatin-org", "tubulus.openlatin.org"),
        ("tutos-video-atd16-fr", "tutos-video.atd16.fr"),
        ("tv-lumbung-space", "tv.lumbung.space"),
        ("tv-nizika-tv", "tv.nizika.tv"),
        ("tv-pirati-cz", "tv.pirati.cz"),
        ("tv-terrapreta-org-br", "tv.terrapreta.org.br"),
        ("tv-undersco-re", "tv.undersco.re"),
        ("tv-ursal-nl", "tv.ursal.nl"),
        ("tvculturaviva-org-br", "tvculturaviva.org.br"),
        ("tvn7flix-fr", "tvn7flix.fr"),
        ("u2be-ovh", "u2be.ovh"),
        ("ufasofilmebi-net", "ufasofilmebi.net"),
        ("urbanists-video", "urbanists.video"),
        ("varis-tv", "varis.tv"),
        ("video-383-su", "video.383.su"),
        ("video-altertek-org", "video.altertek.org"),
        ("video-antopie-org", "video.antopie.org"),
        ("video-audiovisuel-participatif-org", "video.audiovisuel-participatif.org"),
        ("video-bilecik-edu-tr", "video.bilecik.edu.tr"),
        ("video-comune-trento-it", "video.comune.trento.it"),
        ("video-coop", "video.coop"),
        ("video-davduf-net", "video.davduf.net"),
        ("video-digisprong-be", "video.digisprong.be"),
        ("video-dresden-network", "video.dresden.network"),
        ("video-edu-nl", "video.edu.nl"),
        ("video-elfhosted-com", "video.elfhosted.com"),
        ("video-hardlimit-com", "video.hardlimit.com"),
        ("video-hoou-de", "video.hoou.de"),
        ("video-igem-org", "video.igem.org"),
        ("video-lern-link", "video.lern.link"),
        ("video-lernado-base-ru", "video.lernado-base.ru"),
        ("video-liberta-vip", "video.liberta.vip"),
        ("video-macver-org", "video.macver.org"),
        ("video-marcorennmaus-de", "video.marcorennmaus.de"),
        ("video-mpei-ru", "video.mpei.ru"),
        ("video-na-prostem-si", "video.na-prostem.si"),
        ("video-ocs-nu", "video.ocs.nu"),
        ("video-olos311-org", "video.olos311.org"),
        ("video-osgeo-org", "video.osgeo.org"),
        ("video-pavel-english-ru", "video.pavel-english.ru"),
        ("video-pcf-fr", "video.pcf.fr"),
        ("video-qlub-social", "video.qlub.social"),
        ("video-rhizome-org", "video.rhizome.org"),
        ("video-rijnijssel-nl", "video.rijnijssel.nl"),
        ("video-rs-einrich-de", "video.rs-einrich.de"),
        ("video-strathspey-org", "video.strathspey.org"),
        ("video-stwst-at", "video.stwst.at"),
        ("video-telemillevaches-net", "video.telemillevaches.net"),
        ("video-unige-it", "video.unige.it"),
        ("video-valme-io", "video.valme.io"),
        ("videos-libr-es", "videos-libr.es"),
        ("videos-coletivos-org", "videos.coletivos.org"),
        ("videos-domainepublic-net", "videos.domainepublic.net"),
        ("videos-erg-be", "videos.erg.be"),
        ("videos-evoludata-com", "videos.evoludata.com"),
        ("videos-fsci-in", "videos.fsci.in"),
        ("videos-globenet-org", "videos.globenet.org"),
        ("videos-iut-orsay-fr", "videos.iut-orsay.fr"),
        ("videos-livewyre-org", "videos.livewyre.org"),
        ("videos-maitregeek-eu", "videos.maitregeek.eu"),
        ("videos-mgnosv-org", "videos.mgnosv.org"),
        ("videos-rights-ninja", "videos.rights.ninja"),
        ("videos-scanlines-xyz", "videos.scanlines.xyz"),
        ("videos-yeswiki-net", "videos.yeswiki.net"),
        ("videotheque-uness-fr", "videotheque.uness.fr"),
        ("vids-stary-pc-pl", "vids.stary.pc.pl"),
        ("vstation-hsu-edu-hk", "vstation.hsu.edu.hk"),
        ("vulgarisation-informatique-fr", "vulgarisation-informatique.fr"),
        ("watch-tacticaltech-org", "watch.tacticaltech.org"),
        ("wiwi-video", "wiwi.video"),
        ("worldofvids-com", "worldofvids.com"),
        ("novatube-net", "www.novatube.net"),
        ("pony-tube", "www.pony.tube"),
        ("yiny-org", "www.yiny.org"),
        ("zensky-pj-com", "zensky-pj.com"),
    ],
)
def test_peertube_instance_providers_use_accounts_api(provider_id, host):
    providers = {provider.metadata.id: provider for provider in builtin_providers()}
    provider = providers[provider_id]
    request = provider.build_request("alice")
    assert request.url == f"https://{host}/api/v1/accounts/alice"
    assert provider.profile_url("alice") == f"https://{host}/accounts/alice"


def test_strava_profile_status_classification():
    provider = StravaProvider()
    assert provider.profile_url("hikaru") == "https://www.strava.com/athletes/hikaru"
    assert provider.build_request("hikaru").headers["User-Agent"].startswith("Mozilla/5.0")

    found = provider.evaluate(
        username="hikaru",
        status_code=200,
        headers={},
        body="athlete profile",
        url="https://www.strava.com/athletes/hikaru",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(
        username="zzprobe9f3k2xq7",
        status_code=404,
        headers={},
        body="not found",
        url="https://www.strava.com/athletes/zzprobe9f3k2xq7",
    )
    assert missing.status == MatchStatus.NOT_FOUND


@pytest.mark.parametrize(
    ("provider_cls", "host"),
    [
        (WikiQuoteProvider, "en.wikiquote.org"),
        (WikiSourceProvider, "en.wikisource.org"),
        (WiktionaryProvider, "en.wiktionary.org"),
        (WikiBooksProvider, "en.wikibooks.org"),
        (WikiNewsProvider, "en.wikinews.org"),
        (WikiVersityProvider, "en.wikiversity.org"),
        (WikiVoyageProvider, "en.wikivoyage.org"),
    ],
)
def test_mediawiki_user_providers_use_users_api(provider_cls, host):
    provider = provider_cls()
    request = provider.build_request("alice")
    assert request.url.startswith(f"https://{host}/w/api.php?action=query&list=users")
    assert "ususers=alice" in request.url
    assert request.headers["User-Agent"].startswith("Unforgotten/")

    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        url=request.url,
        json_body={"query": {"users": [{"userid": 42, "name": "Alice"}]}},
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == f"https://{host}/wiki/User:alice"

    missing = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="",
        url=request.url,
        json_body={"query": {"users": [{"name": "Alice", "missing": True}]}},
    )
    assert missing.status == MatchStatus.NOT_FOUND

    blocked = provider.evaluate(
        username="alice",
        status_code=429,
        headers={},
        body="",
        url=request.url,
        json_body={},
    )
    assert blocked.status == MatchStatus.UNKNOWN


def test_codeforces_ok_mismatch_and_missing():
    provider = CodeforcesProvider()
    found = provider.evaluate_json(
        username="tourist",
        status_code=200,
        data={"status": "OK", "result": [{"handle": "tourist"}]},
        profile_url="https://codeforces.com/profile/tourist",
    )
    assert found.status == MatchStatus.FOUND
    mismatch = provider.evaluate_json(
        username="google",
        status_code=200,
        data={"status": "OK", "result": [{"handle": "sebinechita"}]},
        profile_url="https://codeforces.com/profile/google",
    )
    assert mismatch.status == MatchStatus.UNKNOWN
    missing = provider.evaluate_json(
        username="nouser",
        status_code=400,
        data={"status": "FAILED", "comment": "handles: User with handle nouser not found"},
        profile_url="https://codeforces.com/profile/nouser",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_leetcode_graphql_post_request_and_outcomes():
    provider = LeetCodeProvider()
    request = provider.build_request("alice")
    assert request.method == "POST"
    assert request.url == "https://leetcode.com/graphql"
    assert request.json_body["variables"] == {"username": "alice"}

    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"matchedUser": {"username": "Alice"}}},
        profile_url="https://leetcode.com/alice/",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={
            "errors": [{"message": "That user does not exist."}],
            "data": {"matchedUser": None},
        },
        profile_url="https://leetcode.com/alice/",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"matchedUser": None}},
        profile_url="https://leetcode.com/alice/",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_stackoverflow_requires_exact_display_name():
    provider = StackOverflowProvider()
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={
            "items": [
                {
                    "display_name": "Alice Smith",
                    "link": "https://stackoverflow.com/users/2/alice-smith",
                },
                {"display_name": "Alice", "link": "https://stackoverflow.com/users/1/alice"},
            ]
        },
        profile_url="https://stackoverflow.com/users/alice",
    )
    assert found.status == MatchStatus.FOUND
    assert found.profile_url == "https://stackoverflow.com/users/1/alice"
    missing = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"items": []},
        profile_url="https://stackoverflow.com/users/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"items": [{"display_name": "Alice Smith"}]},
        profile_url="https://stackoverflow.com/users/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_minecraft_mojang_outcomes():
    provider = MinecraftProvider()
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"id": "abc123", "name": "Alice"},
        profile_url="https://namemc.com/profile/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data={"errorMessage": "Couldn't find any profile with that name"},
        profile_url="https://namemc.com/profile/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND


def test_kitsu_exact_name_match():
    provider = KitsuProvider()
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": [{"attributes": {"name": "Alice"}}]},
        profile_url="https://kitsu.app/users/alice",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": []},
        profile_url="https://kitsu.app/users/alice",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    fuzzy = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": [{"attributes": {"name": "Alice Smith"}}]},
        profile_url="https://kitsu.app/users/alice",
    )
    assert fuzzy.status == MatchStatus.NOT_FOUND


def test_anilist_graphql_outcomes():
    provider = AniListProvider()
    request = provider.build_request("alice")
    assert request.method == "POST"
    assert request.url == "https://graphql.anilist.co"
    assert request.json_body["variables"] == {"name": "alice"}
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"User": {"id": 1, "name": "Alice"}}},
        profile_url="https://anilist.co/user/alice/",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="alice",
        status_code=404,
        data={"errors": [{"message": "Not Found."}], "data": {"User": None}},
        profile_url="https://anilist.co/user/alice/",
    )
    assert missing.status == MatchStatus.NOT_FOUND


@pytest.mark.parametrize(
    "provider_cls,host",
    [
        (RustUsersForumProvider, "users.rust-lang.org"),
        (OpenAIDevCommunityProvider, "community.openai.com"),
        (DiscourseMetaProvider, "meta.discourse.org"),
        (PythonDiscourseProvider, "discuss.python.org"),
    ],
)
def test_discourse_forum_providers(provider_cls, host):
    provider = provider_cls()
    assert host in provider.metadata.profile_url_template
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
    ambiguous = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={},
        profile_url=f"https://{host}/u/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_builtin_catalog_includes_new_platforms_unique():
    providers = builtin_providers()
    ids = [p.metadata.id for p in providers]
    assert len(providers) == len(set(ids))
    assert len(providers) == 1319
    expected = {
        "aboutme",
        "anilist",
        "atcoder",
        "codechef",
        "codecademy",
        "codeforces",
        "discourse-meta",
        "dribbble",
        "giphy",
        "gitee",
        "hackerearth",
        "kitsu",
        "leetcode",
        "minecraft",
        "myanimelist",
        "openai-community",
        "patreon",
        "python-discourse",
        "rust-forum",
        "stackoverflow",
        "tryhackme",
        "vimeo",
        "youtube",
    }
    assert expected <= set(ids)


def test_registry_search_matches_id_name_category_and_notes():
    registry = ProviderRegistry()
    discourse_ids = {p.metadata.id for p in registry.list(search="discourse")}
    assert {"discourse-meta", "python-discourse", "rust-forum", "openai-community"} <= discourse_ids
    graphql_ids = {p.metadata.id for p in registry.list(search="graphql")}
    assert {"leetcode", "anilist"} <= graphql_ids
    category_search = registry.list(category="video", search="youtube")
    assert [p.metadata.id for p in category_search] == ["youtube"]


def test_qiita_api_exact_id_match():
    provider = QiitaProvider()
    request = provider.build_request("alice")
    assert request.url == "https://qiita.com/api/v2/users/alice"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"id": "alice", "name": "Alice"},
        profile_url="https://qiita.com/alice",
    )
    assert found.status == MatchStatus.FOUND
    mismatch = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"id": "someone-else"},
        profile_url="https://qiita.com/alice",
    )
    assert mismatch.status == MatchStatus.UNKNOWN
    missing = provider.evaluate_json(
        username="alice", status_code=404, data={"message": "Not found"}, profile_url=""
    )
    assert missing.status == MatchStatus.NOT_FOUND
    limited = provider.evaluate_json(username="alice", status_code=429, data=None, profile_url="")
    assert limited.status == MatchStatus.UNKNOWN


def test_zenn_api_exact_username_match():
    provider = ZennProvider()
    request = provider.build_request("alice")
    assert request.url == "https://zenn.dev/api/users/alice"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"user": {"username": "alice"}},
        profile_url="https://zenn.dev/alice",
    )
    assert found.status == MatchStatus.FOUND
    mismatch = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"user": {"username": "bob"}},
        profile_url="https://zenn.dev/alice",
    )
    assert mismatch.status == MatchStatus.UNKNOWN
    missing = provider.evaluate_json(username="alice", status_code=404, data=None, profile_url="")
    assert missing.status == MatchStatus.NOT_FOUND


def test_note_api_exact_urlname_match():
    provider = NoteProvider()
    request = provider.build_request("alice")
    assert request.url == "https://note.com/api/v2/creators/alice"
    found = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"urlname": "alice"}},
        profile_url="https://note.com/alice",
    )
    assert found.status == MatchStatus.FOUND
    mismatch = provider.evaluate_json(
        username="alice",
        status_code=200,
        data={"data": {"urlname": "other"}},
        profile_url="https://note.com/alice",
    )
    assert mismatch.status == MatchStatus.UNKNOWN
    missing = provider.evaluate_json(username="alice", status_code=404, data=None, profile_url="")
    assert missing.status == MatchStatus.NOT_FOUND


@pytest.mark.parametrize(
    "provider_cls,profile_url",
    [
        (RoadmapShProvider, "https://roadmap.sh/u/alice"),
        (TapasProvider, "https://tapas.io/alice"),
        (FlipboardProvider, "https://flipboard.com/@alice"),
        (WakeletProvider, "https://wakelet.com/@alice"),
        (GabProvider, "https://gab.com/alice"),
    ],
)
def test_new_status_providers(provider_cls, profile_url):
    provider = provider_cls()
    assert provider.build_request("alice").url == profile_url
    found = provider.evaluate(
        username="alice",
        status_code=200,
        headers={},
        body="<html><title>alice</title></html>",
        url=profile_url,
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate(username="alice", status_code=404, headers={}, body="", url="")
    assert missing.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate(username="alice", status_code=500, headers={}, body="", url="")
    assert ambiguous.status == MatchStatus.UNKNOWN


def test_123rf_provider_treats_homepage_redirect_as_missing():
    provider = OneTwoThreeRFProvider()
    request = provider.build_request("apoev")
    assert request.url == "https://www.123rf.com/profile_apoev"
    assert request.allow_redirects is False
    assert provider.profile_url("apoev") == "https://www.123rf.com/profile_apoev"
    redirected = provider.evaluate(
        username="alice",
        status_code=302,
        headers={"location": "/"},
        body="",
        url="https://www.123rf.com/profile_alice",
    )
    assert redirected.status == MatchStatus.NOT_FOUND
    found = provider.evaluate(
        username="apoev",
        status_code=200,
        headers={},
        body="<html><title>Apoev # Royalty Free Photos</title></html>",
        url="https://www.123rf.com/profile_apoev",
    )
    assert found.status == MatchStatus.FOUND


def test_pubdev_api_provider():
    provider = PubDevProvider()
    request = provider.build_request("google.dev")
    assert request.url == "https://pub.dev/api/publishers/google.dev"
    assert provider.profile_url("google.dev") == "https://pub.dev/publishers/google.dev/packages"
    found = provider.evaluate_json(
        username="google.dev",
        status_code=200,
        data={"description": "Google packages"},
        profile_url="https://pub.dev/publishers/google.dev/packages",
    )
    assert found.status == MatchStatus.FOUND
    missing = provider.evaluate_json(
        username="example.com",
        status_code=404,
        data=None,
        profile_url="https://pub.dev/publishers/example.com/packages",
    )
    assert missing.status == MatchStatus.NOT_FOUND
    invalid = provider.evaluate_json(
        username="alice",
        status_code=400,
        data=None,
        profile_url="https://pub.dev/publishers/alice/packages",
    )
    assert invalid.status == MatchStatus.NOT_FOUND
    ambiguous = provider.evaluate_json(
        username="google.dev",
        status_code=200,
        data=[],
        profile_url="https://pub.dev/publishers/google.dev/packages",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN


@pytest.mark.parametrize(
    "provider_id,host",
    [
        ("tails-gitlab", "gitlab.tails.net"),
        ("opencode-gitlab", "gitlab.opencode.de"),
        ("inria-gitlab", "gitlab.inria.fr"),
        ("tuwien-gitlab", "gitlab.tuwien.ac.at"),
        ("kit-gitlab", "gitlab.kit.edu"),
    ],
)
def test_gitlab_instance_api_providers(provider_id, host):
    provider = ProviderRegistry().get(provider_id)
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
        status_code=200,
        data={"message": "unexpected"},
        profile_url=f"https://{host}/alice",
    )
    assert ambiguous.status == MatchStatus.UNKNOWN
