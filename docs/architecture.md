# Architecture

## Goals

- Original implementation (no Sherlock code reuse)
- Modular provider system
- Async scanning with bounded concurrency
- Clear evidence-based results
- Cross-platform CLI behavior

## Layers

- **CLI (`cli/`)**: parses commands and renders terminal output. `cli/app.py` is the argparse entry point; `cli/presentation.py` renders tables/summaries; `cli/animation.py` holds the banner reveal and scan intro; `cli/hero.py` renders the shaded-ramp eye hero (original shading technique inspired by diquu/ascii-anim); `cli/lineedit.py` is a small cross-platform line editor (placeholder, cursor keys, history); `cli/shell.py` is the interactive slash-command shell that reuses the existing CLI handlers.
- **Core (`core/`)**: coordinates scans, validates input, defines models/contracts. `core/watchlist.py` parses interval strings, resolves/validates watch filters against the catalog, snapshots found profiles per provider, diffs runs against the saved baseline (added/removed/changed/unchanged), executes watches through the normal `app.scan()` path so history/graph projection stay identical, and records change results into graph cases (`record_watch_result` attaches the username entity to the case and adds `watch_found`/`watch_lost`/`watch_changed` evidence with provider details and old/new values; `record_watch_results` aggregates non-error runs).
- **Engine (`engine/`)**: executes async HTTP probes with retries/timeouts/cache hooks. Stealth adds one pinned browser identity per host (`BrowserIdentity`: UA, Accept-Language, matching Client Hints), rotated only when a block forces a retry; request headers follow request kind (`Sec-Fetch-Mode: navigate` for HTML document probes vs `cors` + `Origin`/`Referer` for JSON fetch probes); optional human pacing uses log-normal think time plus rare reading pauses; per-host concurrency and cooldown are bounded by semaphores; `host_block_limit` quarantines a host after repeated anti-bot blocks so later probes resolve as `unknown` evidence (`quarantine:<host>`) without touching the network. Shuffled order, same-origin warmup on challenge (reused as `Referer`), and fallback-endpoint retries round out the evasion path.
- **Anti-bot (`engine/antibot.py` + `core/challenge.py`)**: classifies challenge/edge-block pages and auth redirects as `unknown` evidence (never false found/not_found), and drives retry/fallback decisions. Body markers are status-aware: unambiguous interstitial strings match under any status, context phrases match as the page title/blocked status/tiny body, and weak vendor strings (`captcha`, `challenge-platform`, `awswaf`, `ray id`, ...) only match on blocked statuses or challenge-shaped small pages, so normal pages embedding reCAPTCHA config or Cloudflare bot-management scripts are not false positives.
- **Challenge bypass (`engine/challenge_bypass.py`)**: pluggable `ChallengeSolver` backends that clear an interstitial or edge TLS block and return a `ChallengeSolution` (clearance cookies, User-Agent, solved page). `FlareSolverrSolver` calls a running FlareSolverr-compatible service (`--challenge-solver-url` / `$FLARESOLVERR_URL` / default `http://127.0.0.1:8191/v1`); `CurlCffiSolver` makes a browser-impersonated request through optional `curl_cffi` (`pip install "unforgotten[tls]"`) with a real Chrome TLS/HTTP2 fingerprint; `PlaywrightSolver` drives optional local Chromium (`pip install "unforgotten[browser]"` + `playwright install chromium`), falling back to installed Chrome/Edge channels or executables, masking `navigator.webdriver` with an init script, and clicking a Cloudflare Turnstile checkbox when present; `AutoSolver` tries FlareSolverr, then curl_cffi, then Playwright. The scanner calls the solver at most once per host (per-host async lock), loads returned cookies into the shared `httpx` cookie jar for that hostname, pins the solver User-Agent (suppressing non-matching Client Hints), and evaluates the solved page directly when it is clean and answers the same GET URL. Otherwise the next retry reuses the clearance cookies/UA. A solved probe does not consume the host block budget; solver failures fall through to the existing unknown/evidence path.
- **Providers (`providers/`)**: platform-specific request/response logic.
- **Intelligence (`intelligence/`)**: ranking, filtering, summary statistics, and cross-platform correlation scoring (`intelligence/correlation.py`) over graph usernames: linked profiles, edge confidence, provider coverage, category diversity, and resolved/linked domains produce an explainable 0-100 score with breakdown and reasons. `intelligence/enrichment.py` adds domain enrichment connectors: DNS-over-HTTPS (`dns.google` JSON API for A/AAAA/CNAME/NS/MX/TXT), RDAP (`rdap.org/domain/<domain>`), and WHOIS (IANA bootstrap + `refer:` follow-up), with timeout/byte bounds, per-connector error capture, flat record rows, and graph projection into IP/domain/registrar entities, edges, and evidence.
- **Storage (`storage/`)**: SQLite persistence for history, cache, the entity graph (nodes, edges, evidence, cases), and the watchlist (`storage/watchlist.py`: username, filters, interval, last run/investigation, found baseline, last change, last error).
- **Export (`export/`)**: report writers (JSON/CSV/TXT/HTML/Markdown), graph JSON/GraphML exporters, lossless graph JSON/GraphML importers (`export/graph_import.py`, merge/upsert with invalid-row skipping and `--dry-run`), and shareable report packs (`export/report_pack.py`: rendered reports + `investigation.json` + optional graph bundle + SHA-256 manifest, verified by `report verify`).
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
4. Each line is dispatched by `UnforgottenShell.handle_line()`: slash commands map to existing CLI subcommands through `main([...])`, bare usernames/`@names` become `scan` invocations, and session toggles (`/stealth`, `/ghost`, `/bypass`) inject the matching flags unless the line overrides them.
5. EOF, `/exit`, or `/quit` print a short goodbye and return `0`. Child command errors are caught (including argparse `SystemExit`) so one bad line never kills the shell.

