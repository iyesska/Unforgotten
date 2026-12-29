from __future__ import annotations

from urllib.parse import quote

from unforgotten.core.models import ProbeRequest, ProviderMetadata, QueryMethod
from unforgotten.providers.base import StatusCodeProvider
from unforgotten.providers.catalog import _BROWSER_USER_AGENT

# Data-driven catalog of additional platforms that follow simple HTTP status
# semantics (200 = profile, 404 = missing). Rows are pipe-delimited:
#   id|Name|category|site_url|profile_url_template|flags
# Flags: "b" = send a browser User-Agent, anything after "!" = semicolon-separated
# 200-body markers that mean "profile does not exist".
CHUNK_DEVELOPMENT = """
gitlab-freedesktop|GitLab FreeDesktop|development|https://gitlab.freedesktop.org|https://gitlab.freedesktop.org/{username}|b
gitlab-gnome|GNOME GitLab|development|https://gitlab.gnome.org|https://gitlab.gnome.org/{username}|b
gitlab-archlinux|Arch Linux GitLab|development|https://gitlab.archlinux.org|https://gitlab.archlinux.org/{username}|b
gitlab-xfce|Xfce GitLab|development|https://gitlab.xfce.org|https://gitlab.xfce.org/{username}|b
gitlab-haskell|Haskell GitLab|development|https://gitlab.haskell.org|https://gitlab.haskell.org/{username}|b
gitlab-commonlisp|Common Lisp GitLab|development|https://gitlab.common-lisp.net|https://gitlab.common-lisp.net/{username}|b
savannah-gnu|GNU Savannah|development|https://savannah.gnu.org|https://savannah.gnu.org/users/{username}|b
savannah-nongnu|Non-GNU Savannah|development|https://savannah.nongnu.org|https://savannah.nongnu.org/users/{username}|b
notabug|NotABug|development|https://notabug.org|https://notabug.org/{username}|b
gitdisroot|Disroot Git|development|https://git.disroot.org|https://git.disroot.org/{username}|b
gitenvs|envs.net Git|development|https://git.envs.net|https://git.envs.net/{username}|b
codepen|CodePen|development|https://codepen.io|https://codepen.io/{username}|b
codesandbox|CodeSandbox|development|https://codesandbox.io|https://codesandbox.io/u/{username}|b
jsfiddle|JSFiddle|development|https://jsfiddle.net|https://jsfiddle.net/user/{username}/fiddles/|b
glitch|Glitch|development|https://glitch.com|https://glitch.com/@{username}|b
codesignal|CodeSignal|development|https://codesignal.com|https://app.codesignal.com/profile/{username}|b
spoj|SPOJ|development|https://www.spoj.com|https://www.spoj.com/users/{username}|b
topcoder|TopCoder|development|https://www.topcoder.com|https://www.topcoder.com/members/{username}|b
dmoj|DMOJ|development|https://dmoj.ca|https://dmoj.ca/user/{username}|b
cses|CSES|development|https://cses.fi|https://cses.fi/user/{username}|b
eolymp|E-olymp|development|https://www.e-olymp.com|https://www.e-olymp.com/en/users/{username}|b
frontendmentor|Frontend Mentor|development|https://www.frontendmentor.io|https://www.frontendmentor.io/profile/{username}|b
devchallenges|DevChallenges|development|https://devchallenges.io|https://devchallenges.io/profile/{username}|b
scrimba|Scrimba|development|https://scrimba.com|https://scrimba.com/@{username}|b
hexpm|Hex.pm|development|https://hex.pm|https://hex.pm/users/{username}|b
pubdev|Pub.dev|development|https://pub.dev|https://pub.dev/publishers/{username}/packages|b
hackage|Hackage|development|https://hackage.haskell.org|https://hackage.haskell.org/user/{username}|b
metacpan|MetaCPAN|development|https://metacpan.org|https://metacpan.org/author/{username}|b
anaconda|Anaconda|development|https://anaconda.org|https://anaconda.org/{username}|b
quay|Quay.io|development|https://quay.io|https://quay.io/user/{username}|b
puppetforge|Puppet Forge|development|https://forge.puppet.com|https://forge.puppet.com/{username}|b
gradleplugins|Gradle Plugin Portal|development|https://plugins.gradle.org|https://plugins.gradle.org/u/{username}|b
vscode-marketplace|VS Code Marketplace|development|https://marketplace.visualstudio.com|https://marketplace.visualstudio.com/publishers/{username}|b
aur|Arch User Repository|development|https://aur.archlinux.org|https://aur.archlinux.org/account/{username}|b
indiehackers|Indie Hackers|development|https://www.indiehackers.com|https://www.indiehackers.com/{username}|b
peerlist|Peerlist|development|https://peerlist.io|https://peerlist.io/{username}|b
polywork|Polywork|development|https://www.polywork.com|https://www.polywork.com/{username}|b
betalist|BetaList|development|https://betalist.com|https://betalist.com/@{username}|b
mirrorxyz|Mirror.xyz|development|https://mirror.xyz|https://mirror.xyz/{username}|b
repo-rs|Rust Repo|development|https://docs.rs|https://docs.rs/{username}|b
libhunt|LibHunt|development|https://www.libhunt.com|https://www.libhunt.com/@{username}|b
librariesio|Libraries.io|development|https://libraries.io|https://libraries.io/{username}|b
devpost|Devpost|development|https://devpost.com|https://devpost.com/{username}|b
hackaday|Hackaday.io|development|https://hackaday.io|https://hackaday.io/{username}|b
hackster|Hackster.io|development|https://www.hackster.io|https://www.hackster.io/{username}|b
thingiverse|Thingiverse|development|https://www.thingiverse.com|https://www.thingiverse.com/{username}/designs|b
printables|Printables|development|https://www.printables.com|https://www.printables.com/social/{username}/models|b
cults3d|Cults3D|development|https://cults3d.com|https://cults3d.com/en/users/{username}/creations|b
myminifactory|MyMiniFactory|development|https://www.myminifactory.com|https://www.myminifactory.com/users/{username}|b
sketchfab|Sketchfab|development|https://sketchfab.com|https://sketchfab.com/{username}|b
artstation|ArtStation|development|https://www.artstation.com|https://www.artstation.com/{username}|b
behance|Behance|development|https://www.behance.net|https://www.behance.net/{username}|b
devrant|DevRant|development|https://devrant.com|https://devrant.com/users/{username}|b
laracasts|Laracasts|development|https://laracasts.com|https://laracasts.com/@{username}|b
laravel|Laravel|development|https://laravel.io|https://laravel.io/user/{username}|b
djangopeople|Django People|development|https://people.djangoproject.com|https://people.djangoproject.com/{username}/|b
djangoforum|Django Forum|development|https://forum.djangoproject.com|https://forum.djangoproject.com/u/{username}|b
ocaml-discuss|OCaml Discuss|development|https://discuss.ocaml.org|https://discuss.ocaml.org/u/{username}|b
haskell-discuss|Haskell Discourse|development|https://discuss.haskell.org|https://discuss.haskell.org/u/{username}|b
clojureverse|ClojureVerse|development|https://clojureverse.org|https://clojureverse.org/u/{username}|b
jupyter-discuss|Jupyter Discourse|development|https://discuss.jupyter.org|https://discuss.jupyter.org/u/{username}|b
streamlit-discuss|Streamlit Discuss|development|https://discuss.streamlit.io|https://discuss.streamlit.io/u/{username}|b
plotly-community|Plotly Community|development|https://community.plotly.com|https://community.plotly.com/u/{username}|b
ray-discuss|Ray Discuss|development|https://discuss.ray.io|https://discuss.ray.io/u/{username}|b
kubernetes-discuss|Kubernetes Discuss|development|https://discuss.kubernetes.io|https://discuss.kubernetes.io/u/{username}|b
hashicorp-discuss|HashiCorp Discuss|development|https://discuss.hashicorp.com|https://discuss.hashicorp.com/u/{username}|b
neo4j-community|Neo4j Community|development|https://community.neo4j.com|https://community.neo4j.com/u/{username}|b
influx-community|InfluxData Community|development|https://community.influxdata.com|https://community.influxdata.com/u/{username}|b
nats-discuss|NATS Discuss|development|https://discuss.nats.io|https://discuss.nats.io/u/{username}|b
opensearch-forum|OpenSearch Forum|development|https://forum.opensearch.org|https://forum.opensearch.org/u/{username}|b
circleci-discuss|CircleCI Discuss|development|https://discuss.circleci.com|https://discuss.circleci.com/u/{username}|b
sonar-community|SonarSource Community|development|https://community.sonarsource.com|https://community.sonarsource.com/u/{username}|b
k6-community|k6 Community|development|https://community.k6.io|https://community.k6.io/u/{username}|b
checkmk-forum|Checkmk Forum|development|https://forum.checkmk.com|https://forum.checkmk.com/u/{username}|b
graylog-community|Graylog Community|development|https://community.graylog.org|https://community.graylog.org/u/{username}|b
traefik-community|Traefik Community|development|https://community.traefik.io|https://community.traefik.io/u/{username}|b
caddy-community|Caddy Community|development|https://caddy.community|https://caddy.community/u/{username}|b
zerotier-discuss|ZeroTier Discuss|development|https://discuss.zerotier.com|https://discuss.zerotier.com/u/{username}|b
ipfs-discuss|IPFS Discuss|development|https://discuss.ipfs.tech|https://discuss.ipfs.tech/u/{username}|b
headscale-discuss|Headscale Discuss|development|https://discuss.headscale.net|https://discuss.headscale.net/u/{username}|b
cloudron-forum|Cloudron Forum|development|https://forum.cloudron.io|https://forum.cloudron.io/u/{username}|b
yunohost-forum|YunoHost Forum|development|https://forum.yunohost.org|https://forum.yunohost.org/u/{username}|b
start9-community|Start9 Community|development|https://community.start9.com|https://community.start9.com/u/{username}|b
lxc-discuss|Linux Containers Forum|development|https://discuss.linuxcontainers.org|https://discuss.linuxcontainers.org/u/{username}|b
rockylinux-forum|Rocky Linux Forum|development|https://forums.rockylinux.org|https://forums.rockylinux.org/u/{username}|b
almalinux-forum|AlmaLinux Forum|development|https://forums.almalinux.org|https://forums.almalinux.org/u/{username}|b
opensuse-forum|openSUSE Forum|development|https://forums.opensuse.org|https://forums.opensuse.org/u/{username}|b
manjaro-forum|Manjaro Forum|development|https://forum.manjaro.org|https://forum.manjaro.org/u/{username}|b
qubes-forum|Qubes OS Forum|development|https://forum.qubes-os.org|https://forum.qubes-os.org/u/{username}|b
openwrt-forum|OpenWrt Forum|development|https://forum.openwrt.org|https://forum.openwrt.org/u/{username}|b
ubuntu-discourse|Ubuntu Discourse|development|https://discourse.ubuntu.com|https://discourse.ubuntu.com/u/{username}|b
puri-forum|Purism Forum|development|https://forums.puri.sm|https://forums.puri.sm/u/{username}|b
vyos-forum|VyOS Forum|development|https://forum.vyos.io|https://forum.vyos.io/u/{username}|b
turris-forum|Turris Forum|development|https://forum.turris.cz|https://forum.turris.cz/u/{username}|b
mattermost-forum|Mattermost Forum|development|https://forum.mattermost.com|https://forum.mattermost.com/u/{username}|b
nodebb-community|NodeBB Community|development|https://community.nodebb.org|https://community.nodebb.org/user/{username}|b
discourse-framework|Framework Community|development|https://community.frame.work|https://community.frame.work/u/{username}|b
blender-discuss|Blender Developers|development|https://discuss.blender.org|https://discuss.blender.org/u/{username}|b
umbraco-forum|Umbraco Forum|development|https://our.umbraco.com|https://our.umbraco.com/member/{username}|b
dev-community|Salesforce Trailblazer|development|https://www.salesforce.com|https://www.salesforce.com/trailblazer/{username}|b
sap-community|SAP Community|development|https://people.sap.com|https://people.sap.com/{username}|b
microsoft-learn|Microsoft Learn|development|https://learn.microsoft.com|https://learn.microsoft.com/en-us/users/{username}|b
swift-forum|Swift Forums|development|https://forums.swift.org|https://forums.swift.org/u/{username}|b
dart-community|Dart Community|development|https://community.dart.dev|https://community.dart.dev/u/{username}|b
elixir-forum|Elixir Forum|development|https://forum.elixirforum.com|https://forum.elixirforum.com/u/{username}|b
erlang-forum|Erlang Forums|development|https://erlangforums.com|https://erlangforums.com/u/{username}|b
ziggit|Ziggit|development|https://ziggit.dev|https://ziggit.dev/u/{username}|b
pypi-user|PyPI User|development|https://pypi.org|https://pypi.org/user/{username}|b
packagist-user|Packagist User|development|https://packagist.org|https://packagist.org/users/{username}|b
copr|Fedora Copr|development|https://copr.fedorainfracloud.org|https://copr.fedorainfracloud.org/coprs/{username}|b
codeberg-org|Codeberg Org|development|https://codeberg.org|https://codeberg.org/{username}/repositories|b
huggingface-spaces|Hugging Face Spaces|development|https://huggingface.co|https://huggingface.co/{username}/spaces|b
"""

