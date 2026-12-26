# Unforgotten

**Unforgotten** is an original, professional OSINT command-line tool for checking public usernames across multiple platforms.

It is inspired by the *problem space* of tools like Sherlock, but it is **not** a fork, copy, or derivative codebase. The architecture, code, and CLI are implemented from scratch for this repository.

> **Important:** A username match only indicates that the same username exists on a platform. It does **not** prove the same real-world identity behind those accounts.

## Current release: v0.5.0

- **133 built-in platforms** across development, social, forums, gaming, creative, data, security, blogging, video, education, knowledge, finance, and news.
- **Anti-bot/challenge handling**: challenge-page detection (Cloudflare/DDOS-Guard/Turnstile/Recaptcha markers + cf-mitigated), same-origin warmup cookie fetch, per-host cooldown, retry with rotated browser profile, and provider fallback endpoints when a primary probe is blocked.
- **Stealth mode** via `--stealth`: coherent rotating browser profiles (UA + Accept-Language + Sec-Fetch + Client Hints), shuffled provider order, and request jitter.
- **GitHub token support**: set `GITHUB_TOKEN` or `GH_TOKEN` to use authenticated GitHub API requests (higher rate limit) with automatic HTML-profile fallback.
- **Streaming output** via `--json-lines` (one JSON object per result, plus a final summary line).
- **Config-aware defaults**: `output.show_progress`, `output.verbose`, `output.default_format`, `output.animate`, `favorite_platforms`, and `scan.follow_redirects` are applied.

## Features

- Async username scans across multiple platforms (httpx + asyncio)
- Single or multiple username checks, including file input (`--file usernames.txt`)
- Per-scan controls for timeout, concurrency, and retries
- Evidence-based results: `found`, `not_found`, `unknown`, `error`, `invalid` - each with confidence, reason, and evidence
- Local entity graph (SQLite): usernames/profiles/providers/URLs + edges + evidence, with JSON/GraphML export (Maltego-style foundation)
- Anti-bot challenge detection (reported as `unknown`, never a false `found`)
- Block/challenge bypass tactics: rotated browser headers, per-host rate cooldown, same-origin warmup, retry on 403/408/425/429/5xx, and provider fallback endpoints
- Redirect-to-login/challenge detection (never counted as a found profile)
- Platform and category filters, exclusions, and a max-platform cap
- Status and confidence filters (`--status`, `--min-confidence`, `--found-only`)
- Output modes: Rich table, `--all`, `--exploded` evidence view, `--quiet`, `--json`, `--json-lines`
- Report exports: JSON, CSV, TXT, HTML, and Markdown
- Local SQLite cache with TTL and stats, plus saved investigation history
- Bounded `Retry-After` handling (numeric seconds or HTTP-date)
- Stealth mode: rotating browser headers, shuffled provider order, and request delay/jitter
- Proxy and custom User-Agent support
- GitHub auth via `GITHUB_TOKEN`/`GH_TOKEN` environment variables
- Terminal UI: color output, progress bar, live hit ticker, and optional ASCII animations (`--animate`, TTY only)
- Cross-platform paths and configuration (Windows, Linux, macOS)
- Plain output fallback for automation (`--no-color`, `--quiet`, `--json`, `--json-lines`)

## Quick start

### Requirements

- Python 3.10+ (tested on 3.10â€“3.13)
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

### Run

```bash
unforgotten --version
unforgotten --help
```

You can also invoke it as `python -m unforgotten ...`.

## Usage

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
```

Stealth mode rotates coherent browser profiles per request (User-Agent, Accept-Language, Sec-Fetch headers, and matching Chromium Client Hints when applicable), swaps the generic `Accept` header for a browser-style value (while keeping JSON `Accept` on API providers), shuffles provider scan order, and adds jitter. Output order still follows the requested provider order.

- `--delay-ms`: fixed delay before each request (default `0`)
- `--jitter-ms`: random `0..N` ms delay added per request (default `250` when `--stealth` is set; config default is `0`)

An explicit `--user-agent` always wins. Provider-specific browser User-Agents are preserved.

### Anti-bot / 404 recovery

- Challenge/edge-block pages (Cloudflare/DDOS-Guard/Turnstile/Recaptcha and similar markers) are classified as `unknown` evidence, never as `found` or `not_found`.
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
unforgotten history clear --yes
```

### Export a previous investigation

```bash
unforgotten report export --id <investigation_id> --output report.json
unforgotten report export --output latest-report.html
unforgotten report export --output latest.md --format md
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

# export graph for Gephi/Cytoscape (or other graph tools)
unforgotten graph export --output graph.json
unforgotten graph export --username alice --output alice.graphml

# local JSON API + minimal graph UI
unforgotten graph serve --host 127.0.0.1 --port 8787
# then open http://127.0.0.1:8787/ui
# API also exposes /api/cases, /api/case-members?case=<case_id>, /api/entities?search=...

# backfill / maintenance
unforgotten graph build-from-history
unforgotten graph clear --yes
```

