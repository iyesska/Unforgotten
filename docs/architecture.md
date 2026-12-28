# Architecture

## Goals

- Original implementation (no Sherlock code reuse)
- Modular provider system
- Async scanning with bounded concurrency
- Clear evidence-based results
- Cross-platform CLI behavior

## Layers

- **CLI (`cli/`)**: parses commands and renders terminal output. `cli/app.py` is the argparse entry point; `cli/presentation.py` renders tables/summaries; `cli/animation.py` holds the banner reveal and scan intro; `cli/hero.py` renders the shaded-ramp eye hero (original shading technique inspired by diquu/ascii-anim); `cli/lineedit.py` is a small cross-platform line editor (placeholder, cursor keys, history); `cli/shell.py` is the interactive slash-command shell that reuses the existing CLI handlers.
- **Core (`core/`)**: coordinates scans, validates input, defines models/contracts.
- **Engine (`engine/`)**: executes async HTTP probes with retries/timeouts/cache hooks. Stealth adds one pinned browser identity per host (`BrowserIdentity`: UA, Accept-Language, matching Client Hints), rotated only when a block forces a retry; request headers follow request kind (`Sec-Fetch-Mode: navigate` for HTML document probes vs `cors` + `Origin`/`Referer` for JSON fetch probes); optional human pacing uses log-normal think time plus rare reading pauses; per-host concurrency and cooldown are bounded by semaphores; `host_block_limit` quarantines a host after repeated anti-bot blocks so later probes resolve as `unknown` evidence (`quarantine:<host>`) without touching the network. Shuffled order, same-origin warmup on challenge (reused as `Referer`), and fallback-endpoint retries round out the evasion path.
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

## Interactive shell flow

1. `main()` with no subcommand on a TTY (or `unforgotten shell`) builds `UnforgottenShell`.
2. `play_hero()` renders the centered shaded eye emblem; animation only runs when the stream is a TTY and `TERM != dumb`, otherwise the settled frame is written as plain text.
3. `read_line()` (in `cli/lineedit.py`) reads input with a colored prompt, dim placeholder, cursor editing, and Up/Down history on TTYs; redirected streams fall back to `stdin.readline()`.
4. Each line is dispatched by `UnforgottenShell.handle_line()`: slash commands map to existing CLI subcommands through `main([...])`, bare usernames/`@names` become `scan` invocations, and session toggles (`/stealth`, `/ghost`) inject the matching flags unless the line overrides them.
5. EOF, `/exit`, or `/quit` print a short goodbye and return `0`. Child command errors are caught (including argparse `SystemExit`) so one bad line never kills the shell.

## Stealth knobs

- `scan.stealth` / `--stealth`: pinned per-host identity, coherent request-kind headers, shuffled order, default jitter 250 ms.
- `scan.human_pacing` / `--human-pacing`: log-normal extra delay plus occasional reading pause (bounded by 60 s).
- `scan.host_concurrency` / `--host-concurrency`: semaphore limit per host (default 2).
- `scan.host_block_limit` / `--host-block-limit`: quarantine host after N real blocks (0 = off).
- `--ghost`: preset enabling stealth + human pacing + host concurrency 1 + host block limit 3 + jitter 400 ms; explicit flags override preset values.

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