CHUNK_SOCIAL = """
tumblr|Tumblr|social|https://www.tumblr.com|https://{username}.tumblr.com|b
livejournal|LiveJournal|social|https://www.livejournal.com|https://{username}.livejournal.com|b
dreamwidth|Dreamwidth|social|https://www.dreamwidth.org|https://{username}.dreamwidth.org|b
plurk|Plurk|social|https://www.plurk.com|https://www.plurk.com/{username}|b
odnoklassniki|Odnoklassniki|social|https://ok.ru|https://ok.ru/{username}|b
mailru|Mail.ru My World|social|https://my.mail.ru|https://my.mail.ru/{username}|b
flickr|Flickr|social|https://www.flickr.com|https://www.flickr.com/photos/{username}|b
imgur|Imgur|social|https://imgur.com|https://imgur.com/user/{username}|b
photobucket|Photobucket|social|https://photobucket.com|https://photobucket.com/user/{username}|b
500px|500px|social|https://500px.com|https://500px.com/p/{username}|b
unsplash|Unsplash|social|https://unsplash.com|https://unsplash.com/@{username}|b
pexels|Pexels|social|https://www.pexels.com|https://www.pexels.com/@{username}/|b
smugmug|SmugMug|social|https://www.smugmug.com|https://{username}.smugmug.com|b
eyeem|EyeEm|social|https://www.eyeem.com|https://www.eyeem.com/u/{username}|b
youpic|YouPic|social|https://youpic.com|https://youpic.com/photographer/{username}|b
viewbug|ViewBug|social|https://www.viewbug.com|https://www.viewbug.com/member/{username}|b
beacons|Beacons|social|https://beacons.ai|https://beacons.ai/{username}|b
biolink|Bio.link|social|https://bio.link|https://bio.link/{username}|b
soloto|Solo.to|social|https://solo.to|https://solo.to/{username}|b
allmylinks|AllMyLinks|social|https://allmylinks.com|https://allmylinks.com/{username}|b
lnkbio|Lnk.bio|social|https://lnk.bio|https://lnk.bio/{username}|b
milkshake|Milkshake|social|https://milkshake.app|https://milkshake.app/{username}|b
tapbio|Tap.bio|social|https://tap.bio|https://tap.bio/@{username}|b
carrd|Carrd|social|https://carrd.co|https://{username}.carrd.co|b
cargocollective|Cargo Collective|social|https://cargocollective.com|https://{username}.cargocollective.com|b
carbonmade|Carbonmade|social|https://www.carbonmade.com|https://{username}.carbonmade.com|b
webflow|Webflow|social|https://webflow.com|https://{username}.webflow.io|b
wordpress-com|WordPress.com|social|https://wordpress.com|https://{username}.wordpress.com|b
blogspot|Blogspot|social|https://www.blogger.com|https://{username}.blogspot.com|b
bearblog|Bear Blog|social|https://bearblog.dev|https://{username}.bearblog.dev|b
microblog|Micro.blog|social|https://micro.blog|https://{username}.micro.blog|b
mataroa|Mataroa|social|https://mataroa.blog|https://{username}.mataroa.blog|b
blot|Blot|social|https://blot.im|https://{username}.blot.im|b
squidoo|Squidoo|social|https://www.squidoo.com|https://www.squidoo.com/{username}|b
hubpages|HubPages|social|https://hubpages.com|https://hubpages.com/@{username}|b
vocal|Vocal Media|social|https://vocal.media|https://vocal.media/authors/{username}|b
muckrack|Muck Rack|social|https://muckrack.com|https://muckrack.com/{username}|b
substack-notes|Substack Notes|social|https://substack.com|https://substack.com/@{username}|b
kofi|Ko-fi|social|https://ko-fi.com|https://ko-fi.com/{username}|b
buymeacoffee|Buy Me a Coffee|social|https://www.buymeacoffee.com|https://www.buymeacoffee.com/{username}|b
tipeee|Tipeee|social|https://en.tipeee.com|https://en.tipeee.com/{username}|b
kickstarter|Kickstarter|social|https://www.kickstarter.com|https://www.kickstarter.com/profile/{username}|b
paypal-me|PayPal.Me|social|https://www.paypal.com|https://www.paypal.com/paypalme/{username}|b
venmo|Venmo|social|https://venmo.com|https://venmo.com/u/{username}|b
cashapp|Cash App|social|https://cash.app|https://cash.app/${username}|b
revolut|Revolut|social|https://revolut.me|https://revolut.me/{username}|b
wise|Wise|social|https://wise.com|https://wise.com/pay/me/{username}|b
monzo|Monzo|social|https://monzo.me|https://monzo.me/{username}|b
kik|Kik|social|https://kik.me|https://kik.me/{username}|b
revolt|Revolt|social|https://revolt.chat|https://revolt.chat/@{username}|b
fosstodon|Fosstodon|social|https://fosstodon.org|https://fosstodon.org/@{username}|b
hachyderm|Hachyderm|social|https://hachyderm.io|https://hachyderm.io/@{username}|b
infosec-exchange|Infosec.exchange|social|https://infosec.exchange|https://infosec.exchange/@{username}|b
techhub-social|Techhub.social|social|https://techhub.social|https://techhub.social/@{username}|b
mas-to|mas.to|social|https://mas.to|https://mas.to/@{username}|b
mastodon-online|mastodon.online|social|https://mastodon.online|https://mastodon.online/@{username}|b
lemmy-ee|Lemmy.ee|social|https://lemmy.ee|https://lemmy.ee/u/{username}|b
kbin-social|kbin.social|social|https://kbin.social|https://kbin.social/u/{username}|b
mbin|Mbin|social|https://fedia.io|https://fedia.io/u/{username}|b
beitrag|Beitrag|social|https://beitrag.io|https://beitrag.io/u/{username}|b
trustcafe|Trust Cafe|social|https://www.trustcafe.io|https://www.trustcafe.io/en/user/{username}|b
threads-net|Threads|social|https://www.threads.net|https://www.threads.net/@{username}|b
spoutible|Spoutible|social|https://spoutible.com|https://spoutible.com/{username}|b
post-news|Post|social|https://post.news|https://post.news/@{username}|b
cohost|Cohost|social|https://cohost.org|https://cohost.org/{username}|b
pillowfort|Pillowfort|social|https://www.pillowfort.social|https://www.pillowfort.social/{username}|b
aminoapps|Amino Apps|social|https://aminoapps.com|https://aminoapps.com/u/{username}|b
tellonym|Tellonym|social|https://tellonym.me|https://tellonym.me/{username}|b
askfm|Ask.fm|social|https://ask.fm|https://ask.fm/{username}|b
curiouscat|Curious Cat|social|https://curiouscat.live|https://curiouscat.live/{username}|b
ngl|NGL|social|https://ngl.link|https://ngl.link/{username}|b
whisper|Whisper|social|https://whisper.sh|https://whisper.sh/{username}|b
sayat|Sayat|social|https://sayat.me|https://sayat.me/{username}|b
saraha|Sarahah|social|https://saraha.me|https://saraha.me/{username}|b
"""

CHUNK_GAMING = """
faceit|FACEIT|gaming|https://www.faceit.com|https://www.faceit.com/en/players/{username}|b
curseforge|CurseForge|gaming|https://www.curseforge.com|https://www.curseforge.com/members/{username}/projects|b
indiedb|IndieDB|gaming|https://www.indiedb.com|https://www.indiedb.com/members/{username}|b
moddb|ModDB|gaming|https://www.moddb.com|https://www.moddb.com/members/{username}|b
gamejolt|Game Jolt|gaming|https://gamejolt.com|https://gamejolt.com/@{username}|b
kongregate|Kongregate|gaming|https://www.kongregate.com|https://www.kongregate.com/accounts/{username}|b
newgrounds|Newgrounds|gaming|https://www.newgrounds.com|https://{username}.newgrounds.com|b
armorgames|Armor Games|gaming|https://armorgames.com|https://armorgames.com/user/{username}|b
boardgamegeek|BoardGameGeek|gaming|https://boardgamegeek.com|https://boardgamegeek.com/user/{username}|b
psnprofiles|PSNProfiles|gaming|https://psnprofiles.com|https://psnprofiles.com/{username}|b
exophase|Exophase|gaming|https://www.exophase.com|https://www.exophase.com/user/{username}/|b
trueachievements|TrueAchievements|gaming|https://www.trueachievements.com|https://www.trueachievements.com/gamer/{username}|b
gamefaqs|GameFAQs|gaming|https://gamefaqs.gamespot.com|https://gamefaqs.gamespot.com/user/{username}|b
backloggd|Backloggd|gaming|https://backloggd.com|https://backloggd.com/u/{username}/|b
howlongtobeat|HowLongToBeat|gaming|https://howlongtobeat.com|https://howlongtobeat.com/user/{username}|b
opgg|OP.GG|gaming|https://www.op.gg|https://www.op.gg/summoners/na/{username}|b
dotabuff|Dotabuff|gaming|https://www.dotabuff.com|https://www.dotabuff.com/players/{username}|b
ltracker|LoL Tracker|gaming|https://tracker.gg|https://tracker.gg/lol/profile/riot/{username}|b
xboxgamertag|Xbox Gamertag|gaming|https://xboxgamertag.com|https://xboxgamertag.com/search/{username}|b
fortnitetracker|Fortnite Tracker|gaming|https://fortnitetracker.com|https://fortnitetracker.com/profile/all/{username}|b
apex-tracking|Apex Tracker|gaming|https://apex.tracker.gg|https://apex.tracker.gg/apex/profile/origin/{username}/overview|b
hltv|HLTV|gaming|https://www.hltv.org|https://www.hltv.org/profile/{username}|b
esl|ESL Play|gaming|https://play.eslgaming.com|https://play.eslgaming.com/player/{username}|b
fivem|FiveM|gaming|https://forum.cfx.re|https://forum.cfx.re/u/{username}|b
minecraft-forum|Minecraft Forum|gaming|https://www.minecraftforum.net|https://www.minecraftforum.net/members/{username}|b
spigotmc|SpigotMC|gaming|https://www.spigotmc.org|https://www.spigotmc.org/members/{username}|b
bukkit|Bukkit|gaming|https://bukkit.org|https://bukkit.org/members/{username}|b
planetminecraft|Planet Minecraft|gaming|https://www.planetminecraft.com|https://www.planetminecraft.com/member/{username}|b
itchio-user|itch.io User|gaming|https://{username}.itch.io|https://{username}.itch.io|b
pokemonshowdown|Pokemon Showdown|gaming|https://pokemonshowdown.com|https://pokemonshowdown.com/users/{username}|b
smogon|Smogon|gaming|https://www.smogon.com|https://www.smogon.com/forums/members/{username}|b
warcraftlogs|Warcraft Logs|gaming|https://www.warcraftlogs.com|https://www.warcraftlogs.com/character/{username}|b
raiderio|Raider.IO|gaming|https://raider.io|https://raider.io/characters/us/{username}|b
lolprofile|League of Graphs|gaming|https://www.leagueofgraphs.com|https://www.leagueofgraphs.com/summoner/na/{username}|b
destinytracker|Destiny Tracker|gaming|https://destinytracker.com|https://destinytracker.com/destiny2/player/{username}|b
rocketleague|Rocket League Tracker|gaming|https://rocketleague.tracker.network|https://rocketleague.tracker.network/rocket-league/profile/steam/{username}|b
simtropolis|Simtropolis|gaming|https://community.simtropolis.com|https://community.simtropolis.com/profile/{username}/|b
swtor|SWTOR|gaming|https://www.swtor.com|https://www.swtor.com/user/{username}|b
humblebundle|Humble Bundle|gaming|https://www.humblebundle.com|https://www.humblebundle.com/users/{username}|b
gog|GOG|gaming|https://www.gog.com|https://www.gog.com/u/{username}|b
epicgames|Epic Games|gaming|https://www.epicgames.com|https://www.epicgames.com/account/{username}|b
ubisoft|Ubisoft|gaming|https://ubisoft.com|https://ubisoft.com/en-us/user/{username}|b
blizzard|Blizzard|gaming|https://us.forums.blizzard.com|https://us.forums.blizzard.com/en/us/u/{username}|b
trionworlds|Gamigo|gaming|https://www.gamigo.com|https://www.gamigo.com/user/{username}|b
nexusmods|Nexus Mods|gaming|https://forums.nexusmods.com|https://forums.nexusmods.com/profile/{username}/|b
gamebanana|GameBanana|gaming|https://gamebanana.com|https://gamebanana.com/members/{username}|b
vgmdb|VGMdb|gaming|https://vgmdb.net|https://vgmdb.net/user/{username}|b
giantbomb|Giant Bomb|gaming|https://www.giantbomb.com|https://www.giantbomb.com/profile/{username}|b
mobygames|MobyGames|gaming|https://www.mobygames.com|https://www.mobygames.com/user/{username}|b
steamgifts|SteamGifts|gaming|https://www.steamgifts.com|https://www.steamgifts.com/user/{username}|b
"""

