# Unforgotten

Unforgotten is an original, professional OSINT command-line tool for checking public usernames across multiple platforms.

It is inspired by the *problem space* of tools like Sherlock, but it is **not** a fork, copy, or derivative codebase. The architecture, code, and CLI are implemented from scratch for this repository.

> Important: A username match only indicates that the same username exists on a platform. It does **not** prove the same real-world identity behind those accounts.

## Features

- Async username scans across multiple platforms
- Single or multiple username checks
- File input (`--file usernames.txt`)
- Concurrent requests with timeout/retry controls
- Result classification (`found`, `not_found`, `unknown`, `error`, `invalid`)
- Confidence scoring and evidence-based output
- Local cache (SQLite) for faster repeated checks
- Investigation history (SQLite)
- Report export: JSON, CSV, TXT, HTML
- Platform catalog with categories and metadata
- Cross-platform paths/config (Windows, Linux, macOS)
- Colorized terminal UI with plain fallback (`--no-color`)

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
```

### Show all statuses (including not found)

```bash
unforgotten scan alice --all
```

### Detailed evidence view (exploded view)

```bash
unforgotten scan alice --all --exploded
```

### History

```bash
unforgotten history
unforgotten history --limit 10
unforgotten history --show <investigation_id>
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

Config is stored in an OS-appropriate user config directory (via `platformdirs`).

## CLI options (scan)

- `--file, -f`: load usernames from file
- `--platform, -p`: limit to platform id/name (repeatable)
- `--category, -c`: limit to category (repeatable)
- `--timeout`: request timeout (seconds)
- `--concurrency`: max concurrent requests
- `--retries`: retry count for transient failures
- `--include-nsfw`: include NSFW providers (when present)
- `--no-cache`: bypass local cache
- `--found-only`: show only found matches
- `--all`: show all statuses
- `--status`: filter by status
- `--min-confidence`: `low|medium|high`
- `--export` / `--format`: export report
- `--no-banner`: hide banner
- `--animate`: short terminal banner reveal animation (TTY only)

## Output and evidence

Each result includes:

- platform / category
- status
- confidence
- profile URL (when found)
- reason/evidence
- HTTP status and latency
- timestamp

This makes it easier to review why a result was classified as found/unknown/error.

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
  export/         # JSON/CSV/TXT/HTML exporters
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

## Built-in platforms (initial set)

Unforgotten ships with a curated starter set of public platforms across categories such as development, social, blogging, gaming, news, and knowledge (e.g. GitHub, GitLab, Reddit, Wikipedia, PyPI, npm, crates.io, Lichess, Chess.com, etc.). Use:

```bash
unforgotten platforms list
```

to see the exact list available in your installed version.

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

- ASCII animation inspiration: [diquu/ascii-anim](https://github.com/diquu/ascii-anim) (terminal ASCII animation project). Unforgotten includes a small original reveal animation inspired by that style.
- Sherlock Project was used only as functional reference for the problem domain (no code reused).

## License

MIT
