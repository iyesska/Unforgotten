# Unforgotten

Unforgotten is an original, professional OSINT command-line tool for checking public usernames across multiple platforms.

It is inspired by the *problem space* of tools like Sherlock, but it is **not** a fork, copy, or derivative codebase. The architecture, code, and CLI are implemented from scratch for this repository.

> Important: A username match only indicates that the same username exists on a platform. It does **not** prove the same real-world identity behind those accounts.

## Features

- Async username scans across multiple platforms (httpx + asyncio)
- Single or multiple username checks, including file input (`--file usernames.txt`)
- Concurrency / timeout / retry controls
- Evidence-based results: `found`, `not_found`, `unknown`, `error`, `invalid` + confidence + reason
- Anti-bot challenge detection (marked as `unknown`, not false `found`)
- Filters: platform/category include & exclude, max platform cap, status/confidence filters
- Multiple output modes: rich table, `--exploded` evidence view, `--quiet`, `--json`
- Export reports: JSON, CSV, TXT, HTML, Markdown
- Local SQLite cache (with stats) + investigation history
- Bounded `Retry-After` handling for rate-limited responses
- Stealth mode (`--stealth`): rotating browser headers, shuffled platform order, and request delay/jitter
- Configurable defaults (config file) + proxy / custom User-Agent support
- Terminal UI: color output, progress, live hit ticker, and optional ASCII animations (`--animate`, TTY only)
- Larger built-in platform catalog with categories/metadata
- Cross-platform paths/config (Windows, Linux, macOS)
- Plain fallback for automation (`--no-color`, `--quiet`, `--json`)

## Quick start

### Requirements

- Python 3.10+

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
unforgotten --help
unforgotten --version
```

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

### Filter platforms/categories

```bash
unforgotten platforms list
unforgotten platforms list --category development
unforgotten platforms list --search graphql
unforgotten platforms search discourse
unforgotten platforms info github

unforgotten scan alice --platform github --platform reddit
unforgotten scan alice --category development
```

### Export results

```bash
unforgotten scan alice --export report.json
unforgotten scan alice --export report.csv --format csv
unforgotten scan alice --export report.html
unforgotten scan alice --export report.txt
unforgotten scan alice --export report.md
```

### Show all statuses (including not found)

```bash
unforgotten scan alice --all
```

### Detailed evidence view (exploded view)

```bash
unforgotten scan alice --all --exploded
```

### Machine-readable / script-friendly output

```bash
unforgotten --no-color scan alice --platform github --platform reddit --json
unforgotten --no-color scan alice --quiet
```

### Proxy / custom User-Agent / exclusions

```bash
unforgotten scan alice --proxy http://127.0.0.1:8080
unforgotten scan alice --user-agent "my-research-client/1.0"
unforgotten scan alice --exclude-category gaming --max-platforms 20
```

### Stealth mode and pacing

```bash
unforgotten scan alice --stealth
unforgotten scan alice --stealth --delay-ms 100 --jitter-ms 400 --concurrency 5
```

Stealth mode rotates realistic desktop/mobile browser headers per request, randomizes provider order, and adds a default 0–250 ms request jitter. Use `--delay-ms` / `--jitter-ms` to tune pacing; an explicit `--user-agent` still wins while provider-specific browser headers are kept.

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
```

### Configuration

```bash
unforgotten config path
unforgotten config init
unforgotten config show
```

### Cache

```bash
unforgotten cache path
unforgotten cache stats
unforgotten cache clear
```

Config is stored in an OS-appropriate user config directory (via `platformdirs`).  
You can also enable animations by default with `output.animate: true` in config.

## CLI options (scan)