CHUNK_CREATIVE = """
slideshare|SlideShare|creative|https://www.slideshare.net|https://www.slideshare.net/{username}|b
issuu|Issuu|creative|https://issuu.com|https://issuu.com/{username}|b
scribd|Scribd|creative|https://www.scribd.com|https://www.scribd.com/{username}|b
artfol|Artfol|creative|https://www.artfol.co|https://www.artfol.co/@{username}|b
cara|Cara|creative|https://cara.app|https://cara.app/{username}|b
pixiv|Pixiv|creative|https://www.pixiv.net|https://www.pixiv.net/users/{username}|b
pixiv-fanbox|Pixiv Fanbox|creative|https://www.fanbox.cc|https://www.fanbox.cc/@{username}|b
skeb|Skeb|creative|https://skeb.jp|https://skeb.jp/@{username}|b
inprnt|INPRNT|creative|https://www.inprnt.com|https://www.inprnt.com/gallery/{username}/|b
society6|Society6|creative|https://society6.com|https://society6.com/{username}|b
redbubble|Redbubble|creative|https://www.redbubble.com|https://www.redbubble.com/people/{username}/shop|b
teepublic|TeePublic|creative|https://www.teepublic.com|https://www.teepublic.com/user/{username}|b
threadless|Threadless|creative|https://www.threadless.com|https://www.threadless.com/@{username}|b
designbyhumans|Design By Humans|creative|https://www.designbyhumans.com|https://www.designbyhumans.com/shop/{username}/|b
zazzle|Zazzle|creative|https://www.zazzle.com|https://www.zazzle.com/store/{username}|b
cafepress|CafePress|creative|https://www.cafepress.com|https://www.cafepress.com/{username}|b
opensea|OpenSea|creative|https://opensea.io|https://opensea.io/{username}|b
foundation|Foundation|creative|https://foundation.app|https://foundation.app/@{username}|b
superrare|SuperRare|creative|https://superrare.com|https://superrare.com/{username}|b
rarible|Rarible|creative|https://rarible.com|https://rarible.com/{username}|b
objkt|Objkt|creative|https://objkt.com|https://objkt.com/users/{username}|b
zora|Zora|creative|https://zora.co|https://zora.co/@{username}|b
deviantart-user|DeviantArt User|creative|https://www.deviantart.com|https://www.deviantart.com/{username}/gallery|b
furaffinity|FurAffinity|creative|https://www.furaffinity.net|https://www.furaffinity.net/user/{username}|b
e621|e621|creative|https://e621.net|https://e621.net/users/{username}|b
inkbunny|InkBunny|creative|https://inkbunny.net|https://inkbunny.net/{username}|b
sofurry|SoFurry|creative|https://www.sofurry.com|https://www.sofurry.com/{username}|b
saatchiart|Saatchi Art|creative|https://www.saatchiart.com|https://www.saatchiart.com/{username}|b
fineartamerica|Fine Art America|creative|https://fineartamerica.com|https://fineartamerica.com/profiles/{username}|b
artpal|ArtPal|creative|https://www.artpal.com|https://www.artpal.com/{username}|b
artmajeur|Artmajeur|creative|https://www.artmajeur.com|https://www.artmajeur.com/en/{username}|b
artsper|Artsper|creative|https://www.artsper.com|https://www.artsper.com/en/{username}|b
bluethumb|Bluethumb|creative|https://bluethumb.com.au|https://bluethumb.com.au/{username}|b
comicfury|ComicFury|creative|https://comicfury.com|https://comicfury.com/profile.php?username={username}|b
webtoon|WEBTOON|creative|https://www.webtoons.com|https://www.webtoons.com/en/creator/{username}|b
globalcomix|GlobalComix|creative|https://globalcomix.com|https://globalcomix.com/u/{username}|b
artbreeder|Artbreeder|creative|https://www.artbreeder.com|https://www.artbreeder.com/{username}|b
nightcafe|NightCafe|creative|https://creator.nightcafe.studio|https://creator.nightcafe.studio/u/{username}|b
civitai|Civitai|creative|https://civitai.com|https://civitai.com/user/{username}|b
krea|Krea|creative|https://www.krea.ai|https://www.krea.ai/@{username}|b
tensor-art|Tensor.Art|creative|https://tensor.art|https://tensor.art/u/{username}|b
promptbase|PromptBase|creative|https://promptbase.com|https://promptbase.com/profile/{username}|b
dribbble-extra|Dribbble Shots|creative|https://dribbble.com|https://dribbble.com/{username}/shots|b
behance-extra|Behance Projects|creative|https://www.behance.net|https://www.behance.net/{username}/projects|b
soundbetter|SoundBetter|creative|https://soundbetter.com|https://soundbetter.com/profiles/{username}|b
reverbnation|ReverbNation|creative|https://www.reverbnation.com|https://www.reverbnation.com/{username}|b
audiomack|Audiomack|creative|https://audiomack.com|https://audiomack.com/{username}|b
bandcamp|Bandcamp|creative|https://bandcamp.com|https://{username}.bandcamp.com|b
lastfm|Last.fm|creative|https://www.last.fm|https://www.last.fm/user/{username}|b
discogs|Discogs|creative|https://www.discogs.com|https://www.discogs.com/user/{username}|b
rateyourmusic|Rate Your Music|creative|https://rateyourmusic.com|https://rateyourmusic.com/~{username}|b
albumoftheyear|Album of the Year|creative|https://www.albumoftheyear.org|https://www.albumoftheyear.org/user/{username}/|b
genius|Genius|creative|https://genius.com|https://genius.com/{username}|b
songkick|Songkick|creative|https://www.songkick.com|https://www.songkick.com/users/{username}|b
setlistfm|setlist.fm|creative|https://www.setlist.fm|https://www.setlist.fm/user/{username}|b
concertarchives|Concert Archives|creative|https://www.concertarchives.org|https://www.concertarchives.org/users/{username}|b
beatstars|BeatStars|creative|https://www.beatstars.com|https://www.beatstars.com/{username}|b
airbit|Airbit|creative|https://airbit.com|https://airbit.com/{username}|b
splice|Splice|creative|https://splice.com|https://splice.com/{username}|b
soundclick|SoundClick|creative|https://www.soundclick.com|https://www.soundclick.com/{username}|b
bandlab|BandLab|creative|https://www.bandlab.com|https://www.bandlab.com/{username}|b
jamendo|Jamendo|creative|https://www.jamendo.com|https://www.jamendo.com/artist/{username}|b
ultimate-guitar|Ultimate Guitar|creative|https://www.ultimate-guitar.com|https://www.ultimate-guitar.com/user/{username}|b
"""

CHUNK_VIDEO = """
dailymotion|Dailymotion|video|https://www.dailymotion.com|https://www.dailymotion.com/{username}|b
odysee|Odysee|video|https://odysee.com|https://odysee.com/@{username}|b
rumble|Rumble|video|https://rumble.com|https://rumble.com/user/{username}|b
bitchute|BitChute|video|https://www.bitchute.com|https://www.bitchute.com/channel/{username}/|b
trovo|Trovo|video|https://trovo.live|https://trovo.live/s/{username}|b
loom|Loom|video|https://www.loom.com|https://www.loom.com/@{username}|b
skillshare|Skillshare|video|https://www.skillshare.com|https://www.skillshare.com/en/profile/{username}|b
udemy|Udemy|video|https://www.udemy.com|https://www.udemy.com/user/{username}/|b
pluralsight|Pluralsight|video|https://www.pluralsight.com|https://www.pluralsight.com/profile/{username}|b
treehouse|Treehouse|video|https://teamtreehouse.com|https://teamtreehouse.com/{username}|b
picarto|Picarto|video|https://picarto.tv|https://picarto.tv/{username}|b
joysticktv|Joystick TV|video|https://joystick.tv|https://joystick.tv/u/{username}|b
stripchat|Stripchat|video|https://stripchat.com|https://stripchat.com/{username}|b
chaturbate|Chaturbate|video|https://chaturbate.com|https://chaturbate.com/{username}/|b
bongacams|BongaCams|video|https://bongacams.com|https://bongacams.com/{username}|b
cam4|CAM4|video|https://www.cam4.com|https://www.cam4.com/{username}|b
myfreecams|MyFreeCams|video|https://www.myfreecams.com|https://www.myfreecams.com/{username}|b
livejasmin|LiveJasmin|video|https://www.livejasmin.com|https://www.livejasmin.com/en/performer/{username}|b
onlyfans|OnlyFans|video|https://onlyfans.com|https://onlyfans.com/{username}|b
fansly|Fansly|video|https://fansly.com|https://fansly.com/{username}|b
fanvue|Fanvue|video|https://www.fanvue.com|https://www.fanvue.com/{username}|b
loyalfans|LoyalFans|video|https://www.loyalfans.com|https://www.loyalfans.com/{username}|b
manyvids|ManyVids|video|https://www.manyvids.com|https://www.manyvids.com/Profile/{username}|b
clips4sale|Clips4Sale|video|https://www.clips4sale.com|https://www.clips4sale.com/store/{username}|b
iwantclips|IWantClips|video|https://iwantclips.com|https://iwantclips.com/store/{username}|b
pornhub|Pornhub|video|https://www.pornhub.com|https://www.pornhub.com/users/{username}|b
xvideos|XVideos|video|https://www.xvideos.com|https://www.xvideos.com/profiles/{username}|b
xhamster|xHamster|video|https://xhamster.com|https://xhamster.com/users/{username}|b
redtube|RedTube|video|https://www.redtube.com|https://www.redtube.com/users/{username}|b
youporn|YouPorn|video|https://www.youporn.com|https://www.youporn.com/users/{username}|b
spankbang|SpankBang|video|https://spankbang.com|https://spankbang.com/{username}|b
eporner|EPORNER|video|https://www.eporner.com|https://www.eporner.com/profile/{username}|b
"""

CHUNK_BLOGGING = """
substack-extra|Substack Profile|blogging|https://substack.com|https://substack.com/profile/{username}|b
microblog-extra|Micro.blog Profile|blogging|https://micro.blog|https://micro.blog/{username}|b
feedly|Feedly|blogging|https://feedly.com|https://feedly.com/i/discover/sources/search/feed/https://{username}.com|b
inoreader|Inoreader|blogging|https://www.inoreader.com|https://www.inoreader.com/stream/user/{username}|b
newsblur|NewsBlur|blogging|https://www.newsblur.com|https://www.newsblur.com/social/profile/{username}|b
theoldreader|The Old Reader|blogging|https://theoldreader.com|https://theoldreader.com/profile/{username}|b
bloglovin|Bloglovin'|blogging|https://www.bloglovin.com|https://www.bloglovin.com/@{username}|b
blogger-extra|Blogger Profile|blogging|https://www.blogger.com|https://www.blogger.com/profile/{username}/|b
paragraph|Paragraph|blogging|https://paragraph.xyz|https://paragraph.xyz/@{username}|b
steemit|Steemit|blogging|https://steemit.com|https://steemit.com/@{username}|b
hiveblog|Hive|blogging|https://hive.blog|https://hive.blog/@{username}|b
blurt|Blurt|blogging|https://blurt.blog|https://blurt.blog/@{username}|b
ecency|Ecency|blogging|https://ecency.com|https://ecency.com/@{username}|b
peakd|PeakD|blogging|https://peakd.com|https://peakd.com/@{username}|b
publish0x|Publish0x|blogging|https://www.publish0x.com|https://www.publish0x.com/@{username}|b
readcash|Read.cash|blogging|https://read.cash|https://read.cash/@{username}|b
"""

