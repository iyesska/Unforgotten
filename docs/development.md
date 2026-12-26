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
```

For higher GitHub rate limits, set `GITHUB_TOKEN` (or `GH_TOKEN`) before scanning.

## Notes

- Network-dependent provider checks can change over time; tests use local/mocked logic where practical.
- Keep provider rules conservative to minimize false positives.
