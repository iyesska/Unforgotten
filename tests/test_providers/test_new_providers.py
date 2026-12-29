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


@pytest.mark.parametrize(
    ("provider_id", "host"),
    [
        ("det-social", "det.social"),
        ("osm-town", "en.osm.town"),
        ("fediscience", "fediscience.org"),
        ("hachyderm", "hachyderm.io"),
        ("infosec-exchange", "infosec.exchange"),
        ("kolektiva-social", "kolektiva.social"),
        ("masto-es", "masto.es"),
        ("mastodon-au", "mastodon.au"),
        ("mastodon-be", "mastodon.be"),
        ("mastodon-cl", "mastodon.cl"),
        ("mastodon-com-br", "mastodon.com.br"),
        ("mastodon-de", "mastodon.de"),
        ("mastodon-ee", "mastodon.ee"),
        ("gamedev-mastodon", "mastodon.gamedev.place"),
        ("mastodon-ie", "mastodon.ie"),
        ("mastodon-nl", "mastodon.nl"),
        ("mastodon-scot", "mastodon.scot"),
        ("mastodon-sdf", "mastodon.sdf.org"),
        ("mastodon-world", "mastodon.world"),
        ("mastodonapp-uk", "mastodonapp.uk"),
        ("mstdn-ca", "mstdn.ca"),
        ("mstdn-jp", "mstdn.jp"),
        ("mstdn-plus", "mstdn.plus"),
        ("mstdn-social", "mstdn.social"),
        ("norden-social", "norden.social"),
        ("ruhr-social", "ruhr.social"),
        ("tchncs-social", "social.tchncs.de"),
        ("vivaldi-social", "social.vivaldi.net"),
        ("tech-lgbt", "tech.lgbt"),
        ("troet-cafe", "troet.cafe"),
        ("universeodon", "universeodon.com"),
        ("23-illuminati-org", "23.illuminati.org"),
        ("aipi-social", "aipi.social"),
        ("ani-work", "ani.work"),
        ("apobangpo-space", "apobangpo.space"),
        ("archaeo-social", "archaeo.social"),
        ("arvr-social", "arvr.social"),
        ("babka-social", "babka.social"),
        ("bahn-social", "bahn.social"),
        ("bark-lgbt", "bark.lgbt"),
        ("blorbo-social", "blorbo.social"),
        ("bologna-one", "bologna.one"),
        ("bonn-social", "bonn.social"),
        ("bookstodon-com", "bookstodon.com"),
        ("boriken-social", "boriken.social"),
        ("burningboard-net", "burningboard.net"),
        ("burnout-cafe", "burnout.cafe"),
        ("c7-io", "c7.io"),
        ("colorid-es", "colorid.es"),
        ("connectop-us", "connectop.us"),
        ("cultur-social", "cultur.social"),
        ("cupoftea-social", "cupoftea.social"),
        ("cville-online", "cville.online"),
        ("cyberplace-social", "cyberplace.social"),
        ("darmstadt-social", "darmstadt.social"),
        ("datasci-social", "datasci.social"),
        ("defcon-social", "defcon.social"),
        ("devhub-social", "devhub.social"),
        ("devianze-city", "devianze.city"),
        ("dmv-community", "dmv.community"),
        ("donphan-social", "donphan.social"),
        ("dresden-network", "dresden.network"),
        ("drupal-community", "drupal.community"),
        ("earth-law", "earth.law"),
        ("elekk-xyz", "elekk.xyz"),
        ("epicure-social", "epicure.social"),
        ("est-social", "est.social"),
        ("eupolicy-social", "eupolicy.social"),
        ("fairmove-net", "fairmove.net"),
        ("famichiki-jp", "famichiki.jp"),
        ("fandom-garden", "fandom.garden"),
        ("fedi-at", "fedi.at"),
        ("flipboard-social", "flipboard.social"),
        ("fpl-social", "fpl.social"),
        ("fpv-social", "fpv.social"),
        ("frankfurt-social", "frankfurt.social"),
        ("freiburg-social", "freiburg.social"),
        ("fribygda-no", "fribygda.no"),
        ("friendsofdesoto-social", "friendsofdesoto.social"),
        ("frikiverse-zone", "frikiverse.zone"),
        ("frontrange-co", "frontrange.co"),
        ("fulda-social", "fulda.social"),
        ("furries-club", "furries.club"),
        ("furry-engineer", "furry.engineer"),
        ("gamepad-club", "gamepad.club"),
        ("gamerstavern-online", "gamerstavern.online"),
        ("gardenstate-social", "gardenstate.social"),
        ("gayfr-social", "gayfr.social"),
        ("gaygeek-social", "gaygeek.social"),
        ("glasgow-social", "glasgow.social"),
        ("graphics-social", "graphics.social"),
        ("graz-social", "graz.social"),
        ("h-net-social", "h-net.social"),
        ("h4-io", "h4.io"),
        ("hear-me-social", "hear-me.social"),
        ("hessen-social", "hessen.social"),
        ("hometech-social", "hometech.social"),
        ("hoosier-social", "hoosier.social"),
        ("ieji-de", "ieji.de"),
        ("indieauthors-social", "indieauthors.social"),
        ("indieweb-social", "indieweb.social"),
        ("jazztodon-com", "jazztodon.com"),
        ("kanoa-de", "kanoa.de"),
        ("karlsruhe-social-de", "karlsruhe-social.de"),
        ("katholisch-social", "katholisch.social"),
        ("kcmo-social", "kcmo.social"),
        ("falk-cafe", "falk.cafe"),
        ("kurry-social", "kurry.social"),
        ("kzoo-to", "kzoo.to"),
        ("learningdisability-social", "learningdisability.social"),
        ("leipzig-town", "leipzig.town"),
        ("lewacki-space", "lewacki.space"),
        ("library-love", "library.love"),
        ("lounge-town", "lounge.town"),
        ("lsbt-me", "lsbt.me"),
        ("ludosphere-fr", "ludosphere.fr"),
        ("machteburch-social", "machteburch.social"),
        ("mapstodon-space", "mapstodon.space"),
        ("mast-dragon-fly-club", "mast.dragon-fly.club"),
        ("mast-hpc-social", "mast.hpc.social"),
        ("mast-lat", "mast.lat"),
        ("masto-nu", "masto.nu"),
        ("masto-nyc", "masto.nyc"),
        ("masto-pt", "masto.pt"),
        ("masto-yttrx-com", "masto.yttrx.com"),
        ("mastodon-belgium-be", "mastodon-belgium.be"),
        ("mastodon-swiss-org", "mastodon-swiss.org"),
        ("mastodon-africa", "mastodon.africa"),
        ("mastodon-bida-im", "mastodon.bida.im"),
        ("mastodon-com-pl", "mastodon.com.pl"),
        ("mastodon-cr", "mastodon.cr"),
        ("mastodon-energy", "mastodon.energy"),
        ("mastodon-eus", "mastodon.eus"),
        ("mastodon-gal", "mastodon.gal"),
        ("mastodon-hosnet-fr", "mastodon.hosnet.fr"),
        ("mastodon-iow-social", "mastodon.iow.social"),
        ("mastodon-la", "mastodon.la"),
        ("mastodon-me-uk", "mastodon.me.uk"),
        ("mastodon-mesnumeriques-fr", "mastodon.mesnumeriques.fr"),
        ("mastodon-ml", "mastodon.ml"),
        ("mastodon-nu", "mastodon.nu"),
        ("mastodon-sg", "mastodon.sg"),
        ("mastodon-tn", "mastodon.tn"),
        ("mastodon-uno", "mastodon.uno"),
        ("mastodon-vlaanderen", "mastodon.vlaanderen"),
        ("mastodon-wien", "mastodon.wien"),
        ("mastodontech-de", "mastodontech.de"),
        ("mastodontti-fi", "mastodontti.fi"),
        ("mathstodon-xyz", "mathstodon.xyz"),
        ("mementomori-social", "mementomori.social"),
        ("metalhead-club", "metalhead.club"),
        ("mindly-social", "mindly.social"),
        ("mograph-social", "mograph.social"),
        ("momou-social", "momou.social"),
        ("mountains-social", "mountains.social"),
        ("ms-maritime-social", "ms.maritime.social"),
        ("mstdn-animexx-de", "mstdn.animexx.de"),
        ("mstdn-business", "mstdn.business"),
        ("mstdn-dk", "mstdn.dk"),
        ("muenchen-social", "muenchen.social"),
        ("muri-network", "muri.network"),
        ("musician-social", "musician.social"),
        ("musicworld-social", "musicworld.social"),
        ("mustard-blog", "mustard.blog"),
        ("nerdculture-de", "nerdculture.de"),
        ("newforest-social", "newforest.social"),
        ("nfld-me", "nfld.me"),
        ("noc-social", "noc.social"),
        ("nrw-social", "nrw.social"),
        ("nwb-social", "nwb.social"),
        ("o3o-ca", "o3o.ca"),
        ("ohai-social", "ohai.social"),
        ("oldenburg-social", "oldenburg.social"),
        ("opencoaster-net", "opencoaster.net"),
        ("organica-social", "organica.social"),
        ("oslo-town", "oslo.town"),
        ("paktodon-asia", "paktodon.asia"),
        ("pawb-fun", "pawb.fun"),
        ("peoplemaking-games", "peoplemaking.games"),
        ("phpc-social", "phpc.social"),
        ("piaille-fr", "piaille.fr"),
        ("planetearth-social", "planetearth.social"),
        ("pointless-chat", "pointless.chat"),
        ("poliversity-it", "poliversity.it"),
        ("pouet-space", "pouet.space"),
        ("privacysafe-social", "privacysafe.social"),
        ("psu-social", "psu.social"),
        ("qdon-space", "qdon.space"),
        ("rail-chat", "rail.chat"),
        ("retro-gaiden-com", "retro-gaiden.com"),
        ("rheinneckar-social", "rheinneckar.social"),
        ("rivals-space", "rivals.space"),
        ("rollenspiel-social", "rollenspiel.social"),
        ("ruby-social", "ruby.social"),
        ("saint-paul-us", "saint-paul.us"),
        ("sakurajima-moe", "sakurajima.moe"),
        ("sfba-social", "sfba.social"),
        ("shelter-moe", "shelter.moe"),
        ("silversword-online", "silversword.online"),
        ("skastodon-com", "skastodon.com"),
        ("snabelen-no", "snabelen.no"),
        ("socel-net", "socel.net"),
        ("social-anoxinon-de", "social.anoxinon.de"),
        ("social-cologne", "social.cologne"),
        ("social-ferrocarril-net", "social.ferrocarril.net"),
        ("social-main-angler-de", "social.main-angler.de"),
        ("social-roadfm-fr", "social.roadfm.fr"),
        ("social-sciences-re", "social.sciences.re"),
        ("social-silicon-moe", "social.silicon.moe"),
        ("social-sndevs-com", "social.sndevs.com"),
        ("social-spejset-org", "social.spejset.org"),
        ("socialbc-ca", "socialbc.ca"),
        ("spore-social", "spore.social"),
        ("squawk-mytransponder-com", "squawk.mytransponder.com"),
        ("stereodon-social", "stereodon.social"),
        ("sueden-social", "sueden.social"),
        ("sunny-garden", "sunny.garden"),
        ("syzito-xyz", "syzito.xyz"),
        ("tea-codes", "tea.codes"),
        ("techtoots-com", "techtoots.com"),
        ("theatl-social", "theatl.social"),
        ("theblower-au", "theblower.au"),
        ("thecanadian-social", "thecanadian.social"),
        ("tilde-zone", "tilde.zone"),
        ("tkz-one", "tkz.one"),
        ("toad-social", "toad.social"),
        ("toki-social", "toki.social"),
        ("toot-funami-tech", "toot.funami.tech"),
        ("toot-io", "toot.io"),
        ("toot-kif-rocks", "toot.kif.rocks"),
        ("toot-kiwi", "toot.kiwi"),
        ("toot-re", "toot.re"),
        ("toot-si", "toot.si"),
        ("toot-wales", "toot.wales"),
        ("tooter-social", "tooter.social"),
        ("tooting-ch", "tooting.ch"),
        ("toots-nu", "toots.nu"),
        ("town-voyager-blue", "town.voyager.blue"),
        ("troet-fediverse-at", "troet.fediverse.at"),
        ("tuiter-rocks", "tuiter.rocks"),
        ("tyrol-social", "tyrol.social"),
        ("umbracocommunity-social", "umbracocommunity.social"),
        ("union-place", "union.place"),
        ("uri-life", "uri.life"),
        ("ursal-zone", "ursal.zone"),
        ("urusai-social", "urusai.social"),
        ("varese-social", "varese.social"),
        ("veganism-social", "veganism.social"),
        ("vkl-world", "vkl.world"),
        ("w3c-social", "w3c.social"),
        ("wargamers-social", "wargamers.social"),
        ("wehavecookies-social", "wehavecookies.social"),
        ("wien-rocks", "wien.rocks"),
        ("witter-cz", "witter.cz"),
        ("woodworking-group", "woodworking.group"),
        ("woof-tech", "woof.tech"),
        ("wxw-moe", "wxw.moe"),
    ],
)
def test_mastodon_instance_providers_use_lookup_api(provider_id, host):
    providers = {provider.metadata.id: provider for provider in builtin_providers()}
    provider = providers[provider_id]
    request = provider.build_request("alice")
    assert request.url == f"https://{host}/api/v1/accounts/lookup?acct=alice"
    assert provider.profile_url("alice") == f"https://{host}/@alice"