CHUNK_KNOWLEDGE = """
goodreads|Goodreads|knowledge|https://www.goodreads.com|https://www.goodreads.com/{username}|b
librarything|LibraryThing|knowledge|https://www.librarything.com|https://www.librarything.com/profile/{username}|b
letterboxd|Letterboxd|knowledge|https://letterboxd.com|https://letterboxd.com/{username}/|b
trakt|Trakt|knowledge|https://trakt.tv|https://trakt.tv/users/{username}|b
serializd|Serializd|knowledge|https://www.serializd.com|https://www.serializd.com/user/{username}/profile|b
archiveofourown|Archive of Our Own|knowledge|https://archiveofourown.org|https://archiveofourown.org/users/{username}/profile|b
fanfiction|FanFiction.net|knowledge|https://www.fanfiction.net|https://www.fanfiction.net/~{username}|b
fictionpress|FictionPress|knowledge|https://www.fictionpress.com|https://www.fictionpress.com/~{username}|b
scribblehub|ScribbleHub|knowledge|https://www.scribblehub.com|https://www.scribblehub.com/profile/{username}/|b
royalroad|Royal Road|knowledge|https://www.royalroad.com|https://www.royalroad.com/profile/{username}|b
webnovel|WebNovel|knowledge|https://www.webnovel.com|https://www.webnovel.com/profile/{username}|b
literal|Literal|knowledge|https://literal.club|https://literal.club/{username}|b
hardcover|Hardcover|knowledge|https://hardcover.app|https://hardcover.app/@{username}|b
bookwyrm|BookWyrm|knowledge|https://bookwyrm.social|https://bookwyrm.social/user/{username}|b
wikidot|Wikidot|knowledge|https://www.wikidot.com|https://www.wikidot.com/user:info/{username}|b
fandom|Fandom|knowledge|https://www.fandom.com|https://www.fandom.com/u/{username}|b
imdb|IMDb|knowledge|https://www.imdb.com|https://www.imdb.com/user/{username}|b
themoviedb|The Movie Database|knowledge|https://www.themoviedb.org|https://www.themoviedb.org/u/{username}|b
thetvdb|TheTVDB|knowledge|https://thetvdb.com|https://thetvdb.com/user/{username}|b
trakt-extra|Trakt Profile|knowledge|https://trakt.tv|https://trakt.tv/users/{username}/stats|b
goodreads-author|Goodreads Author|knowledge|https://www.goodreads.com|https://www.goodreads.com/author/show/{username}|b
librivox|LibriVox|knowledge|https://librivox.org|https://librivox.org/reader/{username}|b
okcupid|OkCupid|knowledge|https://www.okcupid.com|https://www.okcupid.com/profile/{username}|b
mathoverflow|MathOverflow|knowledge|https://mathoverflow.net|https://mathoverflow.net/users/{username}|b
"""

CHUNK_FINANCE = """
stocktwits|StockTwits|finance|https://stocktwits.com|https://stocktwits.com/{username}|b
seekingalpha|Seeking Alpha|finance|https://seekingalpha.com|https://seekingalpha.com/user/{username}|b
bogleheads|Bogleheads|finance|https://www.bogleheads.org|https://www.bogleheads.org/forum/memberlist.php?username={username}|b
kalshi|Kalshi|finance|https://kalshi.com|https://kalshi.com/@{username}|b
polymarket|Polymarket|finance|https://polymarket.com|https://polymarket.com/@{username}|b
manifold|Manifold Markets|finance|https://manifold.markets|https://manifold.markets/{username}|b
predictit|PredictIt|finance|https://www.predictit.org|https://www.predictit.org/profile/{username}|b
metaculus|Metaculus|finance|https://www.metaculus.com|https://www.metaculus.com/accounts/profile/{username}/|b
etherscan|Etherscan|finance|https://etherscan.io|https://etherscan.io/address/{username}|b
bscscan|BscScan|finance|https://bscscan.com|https://bscscan.com/address/{username}|b
polygonscan|PolygonScan|finance|https://polygonscan.com|https://polygonscan.com/address/{username}|b
solscan|Solscan|finance|https://solscan.io|https://solscan.io/account/{username}|b
debank|DeBank|finance|https://debank.com|https://debank.com/profile/{username}|b
zapper|Zapper|finance|https://zapper.xyz|https://zapper.xyz/account/{username}|b
zerion|Zerion|finance|https://zerion.io|https://zerion.io/{username}|b
coingecko|CoinGecko|finance|https://www.coingecko.com|https://www.coingecko.com/en/coins/{username}|b
coinmarketcap|CoinMarketCap|finance|https://coinmarketcap.com|https://coinmarketcap.com/community/profile/{username}/|b
cryptocompare|CryptoCompare|finance|https://min-api.cryptocompare.com|https://www.cryptocompare.com/profile/{username}|b
messari|Messari|finance|https://messari.io|https://messari.io/contributors/{username}|b
glassnode|Glassnode|finance|https://glassnode.com|https://glassnode.com/@{username}|b
nansen|Nansen|finance|https://www.nansen.ai|https://www.nansen.ai/@{username}|b
arkham|Arkham|finance|https://intel.arkm.com|https://intel.arkm.com/explorer/entity/{username}|b
opensea-creator|OpenSea Creators|finance|https://opensea.io|https://opensea.io/creator/{username}|b
stockanalysis|Stock Analysis|finance|https://stockanalysis.com|https://stockanalysis.com/author/{username}/|b
bitcointalk|BitcoinTalk|finance|https://bitcointalk.org|https://bitcointalk.org/index.php?action=profile;user={username}|b
coindesk|CoinDesk|finance|https://www.coindesk.com|https://www.coindesk.com/author/{username}/|b
cointelegraph|Cointelegraph|finance|https://cointelegraph.com|https://cointelegraph.com/authors/{username}|b
"""

CHUNK_EDUCATION = """
khanacademy|Khan Academy|education|https://www.khanacademy.org|https://www.khanacademy.org/profile/{username}/|b
coursera|Coursera|education|https://www.coursera.org|https://www.coursera.org/user/{username}|b
edx|edX|education|https://www.edx.org|https://www.edx.org/u/{username}|b
udacity|Udacity|education|https://www.udacity.com|https://www.udacity.com/user/{username}|b
futurelearn|FutureLearn|education|https://www.futurelearn.com|https://www.futurelearn.com/profiles/{username}|b
stepik|Stepik|education|https://stepik.org|https://stepik.org/users/{username}|b
brilliant|Brilliant|education|https://brilliant.org|https://brilliant.org/profile/{username}/|b
skillshare-extra|Skillshare Profile|education|https://www.skillshare.com|https://www.skillshare.com/@{username}|b
domestika|Domestika|education|https://www.domestika.org|https://www.domestika.org/en/{username}|b
academia|Academia.edu|education|https://independent.academia.edu|https://independent.academia.edu/{username}|b
researchgate|ResearchGate|education|https://www.researchgate.net|https://www.researchgate.net/profile/{username}|b
orcid|ORCID|education|https://orcid.org|https://orcid.org/{username}|b
google-scholar|Google Scholar|education|https://scholar.google.com|https://scholar.google.com/citations?user={username}|b
osf|OSF|education|https://osf.io|https://osf.io/{username}/|b
dataworld|data.world|education|https://data.world|https://data.world/{username}|b
tableau-public|Tableau Public|education|https://public.tableau.com|https://public.tableau.com/app/profile/{username}|b
plotly|Plotly Chart Studio|education|https://plotly.com|https://plotly.com/~{username}|b
datacamp|DataCamp|education|https://www.datacamp.com|https://www.datacamp.com/profile/{username}|b
udemy-instructor|Udemy Instructor|education|https://www.udemy.com|https://www.udemy.com/user/{username}/#instructor|b
teachable|Teachable|education|https://teachable.com|https://{username}.teachable.com|b
podia|Podia|education|https://www.podia.com|https://{username}.podia.com|b
teachers-pay-teachers|Teachers Pay Teachers|education|https://www.teacherspayteachers.com|https://www.teacherspayteachers.com/Store/{username}|b
tes|TES|education|https://www.tes.com|https://www.tes.com/member/{username}|b
quizlet|Quizlet|education|https://quizlet.com|https://quizlet.com/{username}|b
brainscape|Brainscape|education|https://www.brainscape.com|https://www.brainscape.com/people/{username}|b
memrise|Memrise|education|https://www.memrise.com|https://www.memrise.com/user/{username}/|b
busuu|Busuu|education|https://www.busuu.com|https://www.busuu.com/en/profile/{username}|b
hellotalk|HelloTalk|education|https://www.hellotalk.com|https://www.hellotalk.com/m/{username}|b
tandem|Tandem|education|https://tandem.net|https://tandem.net/profile/{username}|b
italki|italki|education|https://www.italki.com|https://www.italki.com/en/teacher/{username}|b
preply|Preply|education|https://preply.com|https://preply.com/en/tutor/{username}|b
superprof|Superprof|education|https://www.superprof.com|https://www.superprof.com/teacher/{username}|b
wyzant|Wyzant|education|https://www.wyzant.com|https://www.wyzant.com/match/tutor/{username}|b
varsity-tutors|Varsity Tutors|education|https://www.varsitytutors.com|https://www.varsitytutors.com/tutors/{username}|b
chegg|Chegg|education|https://www.chegg.com|https://www.chegg.com/homework-help/{username}|b
coursehero|Course Hero|education|https://www.coursehero.com|https://www.coursehero.com/profile/{username}/|b
studocu|Studocu|education|https://www.studocu.com|https://www.studocu.com/en-us/user/{username}|b
brainly|Brainly|education|https://brainly.com|https://brainly.com/app/profile/{username}|b
socratic|Socratic|education|https://socratic.org|https://socratic.org/users/{username}|b
numerade|Numerade|education|https://www.numerade.com|https://www.numerade.com/educators/{username}/|b
ck12|CK-12|education|https://www.ck12.org|https://www.ck12.org/user/{username}/|b
ted-ed|TED-Ed|education|https://ed.ted.com|https://ed.ted.com/users/{username}|b
ted|TED|education|https://www.ted.com|https://www.ted.com/profiles/{username}|b
"""

CHUNK_NEWS = """
newsbreak|NewsBreak|news|https://www.newsbreak.com|https://www.newsbreak.com/@{username}|b
substack-writer|Substack Writer|news|https://{username}.substack.com|https://{username}.substack.com|b
hashnode-blog|Hashnode Blog|news|https://{username}.hashnode.dev|https://{username}.hashnode.dev|b
buttondown|Buttondown|news|https://buttondown.com|https://buttondown.com/{username}|b
beehiiv|Beehiiv|news|https://www.beehiiv.com|https://www.beehiiv.com/@{username}|b
convertkit|Kit|news|https://kit.com|https://kit.com/@{username}|b
lobsters-user|Lobsters User|news|https://lobste.rs|https://lobste.rs/~{username}|b
slashdot|Slashdot|news|https://slashdot.org|https://slashdot.org/~{username}|b
digg|Digg|news|https://digg.com|https://digg.com/@{username}|b
hacker-noon|HackerNoon|news|https://hackernoon.com|https://hackernoon.com/u/{username}|b
"""