- `--file, -f`: load usernames from file
- `--platform, -p`: include platform id/name (repeatable)
- `--category, -c`: include category (repeatable)
- `--exclude-platform` / `--exclude-category`: exclude filters (repeatable)
- `--max-platforms`: cap number of platforms after filters
- `--timeout`: request timeout (seconds)
- `--concurrency`: max concurrent requests
- `--retries`: retry count for transient failures
- `--proxy`: HTTP/HTTPS proxy
- `--user-agent`: custom User-Agent
- `--stealth`: rotate browser headers, shuffle platform order, and enable request jitter
- `--delay-ms`: fixed delay before each request (milliseconds)
- `--jitter-ms`: random 0..N ms jitter per request (default 250 in stealth mode)
- `--include-nsfw`: include NSFW providers (when present)
- `--no-cache`: bypass local cache
- `--no-history`: do not persist the scan in history
- `--found-only`: show only found matches
- `--all`: show all statuses
- `--status`: filter by status
- `--min-confidence`: `low|medium|high`
- `--export` / `--format`: export report as `json|csv|txt|html|md` (`--only-found-export` supported)
- `--fail-on-found`: exit with code `3` when at least one match is found (for automation)
- `--no-banner` / `--animate`: banner + terminal animations (TTY only; also supports `output.animate: true`)
- `--no-progress`: disable progress bar
- `--exploded`: expanded evidence per result
- `--quiet`: print only found URLs
- `--json`: machine-readable JSON output

## Output and evidence

Each result includes:

- platform / category
- status and confidence
- profile URL (when found) and final URL
- reason/evidence
- HTTP status and latency
- method and cache hit/miss
- timestamp

This makes it easier to review why a result was classified as found/unknown/error instead of trusting a bare yes/no.

## Architecture

The project is modular and designed for extension:

```text
src/unforgotten/
  cli/            # argument parsing + terminal rendering
  core/           # app orchestration, models, validation, contracts
  engine/         # async scanning engine
  providers/      # provider base classes + platform catalog/registry
  intelligence/   # scoring/ranking/summary analysis
  storage/        # SQLite history + cache
  export/         # JSON/CSV/TXT/HTML/Markdown exporters
  config/         # settings + OS paths
  utils/          # logging/helpers
```

### Provider model

Each platform provider defines:

- metadata (id, name, category, URLs)
- request construction
- response evaluation rules
- confidence/status outcome

Adding a platform is done by creating/registering a provider class without changing the scan engine.

## Built-in platforms

Unforgotten ships with a curated built-in provider catalog (133 platforms) across development, social, blogging, gaming, news, knowledge, data, security, tech, education, creative, finance, and video categories. The catalog favors reliable public endpoints and conservative detection rules.

Use:

```bash
unforgotten platforms list
unforgotten platforms categories
unforgotten platforms info github
```

to inspect the exact platforms available in your installed version.

## Development

### Setup

```bash
python -m pip install -e ".[dev]"
```

> Note: GitHub Actions workflow file is included locally as `.github/workflows/ci.yml` and also mirrored in `docs/github-actions-ci.yml`. If your push token does not include the `workflow` scope, copy `docs/github-actions-ci.yml` to `.github/workflows/ci.yml` in GitHub or push with a workflow-enabled token.

### Run tests

```bash
python -m pytest -q
```

### Lint

```bash
python -m ruff check src tests
python -m ruff format src tests
```

## Ethical use

Unforgotten is intended for lawful OSINT and defensive/security research on **public** information.

- Respect platform terms and rate limits
- Do not use for harassment, doxxing, or unauthorized access
- Do not treat username matches as identity confirmation

## Platform support

Designed to run on:

- Windows 10/11
- Linux
- macOS (Intel / Apple Silicon)

The codebase uses cross-platform paths and standard Python dependencies.

## Credits

- ASCII animation inspiration: [diquu/ascii-anim](https://github.com/diquu/ascii-anim) (terminal ASCII animation project). Unforgotten includes original terminal animations inspired by that style (banner reveal, scan intro, completion pulse).
- Sherlock Project was used only as functional reference for the problem domain (no code reused).

## License

MIT