## Stealth knobs

- `scan.stealth` / `--stealth`: pinned per-host identity, coherent request-kind headers, shuffled order, default jitter 250 ms.
- `scan.human_pacing` / `--human-pacing`: log-normal extra delay plus occasional reading pause (bounded by 60 s).
- `scan.host_concurrency` / `--host-concurrency`: semaphore limit per host (default 2).
- `scan.host_block_limit` / `--host-block-limit`: quarantine host after N real blocks (0 = off).
- `scan.bypass_challenges` / `--bypass-challenges`: solve interstitials once per host through the configured solver and replay clearance cookies/UA (`--no-bypass-challenges` disables).
- `scan.challenge_solver` / `--challenge-solver`: `auto` | `flaresolverr` | `curl_cffi` | `playwright` | `off` (default `auto`).
- `scan.challenge_solver_url` / `--challenge-solver-url`: FlareSolverr endpoint (default `$FLARESOLVERR_URL` or `http://127.0.0.1:8191/v1`).
- `scan.challenge_timeout` / `--challenge-timeout`: per-challenge solver budget in seconds (default 45).
- `--ghost`: preset enabling stealth + human pacing + host concurrency 1 + host block limit 3 + challenge bypass + jitter 400 ms; explicit flags override preset values.

## Challenge bypass flow

1. Probe returns a challenge marker or blocked status (403/429/5xx, `cf-mitigated`, interstitial body).
2. On first block for that host, `_try_bypass()` takes the host solver lock, calls the configured `ChallengeSolver` once with the profile URL, and marks the host as attempted (later blocks on the same host reuse the clearance, never re-solve).
3. `_apply_solution()` adds every returned cookie to `context.client.cookies` for the requested hostname and pins the host's `BrowserIdentity` to the solver's User-Agent.
4. If the solver returned a clean page for this exact GET URL (status-aware no-challenge-marker check, non-blocked status), the scanner builds an `httpx.Response` from it and evaluates it through the normal provider path; otherwise the next retry carries the clearance cookie + matching UA. Solved probes do not increment `host_blocks`.
5. Solver errors/unavailability are logged at debug level and fall through to the standard challenge handling (`unknown` with marker evidence, cooldown, quarantine accounting, fallback endpoints).

## Graph import / report pack flow

1. `graph export` writes a JSON or GraphML bundle (full graph or root subgraph); GraphML carries node/edge properties and timestamps as data keys so a round trip is lossless for entities/edges.
2. `graph import` infers JSON or GraphML from the extension, validates each row (entity/edge types, confidence, required fields, referenced subjects), skips invalid rows with a count, and upserts valid records into the local graph store. `--dry-run` validates and counts without writing.
3. `report pack` renders the selected formats for an investigation, always adds `investigation.json`, optionally embeds `graph.json` + `graph.graphml` (full graph, username subgraph, or case subgraph), and writes a `manifest.json` listing each file with size and SHA-256.
4. `report verify` checks the manifest and every file checksum inside the zip and reports mismatches (non-zero exit) or verified counts; `/api/correlate` exposes the same correlation rows shown by `graph correlate`.

## Watchlist flow