CHUNK_SECURITY = """
hackthissite|HackThisSite|security|https://www.hackthissite.org|https://www.hackthissite.org/user/view/{username}|b
cryptohack|CryptoHack|security|https://cryptohack.org|https://cryptohack.org/user/{username}/|b
rootme|Root-Me|security|https://www.root-me.org|https://www.root-me.org/{username}|b
bugcrowd|Bugcrowd|security|https://bugcrowd.com|https://bugcrowd.com/{username}|b
intigriti|Intigriti|security|https://www.intigriti.com|https://www.intigriti.com/researcher/profile/{username}|b
yeswehack|YesWeHack|security|https://yeswehack.com|https://yeswehack.com/hunters/{username}|b
openbugbounty|Open Bug Bounty|security|https://www.openbugbounty.org|https://www.openbugbounty.org/researchers/{username}/|b
immunefi|Immunefi|security|https://immunefi.com|https://immunefi.com/profile/{username}/|b
ctftime|CTFtime|security|https://ctftime.org|https://ctftime.org/user/{username}|b
pentesterlab|PentesterLab|security|https://pentesterlab.com|https://pentesterlab.com/profile/{username}|b
ringzer0|RingZer0|security|https://ringzer0ctf.com|https://ringzer0ctf.com/profile/{username}|b
247ctf|247CTF|security|https://247ctf.com|https://247ctf.com/profile/{username}|b
cyberdefenders|CyberDefenders|security|https://cyberdefenders.org|https://cyberdefenders.org/profile/{username}|b
letsdefend|LetsDefend|security|https://app.letsdefend.io|https://app.letsdefend.io/user/{username}|b
blueteamlab|Blue Team Labs Online|security|https://blueteamlabs.online|https://blueteamlabs.online/profile/{username}|b
krebs|Krebs on Security|security|https://krebsonsecurity.com|https://krebsonsecurity.com/author/{username}/|b
thehackernews|The Hacker News|security|https://thehackernews.com|https://thehackernews.com/p/author-{username}.html|b
darkreading|Dark Reading|security|https://www.darkreading.com|https://www.darkreading.com/author/{username}|b
shodan|Shodan|security|https://www.shodan.io|https://www.shodan.io/member/{username}|b
urlscan|urlscan.io|security|https://urlscan.io|https://urlscan.io/user/{username}|b
anyrun|ANY.RUN|security|https://any.run|https://any.run/@{username}|b
joe-sandbox|Joe Sandbox|security|https://www.joesandbox.com|https://www.joesandbox.com/@{username}|b
abuseipdb|AbuseIPDB|security|https://www.abuseipdb.com|https://www.abuseipdb.com/user/{username}|b
greynoise|GreyNoise|security|https://www.greynoise.io|https://www.greynoise.io/community/{username}|b
dehashed|DeHashed|security|https://www.dehashed.com|https://www.dehashed.com/profile/{username}|b
haveibeenpwned|Have I Been Pwned|security|https://haveibeenpwned.com|https://haveibeenpwned.com/Account/{username}|b
leakcheck|LeakCheck|security|https://leakcheck.io|https://leakcheck.io/@{username}|b
leakradar|LeakRadar|security|https://leakradar.io|https://leakradar.io/@{username}|b
"""

CHUNK_TECH = """
vercel|Vercel|tech|https://vercel.com|https://vercel.com/{username}|b
kaggle-notebook|Kaggle Notebook|tech|https://www.kaggle.com|https://www.kaggle.com/{username}/notebooks|b
wandb|Weights & Biases|tech|https://wandb.ai|https://wandb.ai/{username}|b
comet|Comet|tech|https://www.comet.com|https://www.comet.com/@{username}|b
neptune|Neptune.ai|tech|https://neptune.ai|https://neptune.ai/@{username}|b
replicate|Replicate|tech|https://replicate.com|https://replicate.com/{username}|b
modal|Modal|tech|https://modal.com|https://modal.com/{username}|b
runpod|RunPod|tech|https://www.runpod.io|https://www.runpod.io/@{username}|b
vastai|Vast.ai|tech|https://vast.ai|https://vast.ai/console/{username}|b
lightning|Lightning AI|tech|https://lightning.ai|https://lightning.ai/{username}|b
openrouter|OpenRouter|tech|https://openrouter.ai|https://openrouter.ai/{username}|b
claude|Claude|tech|https://claude.ai|https://claude.ai/@{username}|b
chatgpt|ChatGPT|tech|https://chatgpt.com|https://chatgpt.com/@{username}|b
poe|Poe|tech|https://poe.com|https://poe.com/{username}|b
character-ai|Character.AI|tech|https://character.ai|https://character.ai/profile/{username}|b
midjourney|Midjourney|tech|https://www.midjourney.com|https://www.midjourney.com/@{username}|b
elevenlabs|ElevenLabs|tech|https://elevenlabs.io|https://elevenlabs.io/{username}|b
suno|Suno|tech|https://suno.com|https://suno.com/@{username}|b
udio|Udio|tech|https://www.udio.com|https://www.udio.com/@{username}|b
"""

CHUNK_FORUMS = """
community-openstreetmap|OpenStreetMap Community|tech|https://community.openstreetmap.org|https://community.openstreetmap.org/u/{username}|b
community-auth0|Auth0 Community|tech|https://community.auth0.com|https://community.auth0.com/u/{username}|b
community-algolia|Algolia Community|tech|https://community.algolia.com|https://community.algolia.com/u/{username}|b
community-dbt|dbt Community|tech|https://discourse.getdbt.com|https://discourse.getdbt.com/u/{username}|b
community-airbyte|Airbyte Community|tech|https://discuss.airbyte.io|https://discuss.airbyte.io/u/{username}|b
community-dagger|Dagger Community|tech|https://discourse.dagger.io|https://discourse.dagger.io/u/{username}|b
community-n8n|n8n Community|tech|https://community.n8n.io|https://community.n8n.io/u/{username}|b
community-make|Make Community|tech|https://community.make.com|https://community.make.com/u/{username}|b
community-retool|Retool Community|tech|https://community.retool.com|https://community.retool.com/u/{username}|b
community-appsmith|Appsmith Community|tech|https://community.appsmith.com|https://community.appsmith.com/u/{username}|b
community-baserow|Baserow Community|tech|https://community.baserow.io|https://community.baserow.io/u/{username}|b
community-directus|Directus Community|tech|https://community.directus.io|https://community.directus.io/u/{username}|b
community-strapi|Strapi Forum|tech|https://forum.strapi.io|https://forum.strapi.io/u/{username}|b
community-vendure|Vendure Community|tech|https://community.vendure.io|https://community.vendure.io/u/{username}|b
discuss-flarum|Flarum Community|tech|https://discuss.flarum.org|https://discuss.flarum.org/u/{username}|b
forum-ghost|Ghost Forum|tech|https://forum.ghost.org|https://forum.ghost.org/u/{username}|b
forum-squarespace|Squarespace Forum|tech|https://forum.squarespace.com|https://forum.squarespace.com/u/{username}|b
discourse-webflow|Webflow Discourse|tech|https://discourse.webflow.com|https://discourse.webflow.com/u/{username}|b
forum-bubble|Bubble Forum|tech|https://forum.bubble.io|https://forum.bubble.io/u/{username}|b
community-glide|Glide Community|tech|https://community.glideapps.com|https://community.glideapps.com/u/{username}|b
community-softr|Softr Community|tech|https://community.softr.io|https://community.softr.io/u/{username}|b
community-thunkable|Thunkable Community|tech|https://community.thunkable.com|https://community.thunkable.com/u/{username}|b
forum-ionic|Ionic Forum|tech|https://forum.ionicframework.com|https://forum.ionicframework.com/u/{username}|b
forums-expo|Expo Forums|tech|https://forums.expo.dev|https://forums.expo.dev/u/{username}|b
forum-vuejs|Vue Forum|tech|https://forum.vuejs.org|https://forum.vuejs.org/u/{username}|b
forum-quasar|Quasar Forum|tech|https://forum.quasar-framework.org|https://forum.quasar-framework.org/u/{username}|b
discuss-emberjs|Ember Discuss|tech|https://discuss.emberjs.com|https://discuss.emberjs.com/u/{username}|b
discuss-hotwired|Hotwire Discourse|tech|https://discuss.hotwired.dev|https://discuss.hotwired.dev/u/{username}|b
forum-phoenix|Phoenix Forum|tech|https://forum.phoenixframework.org|https://forum.phoenixframework.org/u/{username}|b
forum-crystal|Crystal Forum|tech|https://forum.crystal-lang.org|https://forum.crystal-lang.org/u/{username}|b
community-aseprite|Aseprite Community|tech|https://community.aseprite.org|https://community.aseprite.org/u/{username}|b
discuss-pixls|Pixls.us|tech|https://discuss.pixls.us|https://discuss.pixls.us/u/{username}|b
community-penpot|Penpot Community|tech|https://community.penpot.app|https://community.penpot.app/u/{username}|b
discuss-kde|KDE Discuss|tech|https://discuss.kde.org|https://discuss.kde.org/u/{username}|b
discourse-gnome|GNOME Discourse|tech|https://discourse.gnome.org|https://discourse.gnome.org/u/{username}|b
ask-fedora|Ask Fedora|tech|https://ask.fedoraproject.org|https://ask.fedoraproject.org/u/{username}|b
esp32-forum|ESP32 Forum|tech|https://esp32.com|https://esp32.com/u/{username}|b
community-particle|Particle Community|tech|https://community.particle.io|https://community.particle.io/u/{username}|b
community-platformio|PlatformIO Community|tech|https://community.platformio.org|https://community.platformio.org/u/{username}|b
community-zigbee2mqtt|Zigbee2MQTT Community|tech|https://community.zigbee2mqtt.io|https://community.zigbee2mqtt.io/u/{username}|b
community-openhab|openHAB Community|tech|https://community.openhab.org|https://community.openhab.org/u/{username}|b
community-octoprint|OctoPrint Community|tech|https://community.octoprint.org|https://community.octoprint.org/u/{username}|b
klipper-discourse|Klipper Discourse|tech|https://klipper.discourse.group|https://klipper.discourse.group/u/{username}|b
forum-voron|Voron Forum|tech|https://forum.vorondesign.com|https://forum.vorondesign.com/u/{username}|b
forum-bambulab|Bambu Lab Forum|tech|https://forum.bambulab.com|https://forum.bambulab.com/u/{username}|b
forum-duet3d|Duet3D Forum|tech|https://forum.duet3d.com|https://forum.duet3d.com/u/{username}|b
forum-snapmaker|Snapmaker Forum|tech|https://forum.snapmaker.com|https://forum.snapmaker.com/u/{username}|b
discuss-tensorflow|TensorFlow Forum|tech|https://discuss.tensorflow.org|https://discuss.tensorflow.org/u/{username}|b
forums-nvidia|NVIDIA Developer Forums|tech|https://forums.developer.nvidia.com|https://forums.developer.nvidia.com/u/{username}|b
community-deeplearning|DeepLearning.AI Community|tech|https://community.deeplearning.ai|https://community.deeplearning.ai/u/{username}|b
discuss-google-ai|Google AI Developers Forum|tech|https://discuss.ai.google.dev|https://discuss.ai.google.dev/u/{username}|b
forum-langchain|LangChain Forum|tech|https://forum.langchain.com|https://forum.langchain.com/u/{username}|b
discuss-ollama|Ollama Discourse|tech|https://discuss.ollama.com|https://discuss.ollama.com/u/{username}|b
community-openwebui|Open WebUI Community|tech|https://community.openwebui.com|https://community.openwebui.com/u/{username}|b
discuss-vllm|vLLM Forum|tech|https://discuss.vllm.ai|https://discuss.vllm.ai/u/{username}|b
"""

