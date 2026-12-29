# Unforgotten

**Unforgotten** is an original, professional OSINT command-line tool for checking public usernames across multiple platforms.

It is inspired by the *problem space* of tools like Sherlock, but it is **not** a fork, copy, or derivative codebase. The architecture, code, and CLI are implemented from scratch for this repository.

> **Important:** A username match only indicates that the same username exists on a platform. It does **not** prove the same real-world identity behind those accounts.

## Contents

- [Current release](#current-release)
- [Features](#features)
- [Quick start](#quick-start)
- [Usage](#usage)
- [CLI options](#cli-options)
- [Output and evidence](#output-and-evidence)
- [Built-in platforms](#built-in-platforms)
- [Architecture](#architecture)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Platform support](#platform-support)
- [Ethical use](#ethical-use)
- [Credits](#credits)
- [Roadmap](#roadmap)
- [License](#license)

## Current release: v0.5.0

| | |
| --- | --- |
| Platforms | **177** across 13 categories |
| Tests | **532** passing (`python -m pytest`) |
| Runtime | Python 3.10+ (CI on 3.10–3.13; Windows, Linux, macOS) |
| Challenge solvers | FlareSolverr, curl_cffi TLS impersonation, Playwright/Chrome (auto chain) |

- **177 built-in platforms** across development, social, tech, gaming, creative, data, security, blogging, video, education, knowledge, finance, and news. Recent additions include Qiita, Zenn, note, roadmap.sh, Tapas, Flipboard, Wakelet, Gab, HackerRank, Exercism, Kick, Mixcloud, Gravatar, Linktree, Write.as, Observable, Twitch, 16 Discourse forums, 5 Stack Exchange sites, 3 GitLab instances, and 3 Lemmy instances.
- **Anti-bot/challenge handling**: status-aware challenge-page detection (strong Cloudflare/DDoS-Guard/Turnstile/AWS WAF interstitials under any status; generic captcha/bot-script markers only on blocked statuses or challenge-shaped small pages; never on normal pages carrying reCAPTCHA config or bot-management scripts), `cf-mitigated`, same-origin warmup cookie fetch, per-host cooldown, retry with rotated browser profile, and provider fallback endpoints when a primary probe is blocked.
- **Challenge bypass** via `--bypass-challenges` (on by default under `--ghost`): when a host serves an interstitial or blocks the httpx TLS handshake, a solver backend clears it once per host; clearance cookies and the matching User-Agent are replayed on the shared client and a clean solved page is evaluated directly. Backends: FlareSolverr service, curl_cffi browser TLS/HTTP2 impersonation, and local Playwright Chromium with system Chrome/Edge fallback, anti-automation init script, and Turnstile checkbox clicking.
- **Stealth mode** via `--stealth`: one pinned browser identity per host (UA + Accept-Language + matching Client Hints), coherent `Sec-Fetch-*`/`Origin`/`Referer` shaped by request kind (document navigation vs JSON fetch), shuffled provider order, and request jitter. Identity only rotates on a blocked retry.
- **Ghost preset** via `--ghost`: stealth + human-like log-normal pacing with occasional reading pauses + one request at a time per host + host quarantine after repeated anti-bot blocks (remaining probes for that host resolve as `unknown` with `quarantine:<host>` evidence instead of hammering it) + challenge bypass.
- **Graph round trips, report packs & correlation**: JSON and GraphML graphs import back into any graph store (`graph import` with `--dry-run`, merge/upsert semantics, invalid rows skipped and counted), report packs bundle rendered reports, investigation JSON and optional graph bundles with a SHA-256 manifest that `report verify` checks, and `graph correlate` (plus `/api/correlate` in the graph UI) scores cross-platform corroboration per username from linked profiles, confidence, category and domain diversity.
- **Reliability fixes**: TryHackMe now uses its public profile JSON API, Lemmy handles missing users returned as HTTP 400 (`couldnt_find_person`), the generic `access denied` phrase no longer flags normal pages that merely contain that text, IFTTT ignores embedded `404` JSON on real profiles, and openSUSE Build Service distinguishes missing users on HTTP 200.
- **Interactive shell + animated hero**: running `unforgotten` with no arguments on a TTY (or `unforgotten shell`) opens a centered green shaded ASCII eye emblem that keeps moving while the prompt is idle, followed by the wordmark, tagline, hint line (`/ commands · @ usernames · /exit · ? help`), rule, and a line-edited prompt with the placeholder `put the username here.`, history, and slash commands (`/scan`, `/stealth`, `/ghost`, `/platforms`, `/history`, `/graph`, `/cache`, `/config`, `/report`, `/intro`, `/help`, `/exit`). After every completed scan the shell asks whether to save an export file, then clears and reloads the interface with the live eye. `unforgotten intro` replays the hero; non-TTY runs print help/static output so pipes and CI stay clean.
- **GitHub token support**: set `GITHUB_TOKEN` or `GH_TOKEN` to use authenticated GitHub API requests (higher rate limit) with automatic HTML-profile fallback.
- **Streaming output** via `--json-lines` (one JSON object per result, plus a final summary line).
- **Config-aware defaults**: `output.show_progress`, `output.verbose`, `output.default_format`, `output.animate`, `favorite_platforms`, and `scan.follow_redirects` are applied.

## Features

- Async username scans across multiple platforms (httpx + asyncio)
- Single or multiple username checks, including file input (`--file usernames.txt`)
- Per-scan controls for timeout, concurrency, and retries
- Evidence-based results: `found`, `not_found`, `unknown`, `error`, `invalid` — each with confidence, reason, and evidence
- Local entity graph (SQLite): usernames/profiles/providers/URLs + edges + evidence, with JSON/GraphML export **and import round trips**, cross-platform correlation scoring (`graph correlate`), domain enrichment (`graph enrich`: DNS-over-HTTPS, RDAP, WHOIS -> IP/NS/MX/registrar entities + evidence), and shareable report packs with SHA-256 verification (`report pack` / `report verify`) (Maltego-style foundation)
- Anti-bot challenge detection (reported as `unknown`, never a false `found`)
- Block/challenge bypass tactics: rotated browser headers, per-host rate cooldown, same-origin warmup, retry on 403/408/425/429/5xx, provider fallback endpoints, and interactive challenge solving through FlareSolverr, curl_cffi TLS impersonation, or Playwright/Chrome (clearance cookies replayed per host)
- Redirect-to-login/challenge detection (never counted as a found profile)
- Platform and category filters, exclusions, and a max-platform cap
- Status and confidence filters (`--status`, `--min-confidence`, `--found-only`)
- Output modes: Rich table, `--all`, `--exploded` evidence view, `--quiet`, `--json`, `--json-lines`
- Report exports: JSON, CSV, TXT, HTML, and Markdown
- Local SQLite cache with TTL and stats (scan results + domain enrichment reports), plus saved investigation history and `history diff` to compare two scans
- Watchlist (`watch add/list/show/remove/run`): re-check usernames on an interval (`--every 6h`), diff found profiles against the saved baseline (new, removed, confidence/URL/category changes), persist the last error per watch, run only due watches (`--due`), and exit `3` with `--fail-on-change` for cron/Task Scheduler automation
- Bounded `Retry-After` handling (numeric seconds or HTTP-date)
- Stealth mode: pinned per-host browser identity, request-kind-aware fetch headers, shuffled provider order, and request delay/jitter
- Ghost mode: `--ghost` preset with human pacing (`--human-pacing`), per-host concurrency 1 (`--host-concurrency`), host quarantine (`--host-block-limit`), and challenge bypass (`--bypass-challenges`)
- Challenge bypass backends: FlareSolverr HTTP service (`--challenge-solver flaresolverr`), curl_cffi TLS impersonation (`pip install "unforgotten[tls]"`, `--challenge-solver curl_cffi`), local Playwright Chromium/Chrome (`pip install "unforgotten[browser]"` + `playwright install chromium`, or an installed Chrome/Edge), or the `auto` chain; `--no-bypass-challenges` disables it under ghost
- Proxy and custom User-Agent support
- GitHub auth via `GITHUB_TOKEN`/`GH_TOKEN` environment variables
- Interactive shell (`unforgotten` / `unforgotten shell`) with a continuously animated ASCII eye hero, `put the username here.` placeholder, post-scan save prompt with interface reload, line editing, history, and slash commands
- Terminal UI: color output, progress bar, live hit ticker, and optional animations (`--animate`, TTY only)
- Cross-platform paths and configuration (Windows, Linux, macOS)
- Plain output fallback for automation (`--no-color`, `--quiet`, `--json`, `--json-lines`)

## Quick start

### Requirements

- Python 3.10+ (tested on 3.10–3.13)
- Windows 10/11, Linux, or macOS

### Install from source

```bash
git clone https://github.com/iyesska/Unforgotten.git
cd Unforgotten
python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux/macOS
# source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

### Optional extras

| Extra | Installs | Enables |
| --- | --- | --- |
| `.[http2]` | `httpx[http2]` | HTTP/2 on the scanning client when the server supports it |
| `.[tls]` | `curl_cffi` | `--challenge-solver curl_cffi` browser TLS/HTTP2 impersonation |
| `.[browser]` | `playwright` | `--challenge-solver playwright` (then `python -m playwright install chromium`, or use installed Chrome/Edge) |
| `.[bypass]` | `curl_cffi` + `playwright` | Both challenge solver backends |
| `.[dev]` | `pytest`, `pytest-asyncio`, `ruff` | Test suite and linting |

```bash
python -m pip install -e ".[dev]"
python -m pip install -e ".[bypass]"
```

### Run

```bash
unforgotten --version
unforgotten --help
```

You can also invoke it as `python -m unforgotten ...`.

## Usage

### Interactive shell and animated hero

Run `unforgotten` with no arguments on a TTY (or `unforgotten shell` explicitly) to open the interactive prompt:

```text
unforgotten
unforgotten shell
unforgotten shell --ghost          # start with the ghost preset enabled
unforgotten intro                  # replay the hero screen only (static on non-TTY)
unforgotten intro --no-animate     # print the settled hero frame without animation
```

On a TTY the hero plays a short shaded ASCII animation (the eye opens), then centers the wordmark, tagline, hint line, rule, and prompt with a dim placeholder (`put the username here.`). The eye keeps animating while the prompt waits for input. When a scan finishes, the shell asks `Save results to a file? [y/N]` (and for a path when confirmed), exports JSON/CSV/TXT/HTML/MD based on the extension, then clears and reloads the interface with the live eye. The prompt supports cursor keys, Home/End, Delete, Ctrl+U, Ctrl+L, and Up/Down history. Non-TTY invocations (pipes, CI) skip the animation and print plain help or static text so scripts are never fed escape codes.

Inside the shell:

| Input | Effect |
| --- | --- |
| `alice` or `@alice` | Scan the username(s), inheriting the session's `/stealth` or `/ghost` mode; asks whether to save the results and reloads the interface afterward |
| `/scan alice --export out.json` | Run a scan with any `scan` flags |
| `/stealth [on\|off]` / `/ghost [on\|off]` / `/bypass [on\|off]` | Toggle session modes; `/ghost on` implies stealth + challenge bypass, `/stealth off` clears ghost, `/bypass` flips solving independently |
| `/platforms [query]` / `/platform <id>` | List/search platforms or show one platform |
| `/history [limit]`, `/graph [args]`, `/cache [cmd]`, `/config`, `/report <args>` | Forward to the matching CLI subcommand |
| `/intro`, `/clear`, `/help` / `?`, `/exit` / `/quit` | Replay hero, clear + redraw hero, help table, leave |

Session mode toggles apply to every scan started from the prompt unless the scan line passes `--ghost`, `--stealth`, `--bypass-challenges`, or `--no-bypass-challenges` itself. Shell history is in-memory for the session.

### Scan one username

```bash
unforgotten scan alice
```

### Scan multiple usernames

```bash
unforgotten scan alice bob charlie
```

### Scan from file

```bash
unforgotten scan --file usernames.txt
```

`usernames.txt` format:

```text
# comments are ignored
alice
bob
charlie_dev
```

### Discover and filter platforms

```bash
unforgotten platforms list
unforgotten platforms list --category development
unforgotten platforms list --search graphql
unforgotten platforms search discourse
unforgotten platforms categories
unforgotten platforms info github

unforgotten scan alice --platform github --platform reddit
unforgotten scan alice --category development
unforgotten scan alice --exclude-category gaming --max-platforms 20
```

### Stealth mode and pacing

```bash
unforgotten scan alice --stealth
unforgotten scan alice --stealth --delay-ms 100 --jitter-ms 400 --concurrency 5
unforgotten scan alice --ghost
unforgotten scan alice --stealth --human-pacing --host-concurrency 1 --host-block-limit 3
```

Stealth mode pins one coherent browser identity per host (current stable Chrome/Edge/Firefox/Safari profiles with a matching User-Agent, Accept-Language, and Chromium Client Hints when applicable) instead of rotating on every request to the same host, swaps the generic `Accept` header for a browser-style value (while keeping JSON `Accept` on API providers), and shapes the rest of the headers after the request kind: HTML probes look like address-bar navigations (`Sec-Fetch-Mode: navigate`, `Sec-Fetch-Site: none`), while JSON-only API probes look like fetch/XHR calls (`Sec-Fetch-Mode: cors`, `Sec-Fetch-Dest: empty`, `Origin` and `Referer` set to the provider site URL, no `Upgrade-Insecure-Requests`). Provider order is shuffled; output order still follows the requested provider order. A blocked retry rotates the host's identity so later probes for that host inherit the new persona.

- `--delay-ms`: fixed delay before each request (default `0`)
- `--jitter-ms`: pacing spread in milliseconds (default `250` when `--stealth` is set, `400` under `--ghost`; config default is `0`). In stealth it is a uniform `0..N` ms addition.
- `--human-pacing`: replace uniform jitter with a right-skewed log-normal think time (median body about half the jitter value, capped at 2x) plus a ~7% chance of a 0.4–2.5 s reading pause; still bounded by `MAX_DELAY_MS` (60 s). Config key: `scan.human_pacing`.
- `--host-concurrency`: max concurrent requests per host (default `2`; `--ghost` sets `1`). Config key: `scan.host_concurrency`.
- `--host-block-limit`: after N real anti-bot blocks (`403/429/5xx` or a challenge marker) on one host, quarantine it for the rest of the scan; remaining probes to that host resolve instantly as `unknown` with `evidence: quarantine:<host>` and no further requests are sent. `0` disables (default); `--ghost` sets `3`. Config key: `scan.host_block_limit`.
- `--ghost`: preset that turns on stealth, human pacing, host concurrency `1`, host block limit `3`, and challenge bypass. Explicit `--host-concurrency`, `--host-block-limit`, `--jitter-ms`, `--delay-ms`, and `--no-bypass-challenges` flags override the preset; in the Python API (`app.scan(ghost=True, human_pacing=False)`) explicit knobs win there too.

An explicit `--user-agent` always wins. Provider-specific browser User-Agents are preserved.

### Anti-bot challenge bypass

Detection alone still leaves a challenged host as `unknown`. With `--bypass-challenges` (included in `--ghost`), the engine calls a solver **once per host** when a probe hits a challenge or edge block, then replays what the browser produced:

1. The solver fetches the blocked profile URL with a browser fingerprint or drives a real browser, clears the interstitial where a browser is involved (Cloudflare/Turnstile, DDoS-Guard, DataDome, hCaptcha, JS challenge), and returns the clearance cookies, the browser User-Agent, and the solved page.
2. Unforgotten loads the cookies into the shared HTTP client for that host, pins that User-Agent (and strips Client Hints that would not match), and evaluates the solved page directly when it is clean.
3. If the solver only produced cookies (the returned page still shows an interstitial), the next retry goes out with the clearance cookies and matching User-Agent. Later probes on the same host reuse them; a solved probe does not count toward host quarantine.
4. If no solver is reachable, the probe falls back to the existing `unknown` + evidence behavior. Nothing crashes and no false `found`/`not_found` is produced.

Backends:

| Backend | Flag | Clears | Notes |
| --- | --- | --- | --- |
| FlareSolverr | `flaresolverr` | JS challenges, Cloudflare/Turnstile, many WAF interstitials | External service, best clearance rate; endpoint defaults to `$FLARESOLVERR_URL` or `http://127.0.0.1:8191/v1` |
| curl_cffi | `curl_cffi` | Edge WAFs that reject httpx's TLS/HTTP2 fingerprint with 403 | Pure HTTP request with a real Chrome TLS/HTTP2 fingerprint; no JS executed |
| Playwright | `playwright` | JS challenges, Turnstile checkbox, cookie-setting redirects | Drives bundled Chromium, or falls back to installed Chrome/Edge; masks `navigator.webdriver` with an init script and clicks a Turnstile checkbox when present |
| auto | `auto` (default) | Tries FlareSolverr, then curl_cffi, then Playwright | Each backend that isn't installed/available is skipped cleanly |

```bash
# 1) FlareSolverr service (recommended; Docker)
docker run -d --name flaresolverr -p 8191:8191 \
  -e LOG_LEVEL=info ghcr.io/flaresolverr/flaresolverr:latest
unforgotten scan alice --bypass-challenges --challenge-solver flaresolverr
# endpoint defaults to $FLARESOLVERR_URL or http://127.0.0.1:8191/v1
unforgotten scan alice --bypass-challenges --challenge-solver-url http://127.0.0.1:8191/v1

# 2) curl_cffi TLS/HTTP2 impersonation (optional extra; beats edge WAFs that reject httpx's TLS fingerprint)
python -m pip install -e ".[tls]"
unforgotten scan alice --bypass-challenges --challenge-solver curl_cffi

# 3) Local Playwright Chromium/Chrome (optional extra; falls back to installed Chrome/Edge)
python -m pip install -e ".[browser]"
python -m playwright install chromium
unforgotten scan alice --bypass-challenges --challenge-solver playwright

# 4) Auto (default when --challenge-solver is not given): FlareSolverr, curl_cffi, then Playwright
unforgotten scan alice --bypass-challenges
unforgotten scan alice --ghost                          # ghost includes bypass (auto)
unforgotten scan alice --ghost --no-bypass-challenges   # ghost without solving
```

Flags and config keys:

- `--bypass-challenges` / `--no-bypass-challenges`: enable or disable solving (config `scan.bypass_challenges`, default `false`).
- `--challenge-solver auto|flaresolverr|curl_cffi|playwright|off`: backend (config `scan.challenge_solver`, default `auto`).
- `--challenge-solver-url URL`: FlareSolverr endpoint; falls back to `$FLARESOLVERR_URL` then `http://127.0.0.1:8191/v1` (config `scan.challenge_solver_url`).
- `--challenge-timeout SECONDS`: cap per challenge (config `scan.challenge_timeout`, default `45`).

In the shell, `/bypass [on|off]` toggles session solving (`/ghost on` turns it on, `/ghost off` turns it off), and `/scan alice --bypass-challenges --challenge-solver flaresolverr` works with any scan flag.

### Anti-bot / 404 recovery

- Challenge/edge-block pages (Cloudflare/DDoS-Guard/Turnstile/Recaptcha and similar markers) are classified as `unknown` evidence, never as `found` or `not_found`.
- Blocked/rate-limited probes (403/408/425/429/5xx) retry with backoff, honor `Retry-After` (seconds or HTTP-date), and rotate headers/profile on the next attempt.
- On challenge, the engine performs a same-origin warmup request to pick up cookies before retrying the probe.
- Per-host cooldown prevents hammering a host that is already blocking.
- Providers can declare fallback endpoints (for example GitHub API -> HTML profile, Reddit about.json -> old.reddit/about.json and listing endpoint); fallbacks are tried automatically after a blocked primary.
- Redirects to login/challenge paths are treated as blocked (`unknown`), not a profile match.
- Optional HTTP/2 is used automatically when `h2` is installed (`pip install "unforgotten[http2]"`).

### GitHub rate limits

Set `GITHUB_TOKEN` or `GH_TOKEN` to send authenticated GitHub API requests (higher rate limit). If the API is blocked/rate-limited, Unforgotten falls back to the public HTML profile page.

### Proxy and custom User-Agent

```bash
unforgotten scan alice --proxy http://127.0.0.1:8080
unforgotten scan alice --user-agent "my-research-client/1.0"
```

The proxy and TLS verification setting are also forwarded to the configured challenge solver backends.

### Output modes

```bash
# show all statuses, including not_found
unforgotten scan alice --all

# expanded evidence per result
unforgotten scan alice --all --exploded

# print only found profile URLs
unforgotten --no-color scan alice --quiet

# machine-readable JSON
unforgotten --no-color scan alice --platform github --platform reddit --json

# streaming NDJSON (one object per result, plus a final summary object)
unforgotten --no-color scan alice --json-lines

# filter results
unforgotten scan alice --status found --min-confidence medium
unforgotten scan alice --found-only
```

### Export results

```bash
unforgotten scan alice --export report.json
unforgotten scan alice --export report.csv
unforgotten scan alice --export report.html
unforgotten scan alice --export report.txt
unforgotten scan alice --export report.md
unforgotten scan alice --export report.md --format md

# export only found results
unforgotten scan alice --export report.json --only-found-export

# automation: exit with code 3 if at least one match is found
unforgotten scan alice --quiet --fail-on-found
```

### History

```bash
unforgotten history
unforgotten history --limit 10
unforgotten history --show <investigation_id>
unforgotten history diff <old_id> <new_id>
unforgotten history diff <old_id> <new_id> --json
unforgotten history clear --yes
```

### Watchlist (monitor usernames for changes)

```bash
unforgotten watch add alice --every 6h
unforgotten watch add alice -p github -p reddit -c development --every 1d
unforgotten watch list
unforgotten watch list --json
unforgotten watch show alice
unforgotten watch run alice
unforgotten watch run --due --json
unforgotten watch run --due --fail-on-change   # exit 3 when any watch changed (cron/automation)
unforgotten watch remove alice
```

The first `watch run` establishes the baseline of found profiles (no change alert). Later runs compare the current found snapshot per provider and report `+` new profiles, `-` removed profiles, and `~` changes (confidence, profile URL, category, provider name). Every run is saved as a normal investigation (history + graph projection), and re-adding an existing watch updates its filters/interval while keeping its baseline. Platform names or ids resolve to canonical ids, unknown platforms/categories are rejected, and intervals accept `30m`, `6h`, `1d`, or plain seconds (minimum 60s).

### Export a previous investigation

```bash
unforgotten report export --id <investigation_id> --output report.json
unforgotten report export --output latest-report.html
unforgotten report export --output latest.md --format md

# shareable report pack: reports + investigation.json + manifest with SHA-256 checksums
unforgotten report pack --output pack.zip --formats html,md,txt
unforgotten report pack --output alice-pack.zip --username alice --depth 2   # + graph.json/graph.graphml
unforgotten report verify pack.zip
unforgotten report verify pack.zip --json
```

### Cache

```bash
unforgotten cache path
unforgotten cache stats
unforgotten cache clear
```

Caching is enabled by default with a 900-second TTL. Use `--no-cache` to bypass it for a scan.

### `graph` (entity graph / workspace)

```bash
# inspect local graph store
unforgotten graph path
unforgotten graph stats
unforgotten graph entities --type username --limit 50
unforgotten graph entities --search alice --json
unforgotten graph evidence --username alice
unforgotten graph transforms --search github

# pivot: run one provider transform and project into graph
unforgotten graph pivot alice --transform github

# local pivot (no network): profile/url -> domain
unforgotten graph local-pivot <profile_entity_id>

# optional case/workspace
unforgotten graph case create "Investigation Alpha"
unforgotten graph case add-entity <case_id> <entity_id>
unforgotten graph case remove-entity <case_id> <entity_id>
unforgotten scan alice --case <case_id>
unforgotten graph pivot alice --transform github --case <case_id>

# show a username neighborhood (JSON, includes nodes/edges/evidence)
unforgotten graph subgraph --username alice --depth 2

# run any transform on an entity (local or provider)
unforgotten graph run <entity_id> --transform domain-to-url

# export graph for Gephi/Cytoscape (or other graph tools)
unforgotten graph export --output graph.json
unforgotten graph export --username alice --output alice.graphml

# import/round-trip a graph bundle (JSON or GraphML; merges into the local store)
unforgotten graph import alice.graphml --dry-run
unforgotten graph import alice.graphml

# cross-platform correlation scoring (profiles, confidence, categories, domains)
unforgotten graph correlate
unforgotten graph correlate alice --min-score 30 --json

# local JSON API + minimal graph UI
unforgotten graph serve --host 127.0.0.1 --port 8787
# then open http://127.0.0.1:8787/ui
# API also exposes /api/cases, /api/case-members?case=<case_id>, /api/entities?search=...,
# /api/correlate?limit=50&min_score=0

# backfill / maintenance
unforgotten graph build-from-history
unforgotten graph clear --yes
```

Scans project results into a local SQLite graph (`graph.db`) with entities (usernames/profiles/providers/URLs/domains/cases), edges, and evidence. Providers are exposed as graph transforms (`provider:<id>`) and there are local pivots (e.g. profile/URL -> domain) so a username can be expanded like a Maltego-style workflow. Scans/pivots can be attached to a case (`--case <case_id>`).

### Domain enrichment (DNS / RDAP / WHOIS)

```bash
unforgotten graph enrich example.com
unforgotten graph enrich example.com --connector dns --connector rdap --json
unforgotten graph enrich example.com --no-graph --timeout 5
unforgotten graph enrich example.com --case <case_id>
```

Auto-enrich during a scan with `--enrich`:

```bash
unforgotten scan alice --enrich                              # enrich up to 3 discovered domains (all connectors)
unforgotten scan alice --enrich --enrich-limit 5 --enrich-connector dns
unforgotten watch run --due                                  # watch runs use the same scan path; pass filters via watch add
```

When `--enrich` is set, domains from found profile URLs are deduplicated, capped by `--enrich-limit` (default 3, `0` disables), enriched with the selected connectors, projected into the graph (linked to `--case` when given), and cached in `cache.db` for the configured cache TTL. Repeat scans reuse cached reports (shown as `(cached)`) unless `--no-cache` is used. Per-domain results are stored in `investigation.options["enrichment"]` and printed after the scan summary.

Runs three connectors against a domain and projects the results into the graph:

- **DNS** via DNS-over-HTTPS (Google JSON API): `A`, `AAAA`, `CNAME`, `NS`, `MX` (with priorities), and `TXT` records.
- **RDAP** via `rdap.org`: registrar, registrant, registration/update/expiration events, status flags, and nameservers.
- **WHOIS**: queries `whois.iana.org`, follows the `refer:` server, and parses registrar/registrant/dates/nameservers/status.

Each connector can fail independently: partial errors are stored under `errors` in the JSON output, printed as `! connector: message` in text mode, and written to the graph as `domain_<connector>_error` evidence. In the graph, `A`/`AAAA` become IP entities (`RESOLVES_TO`), nameservers/MX/CNAME become domain entities (`LINKS_TO`), the registrar becomes a `SOURCE` entity, and DNS/RDAP/WHOIS summaries become evidence records. `--no-graph` only prints records; `--json` returns the full report plus `graph` write counts (`null` when skipped).

### Configuration

```bash
unforgotten config path
unforgotten config init
unforgotten config show
```

Configuration is stored in an OS-appropriate user config directory via `platformdirs`. Defaults look like:

```yaml
scan:
  timeout: 10.0
  concurrency: 25
  retries: 1
  verify_tls: true
  follow_redirects: true
  include_nsfw: false
  max_platforms: null
  proxy: null
  user_agent: "Unforgotten/0.5.0 (+https://github.com/iyesska/Unforgotten)"
  stealth: false
  delay_ms: 0
  jitter_ms: 0
  human_pacing: false
  host_concurrency: 2
  host_block_limit: 0
  warmup_on_challenge: true
  bypass_challenges: false
  challenge_solver: auto
  challenge_solver_url: null
  challenge_timeout: 45.0
output:
  color: true
  show_progress: true
  verbose: false
  default_format: table
  animate: false
cache:
  enabled: true
  ttl_seconds: 900
favorite_platforms: []
```

## CLI options

### Global

- `--version`: print version and exit
- `--no-color`: disable colored output
- `--verbose`: enable verbose logging
- No subcommand on a TTY: opens the interactive shell. On a non-TTY: prints help and exits `0`.

### `shell` / `intro`

- `shell`: open the interactive prompt (`--no-animate`, `--stealth`, `--ghost`, `--bypass-challenges` to set the starting state)
- `intro`: print the hero screen (`--no-animate` for the static settled frame)

### `scan`

- `--file, -f`: load usernames from file
- `--platform, -p`: include platform id/name (repeatable)
- `--category, -c`: include category (repeatable)
- `--exclude-platform` / `--exclude-category`: exclude filters (repeatable)
- `--max-platforms`: cap number of platforms after filters
- `--timeout`: request timeout in seconds
- `--concurrency`: max concurrent requests
- `--retries`: retry count for transient failures
- `--proxy`: HTTP/HTTPS proxy
- `--user-agent`: custom User-Agent header
- `--stealth`: pinned per-host browser identity, coherent fetch headers, shuffled provider order, and request jitter
- `--delay-ms`: fixed delay before each request (milliseconds)
- `--jitter-ms`: pacing spread per request (uniform `0..N` ms in stealth; default `250` in stealth, `400` in ghost mode)
- `--human-pacing`: log-normal think time with occasional reading pauses
- `--host-concurrency`: max concurrent requests per host (default `2`; ghost uses `1`)
- `--host-block-limit`: quarantine a host after N anti-bot blocks (`0` disables; ghost uses `3`)
- `--bypass-challenges` / `--no-bypass-challenges`: solve interstitials via the configured backend and replay clearance cookies/UA (ghost enables it)
- `--challenge-solver auto|flaresolverr|curl_cffi|playwright|off`: solver backend (default `auto`: FlareSolverr, then curl_cffi, then Playwright/Chrome)
- `--challenge-solver-url`: FlareSolverr endpoint (default `$FLARESOLVERR_URL` or `http://127.0.0.1:8191/v1`)
- `--challenge-timeout`: seconds per solve attempt (default `45`)
- `--ghost`: stealth + human pacing + host concurrency `1` + host block limit `3` + challenge bypass
- `--include-nsfw`: include NSFW providers when available
- `--no-cache`: bypass local cache
- `--no-history`: do not persist the scan in history
- `--found-only`: show only found matches
- `--all`: show all statuses, including not found
- `--status`: filter by status (`found|not_found|unknown|error|invalid`)
- `--min-confidence`: `low|medium|high`
- `--export` / `--format`: export report as `json|csv|txt|html|md`
- `--only-found-export`: include only found results in the export
- `--fail-on-found`: exit with code `3` when at least one match is found
- `--no-banner` / `--animate`: banner and terminal animations (TTY only; also `output.animate: true`)
- `--no-progress`: disable progress bar
- `--exploded`: expanded evidence per result
- `--quiet`: print only found profile URLs
- `--json`: print full scan result as JSON to stdout
- `--json-lines`: stream one JSON object per result as it completes (NDJSON) plus a final summary line

## Output and evidence

Each result records:

- platform and category
- status and confidence
- profile URL (when found) and final URL
- reason and evidence
- HTTP status and latency
- detection method and cache hit/miss
- timestamp

Status meanings:

| Status | Meaning |
| --- | --- |
| `found` | The provider's rules matched an existing public profile |
| `not_found` | The provider's rules matched a missing/deleted profile |
| `unknown` | Blocked, challenged, rate-limited, redirected to login, or ambiguous response; never treated as a match |
| `error` | Network/transport failure or provider could not build/evaluate the request |
| `invalid` | Username is not valid for that platform's rules |

This makes it clear why a result was classified as `found`, `not_found`, `unknown`, `error`, or `invalid` instead of trusting a bare yes/no.

## Built-in platforms

Unforgotten ships with a curated catalog of **177 platforms**:

| Category | Providers |
| --- | ---: |
| development | 54 |
| social | 30 |
| tech | 27 |
| creative | 14 |
| gaming | 11 |
| video | 7 |
| blogging | 8 |
| data | 6 |
| security | 6 |
| education | 5 |
| finance | 3 |
| knowledge | 3 |
| news | 3 |

Provider families include Discourse forums (Home Assistant, Obsidian, Tailscale, KiCad, Blender Artists, Godot, Unity, NixOS, LLVM, JuliaLang, Ruby on Rails, Elm, Postman, Krita, and more), GitLab instances (KDE Invent, Framagit, Debian Salsa), Stack Exchange sites (Security, Server Fault, Ask Different, Mathematics, Arqade), Lemmy instances, PeerTube instances, and standalone sites such as GitHub, GitLab, Codeberg, Gitea, SourceHut, Bitbucket, npm, PyPI, crates.io, Docker Hub, Reddit, Mastodon, Bluesky, Figma, Audius, Observable, Twitch, Kick, HackerRank, Exercism, Mixcloud, Gravatar, Linktree, Write.as, Neocities, Kattis, The StoryGraph, StackBlitz, Tildes, and more.

Use these commands to inspect the exact catalog in your installed version:

```bash
unforgotten platforms list
unforgotten platforms categories
unforgotten platforms search discourse
unforgotten platforms info github
```

<details>
<summary>Full catalog (177 platforms)</summary>

| Platform | ID | Category | Method | Profile URL |
| --- | --- | --- | --- | --- |
| Hashnode | `hashnode` | blogging | `status_code` | https://hashnode.com/@{username} |
| Medium | `medium` | blogging | `status_code` | https://medium.com/@{username} |
| Neocities | `neocities` | blogging | `status_code` | https://neocities.org/site/{username} |
| note | `note` | blogging | `json_markers` | https://note.com/{username} |
| Substack | `substack` | blogging | `status_code` | https://{username}.substack.com/ |
| WordPress.org | `wordpress` | blogging | `status_code` | https://profiles.wordpress.org/{username}/ |
| Write.as | `writeas` | blogging | `status_code` | https://write.as/{username} |
| Zenn | `zenn` | blogging | `json_markers` | https://zenn.dev/{username} |
| Audius | `audius` | creative | `json_markers` | https://audius.co/{username} |
| Blender Artists | `blenderartists` | creative | `json_markers` | https://blenderartists.org/u/{username} |
| DeviantArt | `deviantart` | creative | `status_code` | https://www.deviantart.com/{username} |
| Dribbble | `dribbble` | creative | `status_code` | https://dribbble.com/{username} |
| Figma | `figma` | creative | `status_code` | https://www.figma.com/@{username} |
| Freesound | `freesound` | creative | `status_code` | https://freesound.org/people/{username}/ |
| Giphy | `giphy` | creative | `body_markers` | https://giphy.com/{username} |
| Gumroad | `gumroad` | creative | `status_code` | https://gumroad.com/{username} |
| Instructables | `instructables` | creative | `status_code` | https://www.instructables.com/member/{username}/ |
| Krita Artists | `krita-artists` | creative | `json_markers` | https://krita-artists.org/u/{username} |
| Mixcloud | `mixcloud` | creative | `json_markers` | https://www.mixcloud.com/{username}/ |
| Patreon | `patreon` | creative | `status_code` | https://www.patreon.com/{username} |
| SoundCloud | `soundcloud` | creative | `status_code` | https://soundcloud.com/{username} |
| Tapas | `tapas` | creative | `status_code` | https://tapas.io/{username} |
| fast.ai Forums | `fastai-forum` | data | `json_markers` | https://forums.fast.ai/u/{username} |
| Hugging Face Forum | `huggingface-forum` | data | `json_markers` | https://discuss.huggingface.co/u/{username} |
| Kaggle | `kaggle` | data | `status_code` | https://www.kaggle.com/{username} |
| Observable | `observablehq` | data | `status_code` | https://observablehq.com/@{username} |
| PyTorch Forums | `pytorch-forum` | data | `json_markers` | https://discuss.pytorch.org/u/{username} |
| Rasa Forum | `rasa-forum` | data | `json_markers` | https://forum.rasa.com/u/{username} |
| Alpine Linux GitLab | `alpine-gitlab` | development | `json_markers` | https://gitlab.alpinelinux.org/{username} |
| asciinema | `asciinema` | development | `status_code` | https://asciinema.org/~{username} |
| AtCoder | `atcoder` | development | `status_code` | https://atcoder.jp/users/{username} |
| Bitbucket | `bitbucket` | development | `json_markers` | https://bitbucket.org/{username}/ |
| Codeberg | `codeberg` | development | `json_markers` | https://codeberg.org/{username} |
| CodeChef | `codechef` | development | `body_markers` | https://www.codechef.com/users/{username} |
| Codeforces | `codeforces` | development | `json_markers` | https://codeforces.com/profile/{username} |
| Codewars | `codewars` | development | `json_markers` | https://www.codewars.com/users/{username} |
| crates.io | `crates` | development | `json_markers` | https://crates.io/users/{username} |
| Cursor Forum | `cursor-forum` | development | `json_markers` | https://forum.cursor.com/u/{username} |
| Debian Salsa GitLab | `salsa-debian` | development | `json_markers` | https://salsa.debian.org/{username} |
| DEV Community | `devto` | development | `json_markers` | https://dev.to/{username} |
| Dgraph Discuss | `dgraph-discuss` | development | `json_markers` | https://discuss.dgraph.io/u/{username} |
| Docker Hub | `dockerhub` | development | `json_markers` | https://hub.docker.com/u/{username} |
| Elm Discourse | `elm-discourse` | development | `json_markers` | https://discourse.elm-lang.org/u/{username} |
| Exercism | `exercism` | development | `json_markers` | https://exercism.org/profiles/{username} |
| Framagit | `framagit` | development | `json_markers` | https://framagit.org/{username} |
| Gitea.com | `gitea` | development | `json_markers` | https://gitea.com/{username} |
| Gitee | `gitee` | development | `status_code` | https://gitee.com/{username} |
| GitGud.io | `gitgud` | development | `json_markers` | https://gitgud.io/{username} |
| GitHub | `github` | development | `json_markers` | https://github.com/{username} |
| GitHub Gist | `gist` | development | `status_code` | https://gist.github.com/{username} |
| GitLab | `gitlab` | development | `json_markers` | https://gitlab.com/{username} |
| Godot Forum | `godot-forum` | development | `json_markers` | https://forum.godotengine.org/u/{username} |
| HackerEarth | `hackerearth` | development | `status_code` | https://www.hackerearth.com/@{username}/ |
| HackerRank | `hackerrank` | development | `json_markers` | https://www.hackerrank.com/profile/{username} |
| Hugging Face | `huggingface` | development | `status_code` | https://huggingface.co/{username} |
| JuliaLang Discourse | `julialang-discourse` | development | `json_markers` | https://discourse.julialang.org/u/{username} |
| Kattis | `kattis` | development | `status_code` | https://open.kattis.com/users/{username} |
| KDE Invent GitLab | `invent-kde` | development | `json_markers` | https://invent.kde.org/{username} |
| Kotlin Discussions | `kotlin-discussions` | development | `json_markers` | https://discuss.kotlinlang.org/u/{username} |
| Launchpad | `launchpad` | development | `status_code` | https://launchpad.net/~{username} |
| LeetCode | `leetcode` | development | `json_markers` | https://leetcode.com/{username}/ |
| LLVM Discourse | `llvm-discourse` | development | `json_markers` | https://discourse.llvm.org/u/{username} |
| npm | `npm` | development | `status_code` | https://www.npmjs.com/~{username} |
| openSUSE Build Service | `obs` | development | `status_code` | https://build.opensuse.org/users/{username} |
| Packagist | `packagist` | development | `status_code` | https://packagist.org/users/{username}/ |
| Postman Community | `postman-community` | development | `json_markers` | https://community.postman.com/u/{username} |
| Programming.dev | `programming-dev` | development | `json_markers` | https://programming.dev/u/{username} |
| PyPI | `pypi` | development | `status_code` | https://pypi.org/user/{username}/ |
| Python Discourse | `python-discourse` | development | `json_markers` | https://discuss.python.org/u/{username} |
| Qiita | `qiita` | development | `json_markers` | https://qiita.com/{username} |
| Replit | `replit` | development | `status_code` | https://replit.com/@{username} |
| roadmap.sh | `roadmapsh` | development | `status_code` | https://roadmap.sh/u/{username} |
| Ruby on Rails Forum | `rubyonrails-forum` | development | `json_markers` | https://discuss.rubyonrails.org/u/{username} |
| RubyGems | `rubygems` | development | `status_code` | https://rubygems.org/profiles/{username} |
| Rust Users Forum | `rust-forum` | development | `json_markers` | https://users.rust-lang.org/u/{username} |
| SourceForge | `sourceforge` | development | `status_code` | https://sourceforge.net/u/{username}/profile/ |
| SourceHut | `sourcehut` | development | `status_code` | https://sr.ht/~{username}/ |
| Stack Overflow | `stackoverflow` | development | `json_markers` | https://stackoverflow.com/users/{username} |
| StackBlitz | `stackblitz` | development | `status_code` | https://stackblitz.com/@{username} |
| Tor Project GitLab | `tor-gitlab` | development | `json_markers` | https://gitlab.torproject.org/{username} |
| Unity Discussions | `unity-discussions` | development | `json_markers` | https://discussions.unity.com/u/{username} |
| Wappler Community | `wappler-community` | development | `json_markers` | https://community.wappler.io/u/{username} |
| Codecademy | `codecademy` | education | `status_code` | https://www.codecademy.com/profiles/{username} |
| Duolingo | `duolingo` | education | `json_markers` | https://www.duolingo.com/profile/{username} |
| freeCodeCamp Forum | `freecodecamp` | education | `json_markers` | https://forum.freecodecamp.org/u/{username}/summary |
| Mathematics Stack Exchange | `math-stackexchange` | education | `json_markers` | https://math.stackexchange.com/users/{username} |
| Scratch | `scratch` | education | `status_code` | https://scratch.mit.edu/users/{username}/ |
| Liberapay | `liberapay` | finance | `json_markers` | https://liberapay.com/{username} |
| Open Collective | `opencollective` | finance | `status_code` | https://opencollective.com/{username} |
| TradingView | `tradingview` | finance | `status_code` | https://www.tradingview.com/u/{username}/ |
| Arqade (Gaming Stack Exchange) | `gaming-stackexchange` | gaming | `json_markers` | https://gaming.stackexchange.com/users/{username} |
| Chess.com | `chesscom` | gaming | `json_markers` | https://www.chess.com/member/{username} |
| itch.io | `itchio` | gaming | `status_code` | https://itch.io/profile/{username} |
| Lichess | `lichess` | gaming | `json_markers` | https://lichess.org/@/{username} |
| Minecraft (Mojang) | `minecraft` | gaming | `json_markers` | https://namemc.com/profile/{username} |
| Modrinth | `modrinth` | gaming | `json_markers` | https://modrinth.com/user/{username} |
| Monkeytype | `monkeytype` | gaming | `json_markers` | https://monkeytype.com/profile/{username} |
| osu! | `osu` | gaming | `status_code` | https://osu.ppy.sh/users/{username} |
| Roblox | `roblox` | gaming | `json_markers` | https://www.roblox.com/users/profile?username={username} |
| Speedrun.com | `speedruncom` | gaming | `json_markers` | https://www.speedrun.com/users/{username} |
| Steam | `steam` | gaming | `status_code` | https://steamcommunity.com/id/{username} |
| iNaturalist Forum | `inaturalist-forum` | knowledge | `json_markers` | https://forum.inaturalist.org/u/{username} |
| Open Library | `openlibrary` | knowledge | `json_markers` | https://openlibrary.org/people/{username} |
| Wikipedia | `wikipedia` | knowledge | `status_code` | https://en.wikipedia.org/wiki/User:{username} |
| Flipboard | `flipboard` | news | `status_code` | https://flipboard.com/@{username} |
| Hacker News | `hackernews` | news | `json_markers` | https://news.ycombinator.com/user?id={username} |
| Lobsters | `lobsters` | news | `status_code` | https://lobste.rs/u/{username} |
| Bitwarden Community | `bitwarden-community` | security | `json_markers` | https://community.bitwarden.com/u/{username} |
| HackerOne | `hackerone` | security | `status_code` | https://hackerone.com/{username} |
| Information Security Stack Exchange | `security-stackexchange` | security | `json_markers` | https://security.stackexchange.com/users/{username} |
| Let's Encrypt Community | `letsencrypt-community` | security | `json_markers` | https://community.letsencrypt.org/u/{username} |
| Signal Community | `signal-community` | security | `json_markers` | https://community.signalusers.org/u/{username} |
| TryHackMe | `tryhackme` | security | `json_markers` | https://tryhackme.com/p/{username} |
| about.me | `aboutme` | social | `status_code` | https://about.me/{username} |
| AniList | `anilist` | social | `json_markers` | https://anilist.co/user/{username}/ |
| Bluesky | `bluesky` | social | `json_markers` | https://bsky.app/profile/{username} |
| Disqus | `disqus` | social | `status_code` | https://disqus.com/by/{username}/ |
| feddit.org | `feddit-org` | social | `json_markers` | https://feddit.org/u/{username} |
| Gab | `gab` | social | `status_code` | https://gab.com/{username} |
| Geocaching | `geocaching` | social | `status_code` | https://www.geocaching.com/p/default.aspx?u={username} |
| Gravatar | `gravatar` | social | `json_markers` | https://gravatar.com/{username} |
| Hexbear | `hexbear` | social | `json_markers` | https://hexbear.net/u/{username} |
| Keybase | `keybase` | social | `status_code` | https://keybase.io/{username} |
| Kitsu | `kitsu` | social | `json_markers` | https://kitsu.app/users/{username} |
| Lemmy World | `lemmy-world` | social | `json_markers` | https://lemmy.world/u/{username} |
| Lemmy.ca | `lemmy-ca` | social | `json_markers` | https://lemmy.ca/u/{username} |
| Lemmy.dbzer0.com | `lemmy-dbzer0` | social | `json_markers` | https://lemmy.dbzer0.com/u/{username} |
| Lemmy.ml | `lemmy-ml` | social | `json_markers` | https://lemmy.ml/u/{username} |
| Linktree | `linktree` | social | `status_code` | https://linktr.ee/{username} |
| Mastodon (mastodon.social) | `mastodon` | social | `status_code` | https://mastodon.social/@{username} |
| MyAnimeList | `myanimelist` | social | `status_code` | https://myanimelist.net/profile/{username} |
| Myspace | `myspace` | social | `status_code` | https://myspace.com/{username} |
| OpenStreetMap | `openstreetmap` | social | `status_code` | https://www.openstreetmap.org/user/{username} |
| Pinterest | `pinterest` | social | `status_code` | https://www.pinterest.com/{username}/ |
| Pixelfed (pixelfed.social) | `pixelfed` | social | `status_code` | https://pixelfed.social/{username} |
| Reddit | `reddit` | social | `json_markers` | https://www.reddit.com/user/{username}/ |
| sh.itjust.works | `sh-itjust-works` | social | `json_markers` | https://sh.itjust.works/u/{username} |
| Telegram | `telegram` | social | `status_code` | https://t.me/{username} |
| The StoryGraph | `storygraph` | social | `body_markers` | https://app.thestorygraph.com/profile/{username} |
| Tildes | `tildes` | social | `status_code` | https://tildes.net/user/{username} |
| VK | `vk` | social | `status_code` | https://vk.com/{username} |
| Wakelet | `wakelet` | social | `status_code` | https://wakelet.com/@{username} |
| Wattpad | `wattpad` | social | `status_code` | https://www.wattpad.com/user/{username} |
| Arduino Forum | `arduino-forum` | tech | `json_markers` | https://forum.arduino.cc/u/{username} |
| Ask Different | `askdifferent` | tech | `json_markers` | https://apple.stackexchange.com/users/{username} |
| Ask Ubuntu | `askubuntu` | tech | `json_markers` | https://askubuntu.com/users/{username} |
| CachyOS Forum | `cachyos-forum` | tech | `json_markers` | https://discuss.cachyos.org/u/{username} |
| Cloudflare Community | `cloudflare-community` | tech | `json_markers` | https://community.cloudflare.com/u/{username} |
| Discourse Meta | `discourse-meta` | tech | `json_markers` | https://meta.discourse.org/u/{username} |
| Elastic Discuss | `elastic-discuss` | tech | `json_markers` | https://discuss.elastic.co/u/{username} |
| EndeavourOS Forum | `endeavouros-forum` | tech | `json_markers` | https://forum.endeavouros.com/u/{username} |
| Fedora Discussion | `fedora-discussion` | tech | `json_markers` | https://discussion.fedoraproject.org/u/{username} |
| Fly.io Community | `fly-community` | tech | `json_markers` | https://community.fly.io/u/{username} |
| Freelancer | `freelancer` | tech | `json_markers` | https://www.freelancer.com/u/{username} |
| Garuda Linux Forum | `garuda-forum` | tech | `json_markers` | https://forum.garudalinux.org/u/{username} |
| Grafana Community | `grafana-community` | tech | `json_markers` | https://community.grafana.com/u/{username} |
| Home Assistant Community | `home-assistant-community` | tech | `json_markers` | https://community.home-assistant.io/u/{username} |
| IFTTT | `ifttt` | tech | `status_code` | https://ifttt.com/p/{username} |
| KiCad Forum | `kicad-forum` | tech | `json_markers` | https://forum.kicad.info/u/{username} |
| NixOS Discourse | `nixos-discourse` | tech | `json_markers` | https://discourse.nixos.org/u/{username} |
| Obsidian Forum | `obsidian-forum` | tech | `json_markers` | https://forum.obsidian.md/u/{username} |
| OpenAI Developer Community | `openai-community` | tech | `json_markers` | https://community.openai.com/u/{username} |
| Pastebin | `pastebin` | tech | `status_code` | https://pastebin.com/u/{username} |
| Product Hunt | `producthunt` | tech | `status_code` | https://www.producthunt.com/@{username} |
| Server Fault | `serverfault` | tech | `json_markers` | https://serverfault.com/users/{username} |
| Slides | `slides` | tech | `status_code` | https://slides.com/{username} |
| Speaker Deck | `speakerdeck` | tech | `status_code` | https://speakerdeck.com/{username} |
| Super User | `superuser` | tech | `json_markers` | https://superuser.com/users/{username} |
| Tailscale Forum | `tailscale-forum` | tech | `json_markers` | https://forum.tailscale.com/u/{username} |
| Unix & Linux Stack Exchange | `unix-stackexchange` | tech | `json_markers` | https://unix.stackexchange.com/users/{username} |
| Blender PeerTube | `peertube-blender` | video | `json_markers` | https://video.blender.org/accounts/{username} |
| Framatube (PeerTube) | `framatube` | video | `json_markers` | https://framatube.org/accounts/{username} |
| Kick | `kick` | video | `json_markers` | https://kick.com/{username} |
| Tilvids (PeerTube) | `tilvids` | video | `json_markers` | https://tilvids.com/accounts/{username} |
| Twitch | `twitch` | video | `body_markers` | https://www.twitch.tv/{username} |
| Vimeo | `vimeo` | video | `status_code` | https://vimeo.com/{username} |
| YouTube | `youtube` | video | `status_code` | https://www.youtube.com/@{username} |
</details>

## Architecture

```text
src/unforgotten/
  cli/            # argument parsing, terminal rendering, hero/shell, line editor, animations
  core/           # app orchestration, models, validation, graph/transform contracts, watchlist logic
  engine/         # async scanning engine + stealth/anti-bot helpers
  providers/      # provider base classes, platform catalog, registry
  intelligence/   # scoring, ranking, summary analysis
  storage/        # SQLite history + cache + graph store + watchlist store
  export/         # JSON/CSV/TXT/HTML/Markdown + graph JSON/GraphML import/export + report packs
  config/         # settings + OS paths
  utils/          # logging/helpers
```

See [`docs/architecture.md`](docs/architecture.md) for layer responsibilities, the scan flow, stealth knobs, and the challenge bypass flow.

### Provider model

Each platform provider defines:

- metadata (id, name, category, URLs, method)
- request construction
- response evaluation rules
- confidence/status outcome

Adding a platform means creating and registering a provider class — no scan engine changes required.

## Development

### Setup

```bash
python -m pip install -e ".[dev]"
```

### Tests and lint

```bash
python -m pytest -q
python -m ruff check src tests
python -m ruff format --check src tests
```

Current suite: **532 tests** (provider evaluation, anti-bot/stealth behavior, challenge bypass backends and scanner replay, hero/shell/line-editor, graph import/export round trips, correlation scoring, domain enrichment (DNS/RDAP/WHOIS) and auto-enrich caching, report packs, watchlist scheduling/diffing, CLI smoke, and catalog contract checks).

### Manual smoke checks

```bash
python -m unforgotten scan octocat --platform github --no-cache
python -m unforgotten scan octocat --platform github --stealth --no-cache
python -m unforgotten scan octocat --platform github --ghost --no-cache
python -m unforgotten intro --no-animate
python -m unforgotten shell                # TTY: animated eye, username placeholder, post-scan save prompt
python -m unforgotten scan octocat --category development --export out.json
python -m unforgotten scan octocat --export out.md --format md
python -m unforgotten platforms search graphql
python -m unforgotten cache stats
python -m unforgotten history
python -m unforgotten report export --output latest.html
python -m unforgotten report pack --output pack.zip --formats html,md
python -m unforgotten report verify pack.zip
python -m unforgotten graph export --output graph.json
python -m unforgotten graph import graph.json --dry-run
python -m unforgotten graph correlate
python -m unforgotten watch add octocat -p github --every 6h
python -m unforgotten watch run octocat
python -m unforgotten watch list
python -m unforgotten graph enrich example.com --connector dns --no-graph
python -m unforgotten scan octocat -p github --enrich --enrich-connector dns --no-cache
```

### CI

A GitHub Actions workflow template is available at `docs/github-actions-ci.yml` (Ubuntu/Windows/macOS — Python 3.10–3.13: lint, tests, CLI smoke). Copy it to `.github/workflows/ci.yml` and push with a workflow-enabled token to enable CI.

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| Many results are `unknown` with a challenge marker | The host is serving an anti-bot interstitial. Use `--ghost` (or `--bypass-challenges`) and install a solver backend: `pip install -e ".[bypass]"` for curl_cffi + Playwright, or run FlareSolverr for JS-heavy challenges. |
| `curl_cffi: not installed` / `playwright: not installed` in debug logs | The solver backend is optional. Install the matching extra (`.[tls]` or `.[browser]`); the `auto` chain skips unavailable backends. |
| `pip install` of Playwright succeeded but no browser launches | Run `python -m playwright install chromium`, or install Chrome/Edge — the solver falls back to system browsers automatically. |
| Provider returns `unknown` with `HTTP 302` or login redirect | The platform gates profile pages behind login — Unforgotten refuses to treat that as a match. |
| GitHub results work but rate-limit quickly | Set `GITHUB_TOKEN` or `GH_TOKEN`; the HTML profile fallback is used if the API is still limited. |
| PowerShell shows git progress as stderr or "Exit code: 1" while tests pass | PowerShell treats native stderr progress as error noise; check the command's actual exit code. |
| Re-running gives stale answers | Results are cached for 900 s; pass `--no-cache` to probe live. |

## Platform support

Designed to run on:

- Windows 10/11
- Linux
- macOS (Intel / Apple Silicon)

The codebase uses cross-platform paths and standard Python dependencies.

## Ethical use

Unforgotten is intended for lawful OSINT and defensive/security research on **public** information.

- Respect platform terms and rate limits
- Do not use for harassment, doxxing, or unauthorized access
- Do not treat username matches as identity confirmation

## Credits

- ASCII animation inspiration: [diquu/ascii-anim](https://github.com/diquu/ascii-anim) (terminal ASCII animation project). Unforgotten includes original terminal animations inspired by that style: the shaded-ramp eye emblem hero (`cli/hero.py`), banner reveal, scan intro, and completion pulse.
- Sherlock Project was used only as functional reference for the problem domain (no code reused).

## Roadmap (toward Maltego-like)

Already in place: transform plugins with evidence/provenance per edge (`graph transforms`, `graph pivot`, `graph run`, local pivots), cases/workspaces, a read-only graph JSON API + minimal UI with live correlation table (`graph serve`, `/api/correlate`), JSON/GraphML export **and import round trips** (`graph import`), shareable report packs with checksum manifests (`report pack` / `report verify`), cross-platform identity correlation scoring (`graph correlate`), DNS/WHOIS/RDAP enrichment connectors (`graph enrich`, projected into the graph), and a persistent watchlist with baseline diffing (`watch add/list/show/remove/run`, `--due`, `--fail-on-change`).

Next up:

- Richer web graph UI (Cytoscape/canvas) for pivots, expansion, filters, and case editing
- Native OS scheduler integration for watchlists (systemd timers / Task Scheduler templates)
- Automatic enrichment of domains discovered during scans/pivots (with rate limiting and caching)

## License

MIT