1. `watch add <username>` validates the username, resolves platform names/ids to canonical provider ids, validates categories, and parses `--every` (`30m`, `6h`, `1d`, or seconds ≥ 60). Re-adding an existing username updates filters/interval and keeps its baseline and run history.
2. `watch run [username] [--due]` selects the requested watch, all watches, or only watches whose `last_run_at + interval` has elapsed. Each watch is scanned through `app.scan()` with its stored filters, so results land in history and the graph as usual.
3. The found-profile snapshot (`provider_id -> provider_name/profile_url/confidence/category`) is diffed against the watch baseline. The first run only establishes the baseline; later runs report added, removed, and changed providers. A failing watch records `last_error` (baseline untouched) and the rest of the batch still runs.
4. `watch list` shows schedule/due state and last change counts (`+a -r ~c`), `watch show` prints the baseline and last error, and `watch run --fail-on-change` exits `3` when any watch changed (exit `1` on errors) for cron/Task Scheduler use. `watch run --case <id|label>` resolves the case before scanning, records membership + per-change evidence through `record_watch_results`, and `--case-pack <zip>` writes a case pack only when evidence was added; `--json --case` returns `{results, case, case_pack}` while `--json` alone keeps the plain results list.
5. `watch schedule [username] [--format auto|systemd|cron|task] [--output DIR] [--command CMD] [--workdir DIR]` renders the watchlist into native automation files (`core/scheduler.py`): one `.service`/`.timer` pair per watch for systemd user timers, a single crontab line scheduled at the GCD cadence of all watch intervals (`watch run --due`), or a PowerShell script registering one Windows Scheduled Task per watch with minute-granularity repetition. `auto` selects systemd on Linux, Task Scheduler on Windows, and cron elsewhere.

## Domain enrichment flow

1. `graph enrich <domain>` validates/normalizes the domain (bare hostname, IDNA to ASCII) and runs the selected connectors: DNS (DoH), RDAP, WHOIS. Each connector is isolated: a failure records `errors[connector]` and the remaining connectors still run.
2. `dns` resolves `A`, `AAAA`, `CNAME`, `NS`, `MX`, and `TXT` through the DNS-over-HTTPS JSON API; `rdap` reads `rdap.org/domain/<domain>` (events, status, entities, nameservers); `whois` queries `whois.iana.org`, follows `refer:` to the registrar server, and parses the key/value text (read capped at 256 KiB).
3. `flatten_records()` turns normalized fields into `{type, value, source}` rows for text tables and JSON consumers; `--json` returns the full report plus `graph` write counts.
4. `project_enrichment()` writes the domain entity, IP entities (`RESOLVES_TO` for A/AAAA), domain entities for nameservers/MX/CNAME (`LINKS_TO`), a `SOURCE` registrar entity, and evidence records (`domain_dns`, `domain_rdap`, `domain_whois`, `domain_<connector>_error`). `--case` links the domain to a case; `--no-graph` skips writes; re-projecting is idempotent by entity/edge/evidence id.
5. `scan --enrich [--enrich-limit N] [--enrich-connector ...]` runs `enrich_investigation()` after graph projection: unique domains from FOUND `profile_url` hosts are enriched, cached in `cache.db`'s `enrichment_cache` table for the configured cache TTL (`--no-cache` bypasses read/write), projected into the graph (case-linked when `--case` is set), and summarized in `investigation.options["enrichment"]`.

## Graph API and UI