# Second expansion wave: mainstream social networks, marketplaces, music and
# photo platforms, regional developer communities, and more Discourse and
# Mastodon instances. Same row format as the chunks above.
CHUNK_EXPANSION = """
instagram|Instagram|social|https://www.instagram.com|https://www.instagram.com/{username}/|b
facebook|Facebook|social|https://www.facebook.com|https://www.facebook.com/{username}|b
linkedin|LinkedIn|social|https://www.linkedin.com|https://www.linkedin.com/in/{username}|b
snapchat|Snapchat|social|https://www.snapchat.com|https://www.snapchat.com/add/{username}|b
tiktok|TikTok|social|https://www.tiktok.com|https://www.tiktok.com/@{username}|b
twitter|Twitter|social|https://x.com|https://x.com/{username}|b
quora|Quora|knowledge|https://www.quora.com|https://www.quora.com/profile/{username}|b
spotify|Spotify|creative|https://open.spotify.com|https://open.spotify.com/user/{username}|b
untappd|Untappd|social|https://untappd.com|https://untappd.com/user/{username}|b
ebay|eBay|finance|https://www.ebay.com|https://www.ebay.com/usr/{username}|b
etsy|Etsy|finance|https://www.etsy.com|https://www.etsy.com/shop/{username}|b
poshmark|Poshmark|finance|https://poshmark.com|https://poshmark.com/closet/{username}|b
depop|Depop|finance|https://www.depop.com|https://www.depop.com/{username}/|b
fiverr|Fiverr|finance|https://www.fiverr.com|https://www.fiverr.com/{username}|b
wellfound|Wellfound|finance|https://wellfound.com|https://wellfound.com/u/{username}|b
contra|Contra|finance|https://contra.com|https://contra.com/{username}|b
99designs|99designs|creative|https://99designs.com|https://99designs.com/profiles/{username}|b
minds|Minds|social|https://www.minds.com|https://www.minds.com/{username}|b
gettr|GETTR|social|https://gettr.com|https://gettr.com/user/{username}|b
truthsocial|Truth Social|social|https://truthsocial.com|https://truthsocial.com/@{username}|b
misskey-io|Misskey.io|social|https://misskey.io|https://misskey.io/@{username}|b
douban|Douban|social|https://www.douban.com|https://www.douban.com/people/{username}/|b
zhihu|Zhihu|knowledge|https://www.zhihu.com|https://www.zhihu.com/people/{username}|b
habr|Habr|development|https://habr.com|https://habr.com/ru/users/{username}/|b
v2ex|V2EX|tech|https://v2ex.com|https://v2ex.com/member/{username}|b
csdn|CSDN|development|https://blog.csdn.net|https://blog.csdn.net/{username}|b
cnblogs|Cnblogs|development|https://www.cnblogs.com|https://www.cnblogs.com/{username}/|b
segmentfault|SegmentFault|development|https://segmentfault.com|https://segmentfault.com/u/{username}|b
velog|Velog|development|https://velog.io|https://velog.io/@{username}|b
geeksforgeeks|GeeksforGeeks|development|https://www.geeksforgeeks.org|https://www.geeksforgeeks.org/user/{username}/|b
nuget|NuGet|development|https://www.nuget.org|https://www.nuget.org/profiles/{username}|b
shadertoy|Shadertoy|creative|https://www.shadertoy.com|https://www.shadertoy.com/user/{username}|b
hackadayio|Hackaday.io|tech|https://hackaday.io|https://hackaday.io/{username}|b
videolan-gitlab|VideoLAN GitLab|development|https://code.videolan.org|https://code.videolan.org/{username}|b
pixabay|Pixabay|creative|https://pixabay.com|https://pixabay.com/users/{username}/|b
vsco|VSCO|creative|https://vsco.co|https://vsco.co/{username}/gallery|b
freepik|Freepik|creative|https://www.freepik.com|https://www.freepik.com/author/{username}|b
creativemarket|Creative Market|creative|https://creativemarket.com|https://creativemarket.com/{username}|b
shutterstock|Shutterstock|creative|https://www.shutterstock.com|https://www.shutterstock.com/g/{username}|b
envato|Envato Market|creative|https://themeforest.net|https://themeforest.net/user/{username}|b
lomography|Lomography|creative|https://www.lomography.com|https://www.lomography.com/homes/{username}|b
myfigurecollection|MyFigureCollection|creative|https://myfigurecollection.net|https://myfigurecollection.net/profile/{username}|b
anime-planet|Anime-Planet|video|https://www.anime-planet.com|https://www.anime-planet.com/users/{username}|b
comicvine|Comic Vine|creative|https://comicvine.gamespot.com|https://comicvine.gamespot.com/profile/{username}/|b
inaturalist|iNaturalist|knowledge|https://www.inaturalist.org|https://www.inaturalist.org/people/{username}|b
pinkbike|Pinkbike|social|https://www.pinkbike.com|https://www.pinkbike.com/u/{username}/|b
postcrossing|Postcrossing|social|https://www.postcrossing.com|https://www.postcrossing.com/user/{username}|b
bio-link|Bio.link|social|https://bio.link|https://bio.link/{username}|b
solo-to|Solo.to|social|https://solo.to|https://solo.to/{username}|b
stan-store|Stan Store|finance|https://stan.store|https://stan.store/{username}|b
reverb|Reverb|finance|https://reverb.com|https://reverb.com/shop/{username}|b
tripadvisor|Tripadvisor|social|https://www.tripadvisor.com|https://www.tripadvisor.com/Profile/{username}|b
wikidata|Wikidata|knowledge|https://www.wikidata.org|https://www.wikidata.org/wiki/User:{username}|b
wikimedia-commons|Wikimedia Commons|knowledge|https://commons.wikimedia.org|https://commons.wikimedia.org/wiki/User:{username}|b
mastodon-world|Mastodon.world|social|https://mastodon.world|https://mastodon.world/@{username}|b
mastodon-scot|Mastodon.scot|social|https://mastodon.scot|https://mastodon.scot/@{username}|b
mastodon-ie|Mastodon.ie|social|https://mastodon.ie|https://mastodon.ie/@{username}|b
aus-social|Aus.Social|social|https://aus.social|https://aus.social/@{username}|b
mastodonapp-uk|MastodonApp.uk|social|https://mastodonapp.uk|https://mastodonapp.uk/@{username}|b
hugo-discuss|Hugo Discourse|tech|https://discourse.gohugo.io|https://discourse.gohugo.io/u/{username}|b
jekyll-talk|Jekyll Talk|tech|https://talk.jekyllrb.com|https://talk.jekyllrb.com/u/{username}|b
gradle-forum|Gradle Forum|development|https://discuss.gradle.org|https://discuss.gradle.org/u/{username}|b
defold-forum|Defold Forum|development|https://forum.defold.com|https://forum.defold.com/u/{username}|b
babylonjs-forum|Babylon.js Forum|development|https://forum.babylonjs.com|https://forum.babylonjs.com/u/{username}|b
threejs-forum|three.js Forum|development|https://discourse.threejs.org|https://discourse.threejs.org/u/{username}|b
playcanvas-forum|PlayCanvas Forum|development|https://forum.playcanvas.com|https://forum.playcanvas.com/u/{username}|b
phaser-forum|Phaser Forum|gaming|https://phaser.discourse.group|https://phaser.discourse.group/u/{username}|b
gdevelop-forum|GDevelop Forum|gaming|https://forum.gdevelop.io|https://forum.gdevelop.io/u/{username}|b
processing-discourse|Processing Discourse|creative|https://discourse.processing.org|https://discourse.processing.org/u/{username}|b
level1techs|Level1Techs Forum|tech|https://forum.level1techs.com|https://forum.level1techs.com/u/{username}|b
truenas-forum|TrueNAS Community|tech|https://forums.truenas.com|https://forums.truenas.com/u/{username}|b
jellyfin-forum|Jellyfin Forum|tech|https://forum.jellyfin.org|https://forum.jellyfin.org/u/{username}|b
ansible-forum|Ansible Forum|tech|https://forum.ansible.com|https://forum.ansible.com/u/{username}|b
golangbridge|Go Forum|development|https://forum.golangbridge.org|https://forum.golangbridge.org/u/{username}|b
linuxcontainers|Linux Containers Forum|tech|https://discuss.linuxcontainers.org|https://discuss.linuxcontainers.org/u/{username}|b
nextcloud-forum|Nextcloud Community|tech|https://help.nextcloud.com|https://help.nextcloud.com/u/{username}|b
"""

CHUNK_WAVE3 = """
mewe|MeWe|social|https://mewe.com|https://mewe.com/i/{username}|b
xing|XING|social|https://www.xing.com|https://www.xing.com/profile/{username}|b
couchsurfing|Couchsurfing|social|https://www.couchsurfing.com|https://www.couchsurfing.com/people/{username}|b
polarsteps|Polarsteps|social|https://www.polarsteps.com|https://www.polarsteps.com/{username}|b
alltrails|AllTrails|social|https://www.alltrails.com|https://www.alltrails.com/members/{username}|b
weibo|Weibo|social|https://weibo.com|https://weibo.com/{username}|b
tieba|Baidu Tieba|social|https://tieba.baidu.com|https://tieba.baidu.com/home/main?un={username}|b
warpcast|Warpcast|social|https://warpcast.com|https://warpcast.com/{username}|b
hey|Hey (Lens)|social|https://hey.xyz|https://hey.xyz/u/{username}|b
garmin|Garmin Connect|social|https://connect.garmin.com|https://connect.garmin.com/modern/profile/{username}|b
peloton|Peloton|social|https://members.onepeloton.com|https://members.onepeloton.com/members/{username}|b
bento|Bento|social|https://bento.me|https://bento.me/{username}|b
tenor|Tenor|creative|https://tenor.com|https://tenor.com/users/{username}|b
pond5|Pond5|creative|https://www.pond5.com|https://www.pond5.com/artist/{username}|b
123rf|123RF|creative|https://www.123rf.com|https://www.123rf.com/profile_{username}|b
zenfolio|Zenfolio|creative|https://www.zenfolio.com|https://{username}.zenfolio.com|b
shikimori|Shikimori|video|https://shikimori.one|https://shikimori.one/{username}|b
dlive|DLive|video|https://dlive.tv|https://dlive.tv/{username}|b
theta|Theta Network|video|https://www.theta.tv|https://www.theta.tv/{username}|b
goodgame|GoodGame|video|https://goodgame.ru|https://goodgame.ru/channel/{username}/|b
camsoda|CamSoda|video|https://www.camsoda.com|https://www.camsoda.com/{username}|b
justforfans|JustFor.Fans|video|https://justfor.fans|https://justfor.fans/{username}|b
fancentro|FanCentro|video|https://fancentro.com|https://fancentro.com/{username}|b
subscribestar|SubscribeStar|finance|https://www.subscribestar.com|https://www.subscribestar.com/{username}|b
sellfy|Sellfy|finance|https://sellfy.com|https://sellfy.com/{username}|b
payhip|Payhip|finance|https://payhip.com|https://payhip.com/{username}|b
bigcartel|Big Cartel|finance|https://www.bigcartel.com|https://{username}.bigcartel.com|b
square-site|Square Online|finance|https://square.site|https://{username}.square.site|b
rosalind|Rosalind|education|https://rosalind.info|https://rosalind.info/users/{username}/|b
ctflearn|CTFLearn|security|https://ctflearn.com|https://ctflearn.com/user/{username}|b
wakatime|WakaTime|development|https://wakatime.com|https://wakatime.com/@{username}|b
showwcase|Showwcase|development|https://www.showwcase.com|https://www.showwcase.com/{username}|b
pathofexile|Path of Exile|gaming|https://www.pathofexile.com|https://www.pathofexile.com/account/view-profile/{username}|b
privacyguides-forum|Privacy Guides Community|security|https://discuss.privacyguides.net|https://discuss.privacyguides.net/u/{username}|b
hubitat-community|Hubitat Community|tech|https://community.hubitat.com|https://community.hubitat.com/u/{username}|b
smartthings-community|SmartThings Community|tech|https://community.smartthings.com|https://community.smartthings.com/u/{username}|b
wanikani-community|WaniKani Community|education|https://community.wanikani.com|https://community.wanikani.com/u/{username}|b
restic-forum|Restic Forum|tech|https://forum.restic.net|https://forum.restic.net/u/{username}|b
syncthing-forum|Syncthing Forum|tech|https://forum.syncthing.net|https://forum.syncthing.net/u/{username}|b
rclone-forum|Rclone Forum|tech|https://forum.rclone.org|https://forum.rclone.org/u/{username}|b
duplicati-forum|Duplicati Forum|tech|https://forum.duplicati.com|https://forum.duplicati.com/u/{username}|b
virtualmin-forum|Virtualmin Forum|tech|https://forum.virtualmin.com|https://forum.virtualmin.com/u/{username}|b
umbrel-community|Umbrel Community|tech|https://community.umbrel.com|https://community.umbrel.com/u/{username}|b
beagleboard-forum|BeagleBoard Forum|tech|https://forum.beagleboard.org|https://forum.beagleboard.org/u/{username}|b
ubuntu-mate-community|Ubuntu MATE Community|tech|https://ubuntu-mate.community|https://ubuntu-mate.community/u/{username}|b
docker-forum|Docker Community Forums|tech|https://forums.docker.com|https://forums.docker.com/u/{username}|b
plex-forum|Plex Forum|tech|https://forums.plex.tv|https://forums.plex.tv/u/{username}|b
radxa-forum|Radxa Forum|tech|https://forum.radxa.com|https://forum.radxa.com/u/{username}|b
sublime-forum|Sublime Forum|development|https://forum.sublimetext.com|https://forum.sublimetext.com/u/{username}|b
sailfish-forum|Sailfish OS Forum|tech|https://forum.sailfishos.org|https://forum.sailfishos.org/u/{username}|b
gitea-forum|Gitea Forum|development|https://forum.gitea.com|https://forum.gitea.com/u/{username}|b
asana-forum|Asana Forum|tech|https://forum.asana.com|https://forum.asana.com/u/{username}|b
mozilla-discourse|Mozilla Discourse|tech|https://discourse.mozilla.org|https://discourse.mozilla.org/u/{username}|b
pihole-forum|Pi-hole Discourse|tech|https://discourse.pi-hole.net|https://discourse.pi-hole.net/u/{username}|b
ipfire-forum|IPFire Forum|security|https://forum.ipfire.org|https://forum.ipfire.org/u/{username}|b
zorin-forum|Zorin Forum|tech|https://forum.zorin.com|https://forum.zorin.com/u/{username}|b
osmc-forum|OSMC Forum|tech|https://discourse.osmc.tv|https://discourse.osmc.tv/u/{username}|b
coreelec-forum|CoreELEC Forum|tech|https://discourse.coreelec.org|https://discourse.coreelec.org/u/{username}|b
rebornos-forum|RebornOS Forum|tech|https://forum.rebornos.org|https://forum.rebornos.org/u/{username}|b
centos-forum|CentOS Forum|tech|https://forums.centos.org|https://forums.centos.org/u/{username}|b
netdata-community|Netdata Community|tech|https://community.netdata.cloud|https://community.netdata.cloud/u/{username}|b
crowdsec-community|CrowdSec Community|security|https://discourse.crowdsec.net|https://discourse.crowdsec.net/u/{username}|b
suricata-forum|Suricata Forum|security|https://forum.suricata.io|https://forum.suricata.io/u/{username}|b
bunsenlabs-forum|BunsenLabs Forum|tech|https://community.bunsenlabs.org|https://community.bunsenlabs.org/u/{username}|b
blynk-community|Blynk Community|tech|https://community.blynk.cc|https://community.blynk.cc/u/{username}|b
khadas-forum|Khadas Forum|tech|https://forum.khadas.com|https://forum.khadas.com/u/{username}|b
mnt-community|MNT Community|tech|https://community.mnt.re|https://community.mnt.re/u/{username}|b
banana-pi-forum|Banana Pi Forum|tech|https://forum.banana-pi.org|https://forum.banana-pi.org/u/{username}|b
clockworkpi-forum|ClockworkPi Forum|tech|https://forum.clockworkpi.com|https://forum.clockworkpi.com/u/{username}|b
youyeetoo-forum|Youyeetoo Forum|tech|https://forum.youyeetoo.com|https://forum.youyeetoo.com/u/{username}|b
seeed-forum|Seeed Studio Forum|tech|https://forum.seeedstudio.com|https://forum.seeedstudio.com/u/{username}|b
sparkfun-forum|SparkFun Forum|tech|https://forum.sparkfun.com|https://forum.sparkfun.com/u/{username}|b
pi-top-forum|pi-top Forum|tech|https://forum.pi-top.com|https://forum.pi-top.com/u/{username}|b
"""