Scans project results into a local SQLite graph (`graph.db`) with entities (usernames/profiles/providers/URLs/domains/cases), edges, and evidence. Providers are exposed as graph transforms (`provider:<id>`) and there are local pivots (e.g. profile/URL -> domain) so a username can be expanded like a Maltego-style workflow. Scans/pivots can be attached to a case (`--case <case_id>`).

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
  warmup_on_challenge: true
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
- `--stealth`: rotate browser headers, shuffle provider order, and enable request jitter
- `--delay-ms`: fixed delay before each request (milliseconds)
- `--jitter-ms`: random `0..N` ms jitter per request (default `250` in stealth mode)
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

This makes it clear why a result was classified as `found`, `not_found`, `unknown`, `error`, or `invalid` instead of trusting a bare yes/no.

## Built-in platforms

Unforgotten ships with a curated catalog of **133 platforms**:

| Category | Providers |
| --- | ---: |
| development | 39 |
| social | 23 |
| tech | 19 |
| gaming | 10 |
| creative | 10 |
| data | 5 |
| security | 5 |
| blogging | 5 |
| video | 5 |
| education | 4 |
| knowledge | 3 |
| finance | 3 |
| news | 2 |

Provider families include Discourse forums, GitLab instances, Stack Exchange sites, Lemmy instances, PeerTube instances, and standalone sites such as GitHub, GitLab, Codeberg, Gitea, SourceHut, Bitbucket, npm, PyPI, crates.io, Docker Hub, Reddit, Mastodon, Bluesky, Figma, Audius, Neocities, Kattis, The StoryGraph, StackBlitz, Tildes, and more.

Use these commands to inspect the exact catalog in your installed version:

```bash
unforgotten platforms list
unforgotten platforms categories
unforgotten platforms search discourse
unforgotten platforms info github
```

## Architecture

```text
src/unforgotten/
  cli/            # argument parsing, terminal rendering, animations
  core/           # app orchestration, models, validation, graph/transform contracts
  engine/         # async scanning engine + stealth/anti-bot helpers
  providers/      # provider base classes, platform catalog, registry
  intelligence/   # scoring, ranking, summary analysis
  storage/        # SQLite history + cache + graph store
  export/         # JSON/CSV/TXT/HTML/Markdown + graph JSON/GraphML exporters
  config/         # settings + OS paths
  utils/          # logging/helpers
```

### Provider model

Each platform provider defines:

- metadata (id, name, category, URLs, method)
- request construction
- response evaluation rules
- confidence/status outcome

Adding a platform means creating and registering a provider class â€” no scan engine changes required.

## Development

### Setup

```bash
python -m pip install -e ".[dev]"
```

### Tests and lint

```bash
python -m pytest -q
python -m ruff check src tests
python -m ruff format src tests
```

Current suite: **274 tests** (provider evaluation, anti-bot/stealth behavior, CLI smoke, and catalog contract checks).

### Manual smoke checks

```bash
python -m unforgotten scan octocat --platform github --no-cache
python -m unforgotten scan octocat --platform github --stealth --no-cache
python -m unforgotten scan octocat --category development --export out.json
python -m unforgotten scan octocat --export out.md --format md
python -m unforgotten platforms search graphql
python -m unforgotten cache stats
python -m unforgotten history
python -m unforgotten report export --output latest.html
```

### CI

A GitHub Actions workflow template is available at `docs/github-actions-ci.yml` (Ubuntu/Windows/macOS Ã- Python 3.10â€“3.13: lint, tests, CLI smoke). Copy it to `.github/workflows/ci.yml` and push with a workflow-enabled token to enable CI.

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

- ASCII animation inspiration: [diquu/ascii-anim](https://github.com/diquu/ascii-anim) (terminal ASCII animation project). Unforgotten includes original terminal animations inspired by that style (banner reveal, scan intro, completion pulse).
- Sherlock Project was used only as functional reference for the problem domain (no code reused).

## Roadmap (toward Maltego-like)

- Transform plugins (`Username -> Profile/Domain/Image/Email/...`) with evidence/provenance per edge
- Case/workspace model + API server (`unforgotten serve`) + job queue
- Web graph UI (Cytoscape) for pivots/expand/filter
- More connectors (DNS/WHOIS/RDAP/Gravatar/GitHub enrichments) and confidence scoring
- GraphML/JSON import-export round trips and report packs

## License

MIT