@pytest.mark.parametrize(
    ("provider_id", "host"),
    [
        ("pixelfed-art", "pixelfed.art"),
        ("pixelfed-ca", "pixelfed.ca"),
        ("pixelfed-cz", "pixelfed.cz"),
        ("pixelfed-de", "pixelfed.de"),
        ("pixelfed-fr", "pixelfed.fr"),
        ("alreadybeenchewedgum-com", "alreadybeenchewedgum.com"),
        ("amberg-social", "amberg.social"),
        ("antisocialsocialnetwork-it", "antisocialsocialnetwork.it"),
        ("ariadne-photos", "ariadne.photos"),
        ("art-glitch-monster", "art.glitch.monster"),
        ("arti-stic-earth", "arti.stic.earth"),
        ("bild-maechler-cloud", "bild.maechler.cloud"),
        ("bitflipp-photos", "bitflipp.photos"),
        ("blikop-verweg-com", "blikop.verweg.com"),
        ("brien-hosted-spacebear-ee", "brien.hosted.spacebear.ee"),
        ("chimp-gestreift-net", "chimp.gestreift.net"),
        ("cinekie-photos", "cinekie.photos"),
        ("cordel-social", "cordel.social"),
        ("davidclarke-photos", "davidclarke.photos"),
        ("dekadens-mbh-se", "dekadens.mbh.se"),
        ("dev-pixelfed-net", "dev.pixelfed.net"),
        ("echobeach-nl", "echobeach.nl"),
        ("fakie-qsdf-org", "fakie.qsdf.org"),
        ("federated-photos", "federated.photos"),
        ("fedigraph-com", "fedigraph.com"),
        ("feed-collectivemedia-space", "feed.collectivemedia.space"),
        ("fischmarkt-social", "fischmarkt.social"),
        ("forestson-duckdns-org", "forestson.duckdns.org"),
        ("foto-libre-bzh", "foto.libre.bzh"),
        ("fotofed-nl", "fotofed.nl"),
        ("fotopub-net", "fotopub.net"),
        ("fotos-cuates-net", "fotos.cuates.net"),
        ("fotos-lukas-schieren-de", "fotos.lukas-schieren.de"),
        ("giftme-love", "giftme.love"),
        ("gog-djsat2-co-uk", "gog.djsat2.co.uk"),
        ("gr8-pics", "gr8.pics"),
        ("gram-social", "gram.social"),
        ("hibipix-com", "hibipix.com"),
        ("hitsuji-cloud", "hitsuji.cloud"),
        ("hofund-berzerk-pl", "hofund.berzerk.pl"),
        ("ig-teledyn-com", "ig.teledyn.com"),
        ("image-linc-systems", "image.linc.systems"),
        ("img-pics", "img.pics"),
        ("insta-aaronlroberts-com", "insta.aaronlroberts.com"),
        ("insta-jameszeng-work", "insta.jameszeng.work"),
        ("instafops-net", "instafops.net"),
        ("instapix-org", "instapix.org"),
        ("instaschnack-de", "instaschnack.de"),
        ("kevinimbrechts-photos-xal-vaelaris-ovh", "kevinimbrechts-photos.xal-vaelaris.ovh"),
        ("kiek-opensoos-nl", "kiek.opensoos.nl"),
        ("kinkpic-site", "kinkpic.site"),
        ("klein-social", "klein.social"),
        ("kraut-pics", "kraut.pics"),
        ("libertynode-cam", "libertynode.cam"),
        ("lifeof-ahabitual-dev", "lifeof.ahabitual.dev"),
        ("livi-oncrete-uk", "livi.oncrete.uk"),
        ("loveinfocus-photos", "loveinfocus.photos"),
        ("luzeed-org", "luzeed.org"),
        ("mellogram-mell-os-org", "mellogram.mell-os.org"),
        ("metapixl-com", "metapixl.com"),
        ("miscellaneous-click", "miscellaneous.click"),
        ("mosaic-angozi-com", "mosaic.angozi.com"),
        ("mutirao-social", "mutirao.social"),
        ("mystory-de-haan-cc", "mystory.de-haan.cc"),
        ("negapixel-social", "negapixel.social"),
        ("network-thehoustoncollective-com", "network.thehoustoncollective.com"),
        ("nochudsnomasters-com", "nochudsnomasters.com"),
        ("overcomplicated-systems", "overcomplicated.systems"),
        ("p1x-pics", "p1x.pics"),
        ("paw-photo", "paw.photo"),
        ("penstagram-bubblec-at", "penstagram.bubblec.at"),
        ("pet-tax", "pet.tax"),
        ("pf-gogreenit-net", "pf.gogreenit.net"),
        ("pf-id10t-it", "pf.id10t.it"),
        ("pff-o-hina-dev", "pff.o.hina.dev"),
        ("photo-deadpixel-fun", "photo.deadpixel.fun"),
        ("photo-dresden-network", "photo.dresden.network"),
        ("photo-lapineige-fr", "photo.lapineige.fr"),
        ("photocave-net", "photocave.net"),
        ("photos-deathbycomputers-co-uk", "photos.deathbycomputers.co.uk"),
        ("photos-devoe-me", "photos.devoe.me"),
        ("photos-grossermensch-eu", "photos.grossermensch.eu"),
        ("photos-heath-social", "photos.heath.social"),
        ("photos-inabdito-eu", "photos.inabdito.eu"),
        ("photos-kamloops-social", "photos.kamloops.social"),
        ("photos-xavs-ca", "photos.xavs.ca"),
        ("pics-86hate-com", "pics.86hate.com"),
        ("pics-agro-natura-info", "pics.agro-natura.info"),
        ("pics-bixel-cloud", "pics.bixel.cloud"),
        ("pics-brocolis-party", "pics.brocolis.party"),
        ("pics-rys-io", "pics.rys.io"),
        ("pics-yidhra-farm", "pics.yidhra.farm"),
        ("picto-anartist-org", "picto.anartist.org"),
        ("pix-amassaro-eu", "pix.amassaro.eu"),
        ("pix-amethyst-name", "pix.amethyst.name"),
        ("pix-darfweb-ynh-fr", "pix.darfweb.ynh.fr"),
        ("pix-diaspodon-fr", "pix.diaspodon.fr"),
        ("pix-douxchamps-nunes-ovh", "pix.douxchamps-nunes.ovh"),
        ("pix-gemnoc-ca", "pix.gemnoc.ca"),
        ("pix-heidler-earth", "pix.heidler.earth"),
        ("pix-hilles-space", "pix.hilles.space"),
        ("pix-internetiseviyorum-tr", "pix.internetiseviyorum.tr"),
        ("pix-kassiopeia-cat", "pix.kassiopeia.cat"),
        ("pix-kocour-club", "pix.kocour.club"),
        ("pix-lalafell-org", "pix.lalafell.org"),
        ("pix-matheor-com", "pix.matheor.com"),
        ("pix-mygaia-org", "pix.mygaia.org"),
        ("pix-okunah-de", "pix.okunah.de"),
        ("pix-openriver-net", "pix.openriver.net"),
        ("pix-penzberg-me", "pix.penzberg.me"),
        ("pix-photoblogs-fyi", "pix.photoblogs.fyi"),
        ("pix-plopoyop-me", "pix.plopoyop.me"),
        ("pix-rheall-me", "pix.rheall.me"),
        ("pix-securelab-eu", "pix.securelab.eu"),
        ("pix-shirtless-gay", "pix.shirtless.gay"),
        ("pix-tstoll-me", "pix.tstoll.me"),
        ("pix-wocs-com-ng", "pix.wocs.com.ng"),
        ("pix-x66-dev", "pix.x66.dev"),
        ("pixaroid-de", "pixaroid.de"),
        ("pixel-bascht-space", "pixel.bascht.space"),
        ("pixel-cyano-at", "pixel.cyano.at"),
        ("pixel-desord-re", "pixel.desord.re"),
        ("pixel-gebensleben-eu", "pixel.gebensleben.eu"),
        ("pixel-internationalotaku-com", "pixel.internationalotaku.com"),
        ("pixel-jakewhite-cloud", "pixel.jakewhite.cloud"),
        ("pixel-kapteinis-lv", "pixel.kapteinis.lv"),
        ("pixel-kjz-ca", "pixel.kjz.ca"),
        ("pixel-moahr-de", "pixel.moahr.de"),
        ("pixel-orgdup-net", "pixel.orgdup.net"),
        ("pixel-redsnake-io", "pixel.redsnake.io"),
        ("pixel-todon-eu", "pixel.todon.eu"),
        ("pixel-tromdienste-de", "pixel.tromdienste.de"),
        ("pixel-winklerfamilie-eu", "pixel.winklerfamilie.eu"),
        ("pixelfassa-de", "pixelfassa.de"),
        ("pixelfed-21314-de", "pixelfed.21314.de"),
        ("pixelfed-aargaunet-ch", "pixelfed.aargaunet.ch"),
        ("pixelfed-arecki-site", "pixelfed.arecki.site"),
        ("pixelfed-ashevillains-org", "pixelfed.ashevillains.org"),
        ("pixelfed-bachgau-social", "pixelfed.bachgau.social"),
        ("pixelfed-birner-cloud", "pixelfed.birner.cloud"),
        ("pixelfed-blablalinux-be", "pixelfed.blablalinux.be"),
        ("pixelfed-brainstormes-org", "pixelfed.brainstormes.org"),
        ("pixelfed-chledowski-com", "pixelfed.chledowski.com"),
        ("pixelfed-clymer-net", "pixelfed.clymer.net"),
        ("pixelfed-com", "pixelfed.com"),
        ("pixelfed-coupou-fr", "pixelfed.coupou.fr"),
        ("pixelfed-damutten-ch", "pixelfed.damutten.ch"),
        ("pixelfed-datenwall-synology-me", "pixelfed.datenwall.synology.me"),
        ("pixelfed-delaylama-de", "pixelfed.delaylama.de"),
        ("pixelfed-desmu-fr", "pixelfed.desmu.fr"),
        ("pixelfed-dinn-ca", "pixelfed.dinn.ca"),
        ("pixelfed-disconn-media", "pixelfed.disconn.media"),
        ("pixelfed-dwaki-com", "pixelfed.dwaki.com"),
        ("pixelfed-erneuerung-de", "pixelfed.erneuerung.de"),
        ("pixelfed-familiar-media", "pixelfed.familiar.media"),
        ("pixelfed-familie-berner-de", "pixelfed.familie-berner.de"),
        ("pixelfed-fediversity-eu", "pixelfed.fediversity.eu"),
        ("pixelfed-flawbee-net", "pixelfed.flawbee.net"),
        ("pixelfed-fotosleben-art", "pixelfed.fotosleben.art"),
        ("pixelfed-francescomurgolo-it", "pixelfed.francescomurgolo.it"),
        ("pixelfed-gostop-fyi", "pixelfed.gostop.fyi"),
        ("pixelfed-graz-social", "pixelfed.graz.social"),
        ("pixelfed-hoag-dev", "pixelfed.hoag.dev"),
        ("pixelfed-hylobatidae-org", "pixelfed.hylobatidae.org"),
        ("pixelfed-hysj-org", "pixelfed.hysj.org"),
        ("pixelfed-ie", "pixelfed.ie"),
        ("pixelfed-jonak-org", "pixelfed.jonak.org"),
        ("pixelfed-judesign-vision", "pixelfed.judesign.vision"),
        ("pixelfed-keyboardvagabond-com", "pixelfed.keyboardvagabond.com"),
        ("pixelfed-kollektiviert-net", "pixelfed.kollektiviert.net"),
        ("pixelfed-larafernandes-com", "pixelfed.larafernandes.com"),
        ("pixelfed-lightnode-ru", "pixelfed.lightnode.ru"),
        ("pixelfed-louy-social", "pixelfed.louy.social"),
        ("pixelfed-lqx-net", "pixelfed.lqx.net"),
        ("pixelfed-lt", "pixelfed.lt"),
        ("pixelfed-mayer-rocks", "pixelfed.mayer.rocks"),
        ("pixelfed-mcodev-net", "pixelfed.mcodev.net"),
        ("pixelfed-mrak-at", "pixelfed.mrak.at"),
        ("pixelfed-mywire-org", "pixelfed.mywire.org"),
        ("pixelfed-netsi-xyz", "pixelfed.netsi.xyz"),
        ("pixelfed-netz-knoten-de", "pixelfed.netz-knoten.de"),
        ("pixelfed-nudecri-unicamp-br", "pixelfed.nudecri.unicamp.br"),
        ("pixelfed-nyc", "pixelfed.nyc"),
        ("pixelfed-omnibeans-xyz", "pixelfed.omnibeans.xyz"),
        ("pixelfed-one", "pixelfed.one"),
        ("pixelfed-openvuture-com", "pixelfed.openvuture.com"),
        ("pixelfed-ourheroandy-club", "pixelfed.ourheroandy.club"),
        ("pixelfed-pabst-me", "pixelfed.pabst.me"),
        ("pixelfed-pix-n-chill-fr", "pixelfed.pix-n-chill.fr"),
        ("pixelfed-pznc-org", "pixelfed.pznc.org"),
        ("pixelfed-rohlfshaus-de", "pixelfed.rohlfshaus.de"),
        ("pixelfed-ru", "pixelfed.ru"),
        ("pixelfed-sdmtube-fr", "pixelfed.sdmtube.fr"),
        ("pixelfed-slothlife-xyz", "pixelfed.slothlife.xyz"),
        ("pixelfed-spukweg-net", "pixelfed.spukweg.net"),
        ("pixelfed-stevex-online", "pixelfed.stevex.online"),
        ("pixelfed-techhangout-social", "pixelfed.techhangout.social"),
        ("pixelfed-tommydavids-synology-me", "pixelfed.tommydavids.synology.me"),
        ("pixelfed-tyb0-fr", "pixelfed.tyb0.fr"),
        ("pixelfed-unlug-ar", "pixelfed.unlug.ar"),
        ("pixelfed-verysocial-nl", "pixelfed.verysocial.nl"),
        ("pixelfed-wizrey-com", "pixelfed.wizrey.com"),
        ("pixelfed-yvees-ovh", "pixelfed.yvees.ovh"),
        ("pixelfeed-hopto-me", "pixelfeed.hopto.me"),
        ("pixelis-luisa-is", "pixelis.luisa.is"),
        ("pixels-brunner-ninja", "pixels.brunner.ninja"),
        ("pixels-gsi-li", "pixels.gsi.li"),
        ("pixels-moe", "pixels.moe"),
        ("pixels-notfeeling-social", "pixels.notfeeling.social"),
        ("pixels-stormgrass-com", "pixels.stormgrass.com"),
        ("pixey-org", "pixey.org"),
        ("pixfed-dead-brain-fr", "pixfed.dead-brain.fr"),
        ("pixl-fi", "pixl.fi"),
        ("pixtagram-me", "pixtagram.me"),
        ("posts-smalloaks-club", "posts.smalloaks.club"),
        ("px-filmfreedom-net", "px.filmfreedom.net"),
        ("px-signboard-fun", "px.signboard.fun"),
        ("px-tosk-in", "px.tosk.in"),
        ("pxfd-t-rg-ws", "pxfd.t-rg.ws"),
        ("pxl-azrak-io", "pxl.azrak.io"),
        ("pxl-mxhdr-net", "pxl.mxhdr.net"),
        ("pxl-nochiiverse-eu", "pxl.nochiiverse.eu"),
        ("pxl-t3ou4-com", "pxl.t3ou4.com"),
        ("pxlfed-de", "pxlfed.de"),
        ("pxlmo-com", "pxlmo.com"),
        ("scatto-social", "scatto.social"),
        ("scrim-social", "scrim.social"),
        ("shootingfilm-rocks", "shootingfilm.rocks"),
        ("sm-nf", "sm.nf"),
        ("social-beaumondephotography-com", "social.beaumondephotography.com"),
        ("social-gabisonntag-art", "social.gabisonntag.art"),
        ("social-minga-singers-de", "social.minga-singers.de"),
        ("social-photography", "social.photography"),
        ("social-streetcollective-leipzig-de", "social.streetcollective-leipzig.de"),
        ("social-vacik-at", "social.vacik.at"),
        ("social-vist-dev", "social.vist.dev"),
        ("sociall-se", "sociall.se"),
        ("staging1-pixelfed-au", "staging1.pixelfed.au"),
        ("streetphotography-social", "streetphotography.social"),
        ("test-freelens-social", "test.freelens.social"),
        ("visual-thedarph-com", "visual.thedarph.com"),
        ("weitwegfreun-de", "weitwegfreun.de"),
        ("woodwideweb-social", "woodwideweb.social"),
        ("zanqa-net", "zanqa.net"),
    ],
)
def test_pixelfed_instance_providers_use_lookup_api(provider_id, host):
    providers = {provider.metadata.id: provider for provider in builtin_providers()}
    provider = providers[provider_id]
    request = provider.build_request("alice")
    assert request.url == f"https://{host}/api/v1/accounts/lookup?acct=alice"
    assert provider.profile_url("alice") == f"https://{host}/alice"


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
    assert len(providers) == 1784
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