CHUNK_WAVE4 = """
shopify-community|Shopify Community|finance|https://community.shopify.com|https://community.shopify.com/u/{username}|b
peplink-forum|Peplink Community Forum|tech|https://forum.peplink.com|https://forum.peplink.com/u/{username}|b
zammad-community|Zammad Community|tech|https://community.zammad.org|https://community.zammad.org/u/{username}|b
vikunja-community|Vikunja Community|tech|https://community.vikunja.io|https://community.vikunja.io/u/{username}|b
questdb-community|QuestDB Community|data|https://community.questdb.io|https://community.questdb.io/u/{username}|b
perplexity-community|Perplexity Community|tech|https://community.perplexity.ai|https://community.perplexity.ai/u/{username}|b
replit-community|Replit Community|development|https://community.replit.com|https://community.replit.com/u/{username}|b
posit-community|Posit Community|data|https://forum.posit.co|https://forum.posit.co/u/{username}|b
prismic-community|Prismic Community|tech|https://community.prismic.io|https://community.prismic.io/u/{username}|b
datocms-community|DatoCMS Community|tech|https://community.datocms.com|https://community.datocms.com/u/{username}|b
crewai-community|CrewAI Community|development|https://community.crewai.com|https://community.crewai.com/u/{username}|b
plone-community|Plone Community|development|https://community.plone.org|https://community.plone.org/u/{username}|b
netlify-community|Netlify Community|tech|https://community.netlify.com|https://community.netlify.com/u/{username}|b
vercel-community|Vercel Community|tech|https://community.vercel.com|https://community.vercel.com/u/{username}|b
weweb-community|WeWeb Community|tech|https://community.weweb.io|https://community.weweb.io/u/{username}|b
nocodb-community|NocoDB Community|tech|https://community.nocodb.com|https://community.nocodb.com/u/{username}|b
teable-community|Teable Community|tech|https://community.teable.io|https://community.teable.io/u/{username}|b
meteor-forum|Meteor Forums|development|https://forums.meteor.com|https://forums.meteor.com/u/{username}|b
observable-community|Observable Community|data|https://talk.observablehq.com|https://talk.observablehq.com/u/{username}|b
sonatype-community|Sonatype Community|development|https://community.sonatype.com|https://community.sonatype.com/u/{username}|b
dynatrace-community|Dynatrace Community|tech|https://community.dynatrace.com|https://community.dynatrace.com/u/{username}|b
gitlab-forum|GitLab Forum|development|https://forum.gitlab.com|https://forum.gitlab.com/u/{username}|b
harness-community|Harness Community|development|https://community.harness.io|https://community.harness.io/u/{username}|b
parrot-community|Parrot OS Community|security|https://community.parrotsec.org|https://community.parrotsec.org/u/{username}|b
ovh-community|OVHcloud Community|tech|https://community.ovh.com|https://community.ovh.com/u/{username}|b
brevo-community|Brevo Community|tech|https://community.brevo.com|https://community.brevo.com/u/{username}|b
coda-community|Coda Community|tech|https://community.coda.io|https://community.coda.io/u/{username}|b
logseq-forum|Logseq Forum|knowledge|https://discuss.logseq.com|https://discuss.logseq.com/u/{username}|b
onlyoffice-community|ONLYOFFICE Community|tech|https://community.onlyoffice.com|https://community.onlyoffice.com/u/{username}|b
owncloud-central|ownCloud Central|tech|https://central.owncloud.org|https://central.owncloud.org/u/{username}|b
seafile-forum|Seafile Forum|tech|https://forum.seafile.com|https://forum.seafile.com/u/{username}|b
cyberpanel-community|CyberPanel Community|tech|https://community.cyberpanel.net|https://community.cyberpanel.net/u/{username}|b
icinga-community|Icinga Community|tech|https://community.icinga.com|https://community.icinga.com/u/{username}|b
librenms-community|LibreNMS Community|tech|https://community.librenms.org|https://community.librenms.org/u/{username}|b
hestiacp-forum|HestiaCP Forum|tech|https://forum.hestiacp.com|https://forum.hestiacp.com/u/{username}|b
kinsta-community|Kinsta Community|tech|https://community.kinsta.com|https://community.kinsta.com/u/{username}|b
endlessos-community|Endless OS Community|tech|https://community.endlessos.com|https://community.endlessos.com/u/{username}|b
freecad-forum|FreeCAD Forum|creative|https://forum.freecad.org|https://forum.freecad.org/u/{username}|b
shotcut-forum|Shotcut Forum|video|https://forum.shotcut.org|https://forum.shotcut.org/u/{username}|b
mstdn-jp|mstdn.jp|social|https://mstdn.jp|https://mstdn.jp/@{username}|b
pawoo|Pawoo|social|https://pawoo.net|https://pawoo.net/@{username}|b
universeodon|Universeodon|social|https://universeodon.com|https://universeodon.com/@{username}|b
mastodon-nl|Mastodon.nl|social|https://mastodon.nl|https://mastodon.nl/@{username}|b
mastodon-de|Mastodon.de|social|https://mastodon.de|https://mastodon.de/@{username}|b
tchncs-social|social.tchncs.de|social|https://social.tchncs.de|https://social.tchncs.de/@{username}|b
troet-cafe|troet.cafe|social|https://troet.cafe|https://troet.cafe/@{username}|b
gamedev-place|gamedev.place|social|https://gamedev.place|https://gamedev.place/@{username}|b
fediscience|FediScience|social|https://fediscience.org|https://fediscience.org/@{username}|b
mstdn-party|mstdn.party|social|https://mstdn.party|https://mstdn.party/@{username}|b
mstdn-ca|mstdn.ca|social|https://mstdn.ca|https://mstdn.ca/@{username}|b
mastodon-green|Mastodon.green|social|https://mastodon.green|https://mastodon.green/@{username}|b
mastodon-art|Mastodon.ART|creative|https://mastodon.art|https://mastodon.art/@{username}|b
mastodon-xyz|Mastodon.xyz|social|https://mastodon.xyz|https://mastodon.xyz/@{username}|b
vivaldi-social|Vivaldi Social|social|https://social.vivaldi.net|https://social.vivaldi.net/@{username}|b
floss-social|FLOSS.social|social|https://floss.social|https://floss.social/@{username}|b
osm-town|OpenStreetMap Town|social|https://en.osm.town|https://en.osm.town/@{username}|b
mastodon-cloud|Mastodon.cloud|social|https://mastodon.cloud|https://mastodon.cloud/@{username}|b
mastodon-au|Mastodon.au|social|https://mastodon.au|https://mastodon.au/@{username}|b
mastodon-nz|Mastodon.nz|social|https://mastodon.nz|https://mastodon.nz/@{username}|b
mastodon-org-uk|Mastodon.org.uk|social|https://mastodon.org.uk|https://mastodon.org.uk/@{username}|b
mastodon-fr|Mastodon.fr|social|https://mastodon.fr|https://mastodon.fr/@{username}|b
mastodon-be|Mastodon.be|social|https://mastodon.be|https://mastodon.be/@{username}|b
mastodon-com-tr|Mastodon.com.tr|social|https://mastodon.com.tr|https://mastodon.com.tr/@{username}|b
mstdn-plus|MSTDN+|social|https://mstdn.plus|https://mstdn.plus/@{username}|b
mstdn-games|Mastodon Games|gaming|https://mstdn.games|https://mstdn.games/@{username}|b
mstdn-fr|mstdn.fr|social|https://mstdn.fr|https://mstdn.fr/@{username}|b
mamot|Mamot|social|https://mamot.fr|https://mamot.fr/@{username}|b
pouet-chapril|Pouet! Chapril|social|https://pouet.chapril.org|https://pouet.chapril.org/@{username}|b
framapiaf|Framapiaf|social|https://framapiaf.org|https://framapiaf.org/@{username}|b
g3l-social|m.g3l.org|social|https://m.g3l.org|https://m.g3l.org/@{username}|b
dragon-style|Dragon Style|social|https://dragon.style|https://dragon.style/@{username}|b
tech-lgbt|tech.lgbt|social|https://tech.lgbt|https://tech.lgbt/@{username}|b
scholar-social|Scholar Social|education|https://scholar.social|https://scholar.social/@{username}|b
gamedev-mastodon|Mastodon Gamedev Place|gaming|https://mastodon.gamedev.place|https://mastodon.gamedev.place/@{username}|b
mastodon-top|Mastodon.top|social|https://mastodon.top|https://mastodon.top/@{username}|b
mastodon-sk|Mastodon.sk|social|https://mastodon.sk|https://mastodon.sk/@{username}|b
beehaw|Beehaw|social|https://beehaw.org|https://beehaw.org/u/{username}|b
midwest-social|Midwest Social|social|https://midwest.social|https://midwest.social/u/{username}|b
lemmygrad|Lemmygrad|social|https://lemmygrad.ml|https://lemmygrad.ml/u/{username}|b
lemmy-sdf|SDF Lemmy|social|https://lemmy.sdf.org|https://lemmy.sdf.org/u/{username}|b
tchncs-lemmy|tchncs Lemmy|tech|https://discuss.tchncs.de|https://discuss.tchncs.de/u/{username}|b
lemmy-cafe|Lemmy Cafe|social|https://lemmy.cafe|https://lemmy.cafe/u/{username}|b
lemmy-today|Lemmy Today|social|https://lemmy.today|https://lemmy.today/u/{username}|b
feddit-it|Feddit.it|social|https://feddit.it|https://feddit.it/u/{username}|b
feddit-nl|Feddit.nl|social|https://feddit.nl|https://feddit.nl/u/{username}|b
lemmy-zip|Lemmy.zip|social|https://lemmy.zip|https://lemmy.zip/u/{username}|b
lemmy-pt|Lemmy.pt|social|https://lemmy.pt|https://lemmy.pt/u/{username}|b
peer-tube|PeerTube|video|https://peer.tube|https://peer.tube/a/{username}|b
diode-zone|Diode Zone|video|https://diode.zone|https://diode.zone/a/{username}|b
peertube-tv|PeerTube.tv|video|https://peertube.tv|https://peertube.tv/a/{username}|b
peertube-social|PeerTube.social|video|https://peertube.social|https://peertube.social/a/{username}|b
video-ploud|Ploud Video|video|https://video.ploud.fr|https://video.ploud.fr/a/{username}|b
tchncs-tube|tchncs tube|video|https://tube.tchncs.de|https://tube.tchncs.de/a/{username}|b
peertube-wtf|PeerTube.wtf|video|https://peertube.wtf|https://peertube.wtf/a/{username}|b
peertube-uno|PeerTube.uno|video|https://peertube.uno|https://peertube.uno/a/{username}|b
peertube-ch|PeerTube.ch|video|https://peertube.ch|https://peertube.ch/a/{username}|b
peertube-stream|PeerTube.stream|video|https://peertube.stream|https://peertube.stream/a/{username}|b
peertube-party|PeerTube.party|video|https://peertube.party|https://peertube.party/a/{username}|b
peertube-cpy|PeerTube.cpy.re|video|https://peertube.cpy.re|https://peertube.cpy.re/a/{username}|b
peertube-uk|PeerTube.co.uk|video|https://peertube.co.uk|https://peertube.co.uk/a/{username}|b
pixelfed-de|Pixelfed.de|creative|https://pixelfed.de|https://pixelfed.de/{username}|b
pixelfed-fr|Pixelfed.fr|creative|https://pixelfed.fr|https://pixelfed.fr/{username}|b
pixelfed-art|Pixelfed.art|creative|https://pixelfed.art|https://pixelfed.art/{username}|b
pixelfed-ca|Pixelfed.ca|creative|https://pixelfed.ca|https://pixelfed.ca/{username}|b
pixelfed-nz|Pixelfed.nz|creative|https://pixelfed.nz|https://pixelfed.nz/{username}|b
pixelfed-au|Pixelfed.au|creative|https://pixelfed.au|https://pixelfed.au/{username}|b
pixelfed-ch|Pixelfed.ch|creative|https://pixelfed.ch|https://pixelfed.ch/{username}|b
pixelfed-es|Pixelfed.es|creative|https://pixelfed.es|https://pixelfed.es/{username}|b
pixelfed-dk|Pixelfed.dk|creative|https://pixelfed.dk|https://pixelfed.dk/{username}|b
pixelfed-no|Pixelfed.no|creative|https://pixelfed.no|https://pixelfed.no/{username}|b
pixelfed-pl|Pixelfed.pl|creative|https://pixelfed.pl|https://pixelfed.pl/{username}|b
pixelfed-cz|Pixelfed.cz|creative|https://pixelfed.cz|https://pixelfed.cz/{username}|b
pixelfed-si|Pixelfed.si|creative|https://pixelfed.si|https://pixelfed.si/{username}|b
ravelry|Ravelry|creative|https://www.ravelry.com|https://www.ravelry.com/people/{username}|b
myfitnesspal|MyFitnessPal|social|https://www.myfitnesspal.com|https://www.myfitnesspal.com/profile/{username}|b
cameo|Cameo|creative|https://www.cameo.com|https://www.cameo.com/{username}|b
spinster|Spinster|social|https://spinster.xyz|https://spinster.xyz/users/{username}|b
misskey-design|Misskey.design|creative|https://misskey.design|https://misskey.design/@{username}|b
misskey-art|Misskey.art|creative|https://misskey.art|https://misskey.art/@{username}|b
misskey-jp|Misskey.jp|social|https://misskey.jp|https://misskey.jp/@{username}|b
"""