`graph serve` starts a threaded stdlib HTTP server (`api/server.py`) exposing read endpoints over `graph.db` (`/api/health`, `/api/graph/stats`, `/api/entities`, `/api/entity`, `/api/subgraph`, `/api/evidence`, `/api/cases`, `/api/case-members`, `/api/case-members/remove`, `/api/correlate`, `/api/transforms`, `/api/path`, `/api/timeline`, `/api/search`, `/api/case-summary`, `/api/case-pack`, `/api/layouts`, `/api/layout`) and JSON mutation endpoints (`POST /api/entities`, `POST /api/cases`, `POST /api/case-members`, `POST /api/evidence`, `POST /api/evidence/update`, `POST /api/evidence/delete`, `POST /api/merge`, `POST /api/layouts`, `POST /api/layout/delete`). `GraphStore.save_layout(name, payload)` validates and upserts named node-position layouts in the `layouts` table (name required and bounded, root must be an existing entity, `unforgotten.layout/1` schema, non-empty finite positions capped at 5000, coordinates clamped to ±100000, optional finite view x/y/k) and returns the stored payload with server `savedAt`; `get_layout(name)`, `list_layouts(root_id?, limit)` (summaries with `node_count`), and `delete_layout(name)` back `GraphApi.layouts/layout/save_layout/delete_layout` and the HTTP endpoints (`POST /api/layouts` accepts `{name, layout}` or a flat `{name, root_id, positions, view}` body; unknown root -> 404, validation errors -> 400; `POST /api/layout/delete` -> 404 for missing names). The `graph layout` CLI group shares the same `GraphStore` methods: `save <name> --file <json|->` (reads a UI-exported layout or a `{name, layout}` wrapper, missing root -> exit 2), `list [--root] [--limit] [--json]`, `show <name> [--json]`, and `delete <name> [--json]`. `ValidationError` maps to `400` alongside `ValueError`. `GraphApi.add_evidence(subject_id, kind="note", summary, source="analyst", observed_at?, confidence?, raw_ref?, data?)` resolves the subject via `find_entity`/`get_entity`, collapses whitespace in the summary, defaults confidence to `medium`, and returns the saved evidence dict; `graph add-evidence <subject> ...` and `POST /api/evidence` share the same fields (missing subject/summary or bad data/confidence -> 400, unknown subject -> 404). `GraphStore.get_evidence(id)` / `update_evidence(id, ...)` / `delete_evidence(id)` back `GraphApi.update_evidence(evidence_id, ...)` and `delete_evidence(evidence_id)`: updates preserve unspecified fields, validate non-empty kind/summary/source, and because evidence ids are content hashes, editing hashed fields re-creates the row under its new deterministic id and deletes the old row; `graph edit-evidence <id> [--kind --summary --source --observed-at --confidence --raw-ref] [--json]`, `graph delete-evidence <id> [--json]`, `POST /api/evidence/update {id, ...}` and `POST /api/evidence/delete {id}` share it (missing id or validation error -> 400, unknown id -> 404). Mutations require `Content-Type: application/json` (bodies capped at 1 MiB), which forces a CORS preflight that the local server does not answer. `GraphStore.find_entity()` resolves an exact id, then a case-insensitive value (usernames first). `GraphStore.shortest_path()` runs a bounded BFS (default undirected, `--directed` follows edge direction, depth capped at 8, node cap 5000) and returns `{found, hops, nodes, edges, explored}` used by `graph pathfind` and `/api/path`. `GraphStore.merge_entities(primary, duplicate)` rewrites duplicate edges onto the primary (dropping self-loops and colliding ids), moves evidence, fills missing primary properties, records `merged_from`, promotes a richer duplicate label, and deletes the duplicate in one transaction; `graph merge` and `POST /api/merge` share it. `GraphStore.timeline()` returns evidence newest-first with `subject_label`/`subject_type`, filters by `subject_id`, `case_id` (case entity plus `part_of_case` members via one join, no subject-list cap), `kind`, `since`/`until`, and caps rows at 1000; `graph timeline` and `/api/timeline` expose the same payload (`items`, `total`, `returned`, `kinds`). `export/case_pack.py` builds a per-case zip: `case.html` and `case.md` (printable summary, member/relationship/evidence tables, all fields HTML-escaped), `case.json`, `graph.json` + `graph.graphml` for the case subgraph (depth 0-4, bounded by `limit`), and a `manifest.json` (`unforgotten.case-pack/1`) listing size + SHA-256 per file, so `report verify` also validates case packs. `build_case_pack_bytes()` serves `GET /api/case-pack?case=<id|label>&formats=html,md` as an `application/zip` attachment (missing case -> 400, unknown -> 404, bad format -> 400); `write_case_pack()` backs `graph case-pack <case> --output <zip>`. For scheduled retention, `graph case-pack <case> --output-dir DIR [--keep N]` and `watch run --case <case> --case-pack-dir DIR [--case-pack-keep N]` call `write_rotated_case_pack()`: it writes a timestamped `<case-slug>-<UTC digits>.zip` (counter suffix on same-timestamp collisions), prunes older files matching only `<case-slug>-<digits>[-<counter>].zip` down to the newest `keep` (validated positive int, default 10), leaves all other files untouched, and reports `keep`/`pruned` in JSON mode; `watch run` treats `--case-pack` and `--case-pack-dir` as mutually exclusive. `GraphStore.search(query, entity_type, case_id, limit)` runs one case-insensitive substring match across entities (id/label/value/properties_json), evidence (summary/source/kind/data_json/raw_ref, joined to its subject for labels), and edges (label/type, endpoints resolved for labels); `case_id` scopes to the case + `part_of_case` members and edges touching them, `entity_type` filters entities and restricts evidence/edge hits to that endpoint type, and `limit` (1-200) caps each section separately. `graph search <query> [--type T] [--case C] [--limit N] [--json]` and `GET /api/search?q=&type=&case=&limit=` return `{query, type, case_id, limit, entities, evidence, edges, counts}`. `GraphStore.case_metrics(case_id)` aggregates a case plus its `part_of_case` members: `member_count`/`member_types`, `edge_count`/`edge_types` (edges touching the case or a member), `evidence_count`/`evidence_kinds`, `first_observed`/`last_observed`, and `top_members` (top 5 by in-scope edge degree, then evidence count); `graph case-summary <case> [--json]` and `GET /api/case-summary?case=<id|label>` expose it (missing -> 400, unknown or non-case -> 404). The HTML UI lives in `api/ui.py` (self-contained CSS/JS, no CDN):

