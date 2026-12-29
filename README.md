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
| Platforms | **1784** across 13 categories |
| Tests | **3137** passing (`python -m pytest`) |
| Runtime | Python 3.10+ (CI on 3.10–3.13; Windows, Linux, macOS) |
| Challenge solvers | FlareSolverr, curl_cffi TLS impersonation, Playwright/Chrome (auto chain) |

- **1784 built-in platforms** across development, social, tech, gaming, creative, data, security, blogging, video, education, knowledge, finance, and news. The expanded catalog adds mainstream social networks (Bluesky, MeWe, Weibo, Couchsurfing), marketplaces and creator storefronts (Payhip, Sellfy, Big Cartel, Square Online, SubscribeStar, Cameo), regional developer communities (Habr, CSDN, CNBlogs, V2EX, SegmentFault, Velog, Zhihu, Douban), photo/design/music platforms (Ravelry, Pixelfed instances), 250+ Discourse community forums (Docker, Plex, Mozilla, Shopify, GitLab, Brave, Prusa, Grafana, Fly.io, Obsidian, Anki, Tailscale, NGINX, Signal, and more), 250+ Mastodon community instances, Lemmy, PeerTube, and 247 Pixelfed community instances, Misskey instances, Pagure and GitLab/Gitea/Forgejo instances (including university and institutional GitLab hosts such as Tails, Inria, EPFL, TU Wien, KIT, and the University of Bonn), package registries, CTF and security platforms (CTFLearn, Rosalind, WakaTime), and 711 data-driven rows defined in `providers/extra.py`.
- **Interactive graph web UI** (`graph serve` → `/ui`): pan/zoom SVG canvas, draggable nodes, type/edge/search filters, neighborhood focus, double-click pivot, shortest-path finder, evidence timeline, SVG/JSON export, transform browser, live correlation table, and editing actions — create cases/entities, attach selected nodes to a case, detach members, and merge duplicate entities (`graph merge`, `POST /api/merge`).
- **Evidence timeline** (`graph timeline`, `/api/timeline`, UI panel): reverse-chronological evidence with subject labels, scoped to a username, a case (its members plus the case itself), an evidence kind, and `--since`/`--until` windows.
- **Case evidence packs** (`graph case-pack`, `GET /api/case-pack`, UI "Download case pack"): zip per case containing printable `case.html`/`case.md` reports, `case.json`, `graph.json`/`graph.graphml`, and a SHA-256 manifest; `--output-dir DIR --keep N` (or `watch run --case-pack-dir DIR`) writes timestamped packs and prunes older ones per case you can check with `report verify`.
- **Full-text graph search** (`graph search` / `GET /api/search` / UI search box): one case-insensitive query across entities (id/label/value/properties), evidence (summary/source/kind/data), and edges (label/type), with optional entity-type and case-scope filters and per-section limits.
- **Case dashboard metrics** (`graph case-summary` / `GET /api/case-summary` / UI Case members panel): member counts by type, edge counts by type, evidence counts by kind, first/last observed window, and the top connected members for any case id or label.
- **Analyst notes and evidence capture** (`graph add-evidence` / `POST /api/evidence` / UI "Add evidence / note" form): attach typed evidence (kind, summary, source, timestamp, confidence, raw reference, JSON data) to any entity or case; notes immediately join the timeline, search index, case metrics, and case packs. Edit records in place (`graph edit-evidence`, `POST /api/evidence/update`, per-row edit form) and remove them (`graph delete-evidence`, `POST /api/evidence/delete`, per-row delete), with deterministic ids moving to match edited content.
- **Watchlist JSON API + UI panel** (`GET /api/watchlist`, `GET /api/watch-history?username=&limit=`, `POST /api/watch/add`, `POST /api/watch/remove`, UI "Watchlist"): read watches and run history or add/update/remove watched usernames (with optional platform filters and interval) from `graph serve` without touching the CLI.
- **Shared server-side layouts** (`GET/POST /api/layouts`, `GET /api/layout?name=`, `POST /api/layout/delete`, UI "Save shared" / "Load shared" / "Delete shared"): persist named node-position layouts in `graph.db` alongside the local browser copy, so layouts follow a case across browsers and machines. Saves validate the schema, root entity, coordinate bounds, and view; lists filter by root and report node counts. Manage the same store from the CLI: `graph layout save <name> --file layout.json` (or `--file -` from stdin, accepting the UI export format or a `{name, layout}` wrapper), `graph layout list [--root ID]`, `graph layout show <name> [--json]`, and `graph layout delete <name>`.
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
- Watchlist (`watch add/list/show/history/remove/run/schedule`): re-check usernames on an interval (`--every 6h`), diff found profiles against the saved baseline (new, removed, confidence/URL/category changes), persist the last error per watch, keep an append-only run log per username (`watch history [username] [--limit N] [--json]`), run only due watches (`--due`), exit `3` with `--fail-on-change` for automation, record changes into a graph case and write a case pack automatically when something moved (`watch run --case <case> --case-pack <zip>` or `--case-pack-dir DIR --case-pack-keep N` for rotating retained packs), POST a JSON summary to one or more webhooks on changes/errors (repeatable `--webhook`, `--webhook-event change|always`, optional HMAC-SHA256 `X-Unforgotten-Signature` via `--webhook-secret`/`UNFORGOTTEN_WEBHOOK_SECRET`, per-target timeout and delivery report), and generate ready-to-install systemd timers, cron lines, or a Windows Task Scheduler PowerShell script (`watch schedule`)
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
unforgotten platforms audit --category development --fail-on-found --json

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
unforgotten watch history alice --limit 20       # append-only run log (text or --json)
unforgotten watch run alice
unforgotten watch run --due --json
unforgotten watch run --due --fail-on-change   # exit 3 when any watch changed (cron/automation)
unforgotten watch run --due --case "Watch Case" --case-pack ./watch-case.zip   # record changes in a case; pack written only when changes exist
unforgotten watch run --due --case "Watch Case" --case-pack-dir ./packs --case-pack-keep 10   # timestamped packs, older ones pruned per case
unforgotten watch run --due --webhook https://hooks.example.com/watch   # POST JSON when a watch changes or errors
unforgotten watch run --due --webhook https://a.example/hook --webhook https://b.example/hook --webhook-event always
unforgotten watch run --due --webhook https://hooks.example.com/watch --webhook-secret "$WEBHOOK_SECRET" --webhook-timeout 10 --webhook-retries 2
unforgotten watch run --due --lock                    # skip when a previous scheduled run still holds the lock
unforgotten watch run --due --lock-file ./watch.lock --lock-stale 1800   # custom lock path / stale threshold
unforgotten watch schedule                       # print systemd units (Linux) / Task Scheduler script (Windows) / cron (macOS)
unforgotten watch schedule alice --format systemd --command "uv run unforgotten"
unforgotten watch schedule --format task --output ./schedules
unforgotten watch schedule --webhook https://hooks.example.com/watch --webhook-event always   # embed webhook flags into generated commands
unforgotten watch schedule --lock                     # embed --lock so overlapping scheduled runs are skipped
unforgotten watch remove alice
```

The first `watch run` establishes the baseline of found profiles (no change alert). Later runs compare the current found snapshot per provider and report `+` new profiles, `-` removed profiles, and `~` changes (confidence, profile URL, category, provider name). Every run is saved as a normal investigation (history + graph projection), and re-adding an existing watch updates its filters/interval while keeping its baseline. Platform names or ids resolve to canonical ids, unknown platforms/categories are rejected, and intervals accept `30m`, `6h`, `1d`, or plain seconds (minimum 60s).

Each run (success or error) is also appended to the watch run log in `watchlist.db` (`watch_runs` table) with timestamp, investigation id, found count, `+a -r ~c` counts, and the full diff. `watch history [username] [--limit N] [--json]` prints the newest runs first (`baseline`, `clean`, `changed`, or `error: ...`); history survives `watch remove` and is cleared by `watchlist.clear()`.

`watch run --case <id|label>` links each watched username into that graph case and turns every detected change into evidence (`watch_found`, `watch_lost`, `watch_changed`, source `watchlist`, with provider details and old/new values in `data`). Add `--case-pack <zip>` (and optional `--case-pack-formats html,md`) to write a full case evidence pack whenever the run recorded at least one change; a quiet run records the membership, writes no pack, and says so. For scheduled runs, `--case-pack-dir DIR --case-pack-keep N` writes a timestamped `<case-slug>-<UTC>.zip` on every changed run and prunes older packs for that case down to the newest `N` (default 10), leaving unrelated files in the directory alone; the JSON `case_pack` gains `keep` and `pruned`. With `--json --case` the payload becomes `{"results": [...], "case": {...}, "case_pack": {...}|null}`.

`watch run --webhook <url>` (repeatable) POSTs a JSON summary after the batch when any watch changed or failed (`--webhook-event change`, default) or after every run (`--webhook-event always`). The payload carries `event: "watch.run"`, `version`, `generated_at`, `changed`, `failed`, `total`, and the full `results` list. Each target gets its own timeout (`--webhook-timeout`, default 5s, clamped 0.5–60s); deliveries are best-effort and never fail the run. With `--webhook-secret <secret>` (or `UNFORGOTTEN_WEBHOOK_SECRET`) every request is signed with `X-Unforgotten-Signature: sha256=<hex HMAC-SHA256 of the raw body>`. Non-2xx responses and connection errors are reported per URL as `{"url", "ok": false, "status", "error"}`. `--webhook-retries N` (0–5, default 0) retries network failures, HTTP 429, and 5xx responses with exponential backoff (0.5s, 1s, 2s, … capped at 5s); other 4xx responses fail immediately. When `--case` is used, the payload also carries the `case` summary and `case_pack` path (or `null`) from that run.

`watch run --lock` makes scheduled runs overlap-safe: it creates an exclusive `watch-run.lock` next to `watchlist.db` (or `--lock-file PATH`) holding the PID and start time. If a fresh lock exists, the run is skipped with exit code `0` (`Watch run skipped: lock is held …`, or `{"skipped": true, "reason": "locked", "lock_file", "pid", "started_at"}` with `--json`). Locks older than `--lock-stale` seconds (default 3600) are treated as abandoned after a crash and replaced once; the lock is always removed when the run finishes. With `--json`, adding `--webhook` switches the output to `{"results": [...], "webhooks": [...]}` (combined with `--case`, the same object also carries `case` and `case_pack`).

`watch schedule` turns the watchlist into native OS automation: one `.service`/`.timer` pair per watch for systemd user timers, a single crontab line using the GCD cadence of all watches (`watch run --due`), or an `unforgotten-watches.ps1` that registers a Windows Scheduled Task per watch with the interval in minutes. `--format auto` picks systemd on Linux, Task Scheduler on Windows, and cron elsewhere; `--output DIR` writes the files instead of printing them. `--webhook <url>` (repeatable) and `--webhook-event change|always` embed the matching flags into every generated command (`%` is escaped for systemd and cron), so scheduled runs notify the same endpoints as interactive ones; `--lock` embeds `--lock` so overlapping scheduled runs skip instead of racing; `--json` reports `webhooks`, `webhook_event`, and `lock` alongside the rendered files.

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

# shortest path between two entities (ids, usernames, or values; BFS, undirected by default)
unforgotten graph pathfind alice github.com
unforgotten graph pathfind alice github.com --max-depth 6 --directed --json

# merge a duplicate entity into a primary (edges/evidence moved, duplicate deleted)
unforgotten graph merge alice alice_old
unforgotten graph merge <primary_id> <duplicate_id> --json

# evidence timeline (newest first; scope by username, case, kind, and time window)
unforgotten graph timeline --limit 50
unforgotten graph timeline --username alice --kind username_probe
unforgotten graph timeline --case <case_id> --since 2026-01-01 --json

# case evidence pack: zip with case.html/case.md, case.json, graph.json/graphml, manifest
unforgotten graph case-pack <case_id> --output reports/case.zip
unforgotten graph case-pack "Case name" --output reports/case.zip --formats html,md --json
unforgotten graph case-pack "Case name" --output-dir reports/packs --keep 10   # timestamped packs; older ones for the same case pruned
unforgotten report verify reports/case.zip

# full-text search across entities, evidence, and edges (optional type/case scope)
unforgotten graph search github --json
unforgotten graph search found --case <case_id> --type username --limit 25

# case dashboard metrics (members/edges/evidence breakdown + top connected members)
unforgotten graph case-summary <case_id>
unforgotten graph case-summary "Case name" --json

# analyst note / evidence capture on any entity, case label, or id
unforgotten graph add-evidence alice --kind analyst_note --summary "cross-checked profile" --source reviewer --confidence high
unforgotten graph edit-evidence ev:<id> --summary "revised note" --confidence high
unforgotten graph delete-evidence ev:<id>

# local JSON API + interactive graph UI
unforgotten graph serve --host 127.0.0.1 --port 8787
# then open http://127.0.0.1:8787/ui
# UI: pan/zoom SVG graph, node dragging, type/edge/search filters, click to focus a
# neighborhood, double-click or "Pivot" to re-root the subgraph, shortest-path finder,
# evidence timeline, SVG/JSON export, saved layouts (localStorage, auto-saved on drag,
# JSON import/export, plus named shared layouts stored server-side in graph.db), transform
# catalog browser, live correlation table, case pack download, full-text graph search,
# plus editing: create cases/entities, attach selected nodes to a case, detach members,
# merge duplicates.
# Read API: /api/cases, /api/case-members?case=<case_id>, /api/entities?search=...,
# /api/correlate?limit=50&min_score=0, /api/path?from=<id>&to=<id>&max_depth=5&directed=0,
# /api/timeline?username=alice&case=<case_id>&kind=username_probe&limit=100,
# /api/search?q=github&type=&case=&limit=50, /api/case-summary?case=<case_id>,
# /api/case-pack?case=<case_id>&formats=html,md (zip download),
# /api/layouts?root=<root_id>&limit=200, /api/layout?name=<layout_name>,
# /api/watchlist?limit=200, /api/watch-history?username=alice&limit=50
# Edit API (POST JSON): /api/entities, /api/cases, /api/case-members, /api/evidence, /api/evidence/update, /api/evidence/delete, /api/merge, /api/layouts, /api/layout/delete,
# /api/watch/add {username, platforms?, categories?, exclude_platforms?, exclude_categories?, interval_seconds?}, /api/watch/remove {username}
# Shared layouts from the CLI: save a UI-exported layout JSON under a name, list/show/delete
unforgotten graph layout save "Desk" --file layout.json
unforgotten graph layout list --root <entity_id> --json
unforgotten graph layout show "Desk" --json
unforgotten graph layout delete "Desk"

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
  concurrency: 64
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
- `--concurrency`: max in-flight requests (default `64`). Sleeps for pacing, retries, and host cooldowns do not hold a slot.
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

Unforgotten ships with **1784 built-in platforms** across 13 categories:

| Category | Providers |
| --- | ---: |
| development | 203 |
| social | 515 |
| tech | 158 |
| creative | 353 |
| gaming | 66 |
| video | 275 |
| education | 45 |
| finance | 41 |
| security | 39 |
| knowledge | 40 |
| blogging | 22 |
| data | 14 |
| news | 14 |

Provider families include Discourse and forum communities, GitLab/Gitea instances, Stack Exchange sites, Lemmy and Mastodon instances, PeerTube instances, package registries, code-hosting and git forges, CTF and security platforms, writing/art/music/video networks, finance and crypto trackers, education platforms, and standalone sites such as GitHub, GitLab, Codeberg, Gitea, SourceHut, Bitbucket, npm, PyPI, crates.io, Docker Hub, Reddit, Mastodon, Bluesky, Figma, Audius, Observable, Twitch, Kick, HackerRank, Exercism, Mixcloud, Gravatar, Linktree, Write.as, Neocities, Kattis, The StoryGraph, StackBlitz, Tildes, and many more.

For the exact catalog in your installed version (generated from the live registry, never stale):

```bash
unforgotten platforms list
unforgotten platforms categories
unforgotten platforms search discourse
unforgotten platforms info github
unforgotten platforms audit --platform github --platform gitlab
```

`platforms audit` probes every selected provider with a nonexistent username (`zzprobe9f3k2xq7` by default) without touching history or cache. A healthy row answers `not_found`; anything that comes back `found` is a false-positive rule to fix before the catalog ships.

The catalog is hybrid: bespoke and API-backed providers live in `providers/catalog.py`, and the 711 data-driven expansion rows live in `providers/extra.py` as pipe-delimited records loaded into `TableProvider` (HTTP status semantics, optional browser User-Agent flag, optional not-found body markers, optional probe URL template). Adding a status-driven platform is one line; duplicate ids fail fast at registry build time.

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

Current suite: **3137 tests** (per-platform contract checks across 1784 providers, shared server-side graph layouts and CLI layout management, rotated case-pack retention, provider evaluation, anti-bot/stealth behavior, challenge bypass backends and scanner replay, not-found redirect detection, hero/shell/line-editor, graph import/export round trips, shortest-path routing, entity merge, graph API mutations, evidence timeline, evidence capture and editing, case evidence packs, full-text graph search, case dashboard metrics, correlation scoring, domain enrichment (DNS/RDAP/WHOIS) and auto-enrich caching, report packs, watchlist scheduling/diffing, run history, webhook notifications with HMAC signing, and case-triggered packs, CLI smoke, and catalog contract checks).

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

Already in place: transform plugins with evidence/provenance per edge (`graph transforms`, `graph pivot`, `graph run`, local pivots), cases/workspaces, a local graph JSON API + interactive SVG UI with editing (`graph serve`: pan/zoom, node drag, type/edge/search filters, neighborhood focus, double-click pivot, shortest-path finder, evidence timeline, SVG/JSON export, saved per-root layouts in localStorage with JSON layout import/export and shared server-side layouts via `/api/layouts`/`/api/layout`, transforms browser, live correlation table, create cases/entities, attach selected nodes to cases, detach members, merge duplicates, case pack download, full-text graph search), shortest-path routing between entities (`graph pathfind`, `/api/path`), duplicate entity merging (`graph merge`, `POST /api/merge`), evidence timeline (`graph timeline`, `/api/timeline`), one-click case evidence packs (`graph case-pack`, `/api/case-pack`) with rotated timestamped retention (`--output-dir`/`--keep`, `watch run --case-pack-dir`), full-text graph search across entities/evidence/edges (`graph search`, `/api/search`), case dashboard metrics (`graph case-summary`, `/api/case-summary`), analyst note/evidence capture and editing (`graph add-evidence`/`edit-evidence`/`delete-evidence`, `POST /api/evidence`, `POST /api/evidence/update`, `POST /api/evidence/delete`), shared graph layouts stored in `graph.db` (`GET/POST /api/layouts`, `GET /api/layout`, `POST /api/layout/delete`), JSON/GraphML export **and import round trips** (`graph import`), shareable report packs with checksum manifests (`report pack` / `report verify`), cross-platform identity correlation scoring (`graph correlate`), DNS/WHOIS/RDAP enrichment connectors (`graph enrich`, projected into the graph), automatic enrichment of domains discovered during scans with caching (`scan --enrich`), an expanded catalog of 1784 platforms, and a persistent watchlist with baseline diffing and an append-only run log (`watch add/list/show/history/remove/run/schedule`, `--due`, `--fail-on-change`, native systemd/cron/Task Scheduler templates) that can record changes into a case and trigger case packs (`watch run --case <case> --case-pack <zip>`).

Next up:

- Further platform catalog growth and scheduled job orchestration

## License

MIT
