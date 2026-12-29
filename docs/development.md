# Development

## Local setup

```bash
python -m venv .venv
# Windows
.venv\Scripts\Activate.ps1
# Linux/macOS
# source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Commands

```bash
python -m pytest -q
python -m ruff check src tests
python -m ruff format src tests
python -m unforgotten --help
```

## Manual smoke checks

```bash
python -m unforgotten scan octocat --platform github --no-cache
python -m unforgotten scan octocat --platform github --stealth --no-cache
python -m unforgotten scan octocat --platform github --json-lines --no-history
python -m unforgotten scan octocat --category development --export out.json
python -m unforgotten scan octocat --export out.md --format md
python -m unforgotten platforms search graphql
python -m unforgotten history
python -m unforgotten cache stats
python -m unforgotten report export --output latest.html
python -m unforgotten report pack --output pack.zip --formats html,md
python -m unforgotten report verify pack.zip
python -m unforgotten graph export --output graph.json
python -m unforgotten graph import graph.json --dry-run
python -m unforgotten graph correlate
python -m unforgotten graph enrich example.com --connector dns --no-graph
python -m unforgotten scan octocat -p github --enrich --enrich-connector dns --no-cache
python -m unforgotten watch add octocat -p github --every 6h
python -m unforgotten watch run octocat
python -m unforgotten watch list
python -m unforgotten watch schedule --format systemd
python -m unforgotten watch schedule --format task --output ./schedules
```

For higher GitHub rate limits, set `GITHUB_TOKEN` (or `GH_TOKEN`) before scanning.

## Notes

- Network-dependent provider checks can change over time; tests use local/mocked logic where practical.
- Keep provider rules conservative to minimize false positives.