CHUNK_WAVE5 = """
kolektiva-social|Kolektiva.social|social|https://kolektiva.social|https://kolektiva.social/@{username}|b
social-coop|Social.coop|social|https://social.coop|https://social.coop/@{username}|b
mstdn-science|mstdn.science|social|https://mstdn.science|https://mstdn.science/@{username}|b
scicomm-xyz|SciComm.xyz|social|https://scicomm.xyz|https://scicomm.xyz/@{username}|b
botsin-space|botsin.space|social|https://botsin.space|https://botsin.space/@{username}|b
det-social|det.social|social|https://det.social|https://det.social/@{username}|b
norden-social|norden.social|social|https://norden.social|https://norden.social/@{username}|b
ruhr-social|ruhr.social|social|https://ruhr.social|https://ruhr.social/@{username}|b
masto-es|masto.es|social|https://masto.es|https://masto.es/@{username}|b
mstdn-mx|mstdn.mx|social|https://mstdn.mx|https://mstdn.mx/@{username}|b
mastodon-cl|Mastodon.cl|social|https://mastodon.cl|https://mastodon.cl/@{username}|b
mastodon-com-br|Mastodon.com.br|social|https://mastodon.com.br|https://mastodon.com.br/@{username}|b
mastodon-ee|Mastodon.ee|social|https://mastodon.ee|https://mastodon.ee/@{username}|b
mastodon-jp|Mastodon.jp|social|https://mastodon.jp|https://mastodon.jp/@{username}|b
mastodon-pt|Mastodon.pt|social|https://mastodon.pt|https://mastodon.pt/@{username}|b
mstdn-io|mstdn.io|social|https://mstdn.io|https://mstdn.io/@{username}|b
mastodon-sdf|Mastodon SDF|social|https://mastodon.sdf.org|https://mastodon.sdf.org/@{username}|b
mstdn-social|mstdn.social|social|https://mstdn.social|https://mstdn.social/@{username}|b
snapcraft-forum|Snapcraft Forum|tech|https://forum.snapcraft.io|https://forum.snapcraft.io/u/{username}|b
grapheneos-discuss|GrapheneOS Discussion|security|https://discuss.grapheneos.org|https://discuss.grapheneos.org/u/{username}|b
anki-forum|Anki Forums|education|https://forums.ankiweb.net|https://forums.ankiweb.net/u/{username}|b
zotero-forum|Zotero Forums|education|https://forums.zotero.org|https://forums.zotero.org/u/{username}|b
pinecone-community|Pinecone Community|data|https://community.pinecone.io|https://community.pinecone.io/u/{username}|b
weaviate-forum|Weaviate Forum|data|https://forum.weaviate.io|https://forum.weaviate.io/u/{username}|b
monday-community|monday.com Community|tech|https://community.monday.com|https://community.monday.com/u/{username}|b
gamemaker-community|GameMaker Community|gaming|https://forum.gamemaker.io|https://forum.gamemaker.io/u/{username}|b
affinity-forum|Affinity Forum|creative|https://forum.affinity.serif.com|https://forum.affinity.serif.com/u/{username}|b
intfiction-forum|Interactive Fiction Community|creative|https://intfiction.org|https://intfiction.org/u/{username}|b
choice-of-games|Choice of Games Forum|creative|https://forum.choiceofgames.com|https://forum.choiceofgames.com/u/{username}|b
ageofempires-forum|Age of Empires Forum|gaming|https://forums.ageofempires.com|https://forums.ageofempires.com/u/{username}|b
homey-community|Homey Community|tech|https://community.homey.app|https://community.homey.app/u/{username}|b
roon-community|Roon Labs Community|tech|https://community.roonlabs.com|https://community.roonlabs.com/u/{username}|b
sonarr-forum|Sonarr Forum|video|https://forums.sonarr.tv|https://forums.sonarr.tv/u/{username}|b
cryptomator-community|Cryptomator Community|security|https://community.cryptomator.org|https://community.cryptomator.org/u/{username}|b
brave-community|Brave Community|tech|https://community.brave.app|https://community.brave.app/u/{username}|b
prusa-forum|Prusa Forum|creative|https://community.prusa3d.com|https://community.prusa3d.com/u/{username}|b
matomo-forum|Matomo Forum|data|https://forum.matomo.org|https://forum.matomo.org/u/{username}|b
cratedb-community|CrateDB Community|data|https://community.cratedb.com|https://community.cratedb.com/u/{username}|b
knime-forum|KNIME Community Forum|data|https://forum.knime.com|https://forum.knime.com/u/{username}|b
nginx-forum|NGINX Forum|tech|https://community.nginx.org|https://community.nginx.org/u/{username}|b
zerodha-community|TradingQnA|finance|https://tradingqna.com|https://tradingqna.com/u/{username}|b
wled-forum|WLED Forum|tech|https://wled.discourse.group|https://wled.discourse.group/u/{username}|b
lemmy-fr|Lemmy.fr|social|https://lemmy.fr|https://lemmy.fr/u/{username}|b
makertube|MakerTube|video|https://makertube.net|https://makertube.net/a/{username}|b
spectra-video|Spectra Video|video|https://spectra.video|https://spectra.video/a/{username}|b
pixelfed-it|Pixelfed.it|creative|https://pixelfed.it|https://pixelfed.it/{username}|b
pagure|Pagure|development|https://pagure.io|https://pagure.io/user/{username}|b
gitlab-pleroma|Pleroma GitLab|development|https://git.pleroma.social|https://git.pleroma.social/{username}|b
"""


class TableProvider(StatusCodeProvider):
    """Status-code provider driven by a catalogue row instead of a bespoke class."""

    def __init__(
        self,
        *,
        provider_id: str,
        name: str,
        category: str,
        site_url: str,
        profile_url_template: str,
        browser_user_agent: bool = False,
        not_found_markers: tuple[str, ...] = (),
    ) -> None:
        self._metadata = ProviderMetadata(
            id=provider_id,
            name=name,
            category=category,
            site_url=site_url,
            profile_url_template=profile_url_template,
            method=QueryMethod.STATUS_CODE,
            notes="HTTP status/profile check.",
        )
        self._browser_user_agent = browser_user_agent
        self.not_found_markers = not_found_markers

    @property
    def metadata(self) -> ProviderMetadata:
        return self._metadata

    def normalize_username(self, username: str) -> str:
        return username.strip().lstrip("@")

    def profile_url(self, username: str) -> str:
        safe = quote(self.normalize_username(username), safe="._-~")
        return self._metadata.profile_url_template.format(username=safe)

    def build_request(self, username: str) -> ProbeRequest:
        request = ProbeRequest(
            url=self.profile_url(username),
            method="GET",
            headers=dict(self.default_headers),
            allow_redirects=True,
        )
        if self._browser_user_agent:
            headers = dict(request.headers)
            headers["User-Agent"] = _BROWSER_USER_AGENT
            request = ProbeRequest(
                url=request.url,
                method=request.method,
                headers=headers,
                allow_redirects=True,
            )
        return request


def _row_to_provider(row: str) -> TableProvider:
    provider_id, name, category, site_url, template, flags = (
        part.strip() for part in row.split("|")
    )
    browser_ua = "b" in flags
    markers: tuple[str, ...] = ()
    if "!" in flags:
        raw = flags.split("!", 1)[1]
        markers = tuple(marker.strip() for marker in raw.split(";") if marker.strip())
    return TableProvider(
        provider_id=provider_id,
        name=name,
        category=category,
        site_url=site_url,
        profile_url_template=template,
        browser_user_agent=browser_ua,
        not_found_markers=markers,
    )


def extra_rows() -> list[str]:
    """Return every pipe-delimited platform row from the extra catalog chunks."""
    chunks = (
        CHUNK_DEVELOPMENT,
        CHUNK_SOCIAL,
        CHUNK_GAMING,
        CHUNK_CREATIVE,
        CHUNK_VIDEO,
        CHUNK_BLOGGING,
        CHUNK_KNOWLEDGE,
        CHUNK_FINANCE,
        CHUNK_EDUCATION,
        CHUNK_NEWS,
        CHUNK_SECURITY,
        CHUNK_TECH,
        CHUNK_FORUMS,
        CHUNK_EXPANSION,
        CHUNK_WAVE3,
        CHUNK_WAVE4,
        CHUNK_WAVE5,
    )
    rows: list[str] = []
    for chunk in chunks:
        for line in chunk.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                rows.append(stripped)
    return rows


def build_extra_providers() -> list[TableProvider]:
    """Build TableProvider instances from the extra catalog, rejecting duplicates."""
    providers: list[TableProvider] = []
    seen: set[str] = set()
    for row in extra_rows():
        provider = _row_to_provider(row)
        provider_id = provider.metadata.id
        if provider_id in seen:
            raise ValueError(f"Duplicate extra provider id: {provider_id}")
        seen.add(provider_id)
        providers.append(provider)
    return providers
