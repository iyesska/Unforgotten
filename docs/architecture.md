# Architecture

## Goals

- Original implementation (no Sherlock code reuse)
- Modular provider system
- Async scanning with bounded concurrency
- Clear evidence-based results
- Cross-platform CLI behavior

## Layers

- **CLI (`cli/`)**: parses commands and renders terminal output.
- **Core (`core/`)**: coordinates scans, validates input, defines models/contracts.
- **Engine (`engine/`)**: executes async HTTP probes with retries/timeouts/cache hooks; stealth browser-profile rotation, shuffled order, pacing, per-host cooldown, same-origin warmup on challenge, and fallback-endpoint retries.
- **Anti-bot (`engine/antibot.py` + `core/challenge.py`)**: classifies challenge/edge-block pages and auth redirects as `unknown` evidence (never false found/not_found), and drives retry/fallback decisions.
- **Providers (`providers/`)**: platform-specific request/response logic.
- **Intelligence (`intelligence/`)**: ranking, filtering, summary statistics.
- **Storage (`storage/`)**: SQLite persistence for history and cache.
- **Export (`export/`)**: report writers (JSON/CSV/TXT/HTML/Markdown).
- **Config (`config/`)**: defaults and OS-specific paths.

## Scan flow

1. CLI validates usernames and options.
2. Registry selects providers by platform/category filters.
3. Search engine probes providers concurrently (bounded semaphore).
4. Each provider evaluates response into a normalized outcome.
5. Intelligence layer ranks/filters results.
6. Investigation is saved to history and optionally exported.

## Result model

A result is evidence-based and includes:

- status (`found`, `not_found`, `unknown`, `error`, `invalid`)
- confidence (`high`, `medium`, `low`, `none`)
- reason/evidence text
- HTTP metadata and timing

## Extending providers

1. Add a provider class in `providers/catalog.py` (or a new module).
2. Implement `metadata`, `build_request()`, and `evaluate()` (or JSON variant).
3. Register it in `providers/registry.py`.
4. Add tests for positive/negative/ambiguous responses.

## Safety / accuracy notes

- Username matches are not identity proof.
- Providers should prefer conservative classification to avoid false positives.
- Ambiguous/rate-limited responses are reported as `unknown`.