- SVG graph with a level-based elliptical layout, degree-scaled nodes, and per-type colors/legend.
- Pan (background drag), wheel zoom around the cursor, `+`/`-`/`0` shortcuts, and node dragging that updates attached edges live.
- Filter chips per node type, an edge-type selector, and a live in-view search that dims non-matching nodes.
- Click to select a node: highlights its neighborhood, filters evidence to its subject when available, and enables `Pivot from selected node` (double-click also pivots).
- Export the current view as SVG or the subgraph data as JSON; case member detach reloads members, subgraph, and stats.
- Shortest-path panel (from/to ids, usernames, or values; directed toggle) listing each hop and edge, with focus/open on the current graph.
- Evidence timeline panel with username/case/kind filters; reloads with the subgraph scope and focuses or opens the subject entity when a row is clicked.
- Case members panel with a "Download case pack (zip)" button (enabled while a case is open) that downloads `/api/case-pack?case=<case_id>&formats=html,md` without leaving the page.
- Unified search box: one query hits `/api/search` and lists entity, evidence, and edge matches together; "open" jumps the subgraph to the matched entity or evidence subject.
- Saved layouts: node positions plus pan/zoom view are persisted per subgraph root in `localStorage` (`unforgotten.layout.v1.<root_id>`), auto-saved on node drag, restored on render (new nodes fall back to the automatic layout), with "Save layout" and "Clear layout" buttons. "Export layout" downloads `{schema: "unforgotten.layout/1", root_id, positions, view, savedAt}` JSON; "Import layout" validates positions/client bounds, applies matching node ids (reported as matched/total), saves them locally, and re-renders. Named shared layouts live on the graph server: "Save shared" posts the current payload to `/api/layouts`, the `shared layouts...` dropdown is populated from `GET /api/layouts`, "Load shared" fetches `/api/layout?name=...` and applies it through the same `applyLayoutObject` path, and "Delete shared" posts to `/api/layout/delete`; `layoutName` doubles as the name field and select sync.
- Case dashboard line at the top of the Case members panel: `/api/case-summary` renders member/edge/evidence counts with type/kind breakdowns, observed window, and top connected members.
- "Add evidence / note" form under the Evidence table post JSON to `/api/evidence` (subject defaults to the selected node), prepend the returned record to the visible evidence table, and refresh the timeline.
- Each evidence row carries edit/delete actions: edit opens the "Edit evidence" form prefilled from the record and saves via `POST /api/evidence/update` (replacing the row in place, since the id may change), delete asks for confirmation and calls `POST /api/evidence/delete`; both re-render the evidence table and refresh the timeline.
- Edit controls: create case (name/description), create entity (type/value/label/properties JSON), attach the selected node to a case picked from the dropdown, and merge a duplicate (id or value) into the selected primary after a confirmation prompt; all refresh stats/cases and reload the subgraph.
- Transform catalog browser fed by `/api/transforms`, plus the live cross-platform correlation table.

## Result model

A result is evidence-based and includes:

- status (`found`, `not_found`, `unknown`, `error`, `invalid`)
- confidence (`high`, `medium`, `low`, `none`)
- reason/evidence text
- HTTP metadata and timing

## Extending providers

1. Add a provider class in `providers/catalog.py` (or a new module).
2. Implement `metadata`, `build_request()`, and `evaluate()` (or JSON variant).
3. Register it in `providers/registry.py`. For status-code sites, adding one pipe-delimited row to `providers/extra.py` (`id|Name|category|site_url|profile_url_template|flags`) is enough: `TableProvider` builds the request from the template, `b` selects the browser User-Agent, and `!marker;marker` adds not-found body markers. Duplicate ids fail at build time.
4. Add tests for positive/negative/ambiguous responses.

## Safety / accuracy notes

- Username matches are not identity proof.
- Providers should prefer conservative classification to avoid false positives.
- Ambiguous/rate-limited responses are reported as `unknown`.
