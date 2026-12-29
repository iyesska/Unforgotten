from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)

from unforgotten.cli.animation import play_completion_pulse, play_scan_intro, supports_animation
from unforgotten.cli.presentation import (
    get_console,
    render_banner,
    render_error,
    render_history_diff,
    render_history_table,
    render_notice,
    render_platforms_table,
    render_scan_table,
    render_summary,
)
from unforgotten.config.paths import get_paths
from unforgotten.config.settings import (
    config_to_dict,
    ensure_config_exists,
    load_config,
)
from unforgotten.core.app import UnforgottenApp
from unforgotten.core.errors import UnforgottenError, ValidationError
from unforgotten.core.selection import select_providers
from unforgotten.core.validation import read_usernames_file, validate_usernames
from unforgotten.export.engine import ExportEngine
from unforgotten.utils.logging import configure_logging
from unforgotten.version import __version__

if TYPE_CHECKING:
    from unforgotten.core.models import Investigation


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unforgotten",
        description="Unforgotten - professional OSINT username reconnaissance CLI.",
    )
    parser.add_argument("--version", action="version", version=f"unforgotten {__version__}")
    parser.add_argument("--no-color", action="store_true", help="Disable colored output.")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging.")

    sub = parser.add_subparsers(dest="command")

    scan = sub.add_parser("scan", help="Scan one or more usernames across platforms.")
    scan.add_argument("usernames", nargs="*", help="One or more usernames to scan.")
    scan.add_argument("-f", "--file", help="Path to a file with one username per line.")
    scan.add_argument(
        "-p",
        "--platform",
        action="append",
        default=[],
        help="Limit scan to platform id/name. Repeatable.",
    )
    scan.add_argument(
        "-c", "--category", action="append", default=[], help="Limit scan to category. Repeatable."
    )
    scan.add_argument("--timeout", type=float, default=None, help="Request timeout in seconds.")
    scan.add_argument(
        "--concurrency",
        type=int,
        default=None,
        help="Max in-flight requests (default 64).",
    )
    scan.add_argument(
        "--retries", type=int, default=None, help="Retry count for transient failures."
    )
    scan.add_argument(
        "--include-nsfw",
        action="store_true",
        default=None,
        help="Include NSFW platforms when available (defaults to config).",
    )
    scan.add_argument("--no-cache", action="store_true", help="Bypass local cache.")
    scan.add_argument("--found-only", action="store_true", help="Show only found matches.")
    scan.add_argument("--all", action="store_true", help="Show all results including not_found.")
    scan.add_argument(
        "--status",
        choices=["found", "not_found", "unknown", "error", "invalid"],
        help="Filter by status.",
    )
    scan.add_argument(
        "--min-confidence", choices=["low", "medium", "high"], help="Minimum confidence to display."
    )
    scan.add_argument("--export", help="Export report to a file path.")
    scan.add_argument(
        "--format",
        choices=["json", "csv", "txt", "html", "md"],
        help="Export format (defaults to file extension).",
    )
    scan.add_argument("--no-banner", action="store_true", help="Hide ASCII banner.")
    scan.add_argument(
        "--animate",
        action="store_true",
        help="Enable terminal animations (banner reveal, scan intro, live hit ticker; TTY only).",
    )
    scan.add_argument(
        "--exploded", action="store_true", help="Show expanded evidence view for each result."
    )
    scan.add_argument(
        "--exclude-platform",
        action="append",
        default=[],
        help="Exclude a platform id/name. Repeatable.",
    )
    scan.add_argument(
        "--exclude-category",
        action="append",
        default=[],
        help="Exclude a category. Repeatable.",
    )
    scan.add_argument(
        "--max-platforms",
        type=int,
        default=None,
        help="Limit number of platforms scanned (after filters).",
    )
    scan.add_argument(
        "--proxy", default=None, help="HTTP/HTTPS proxy URL (e.g. http://127.0.0.1:8080)."
    )
    scan.add_argument("--user-agent", default=None, help="Custom User-Agent header.")
    scan.add_argument(
        "--stealth",
        action="store_true",
        help=(
            "Stealth mode: pinned per-host browser identity, coherent fetch headers, "
            "shuffled platform order, and request jitter."
        ),
    )
    scan.add_argument(
        "--delay-ms",
        type=int,
        default=None,
        help="Fixed delay in milliseconds before each request.",
    )
    scan.add_argument(
        "--jitter-ms",
        type=int,
        default=None,
        help="Pacing spread in milliseconds (defaults to 250 in stealth, 400 in ghost mode).",
    )
    scan.add_argument(
        "--human-pacing",
        action="store_true",
        help="Use log-normal think time with occasional reading pauses instead of uniform jitter.",
    )
    scan.add_argument(
        "--host-concurrency",
        type=int,
        default=None,
        help="Max concurrent requests per host (default 2; ghost mode uses 1).",
    )
    scan.add_argument(
        "--host-block-limit",
        type=int,
        default=None,
        help=(
            "Quarantine a host after N anti-bot blocks, resolving its remaining probes "
            "as unknown (0 disables; ghost mode uses 3)."
        ),
    )
    scan.add_argument(
        "--ghost",
        action="store_true",
        help=(
            "Ghost preset: stealth, human pacing, one request per host at a time, "
            "host quarantine after repeated blocks, and anti-bot challenge solving."
        ),
    )
    scan.add_argument(
        "--bypass-challenges",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Solve an anti-bot challenge once per host through the configured solver, "
            "replay its clearance cookies and User-Agent, and evaluate the solved page. "
            "Enabled by --ghost; use --no-bypass-challenges to disable."
        ),
    )
    scan.add_argument(
        "--challenge-solver",
        choices=("auto", "flaresolverr", "curl_cffi", "playwright", "off"),
        default=None,
        help=(
            "Challenge solver backend (default auto: FlareSolverr service, then "
            "curl_cffi TLS impersonation, then local Playwright Chromium/Chrome)."
        ),
    )
    scan.add_argument(
        "--challenge-solver-url",
        default=None,
        help=("FlareSolverr endpoint (default $FLARESOLVERR_URL or http://127.0.0.1:8191/v1)."),
    )
    scan.add_argument(
        "--challenge-timeout",
        type=float,
        default=None,
        help="Seconds the solver may spend on one challenge (default 45).",
    )
    scan.add_argument(
        "--no-history", action="store_true", help="Do not save this scan to investigation history."
    )
    scan.add_argument("--no-progress", action="store_true", help="Disable progress bar.")
    scan.add_argument(
        "--quiet", action="store_true", help="Print only found profile URLs (one per line)."
    )
    scan.add_argument(
        "--json", action="store_true", help="Print full scan result as JSON to stdout."
    )
    scan.add_argument(
        "--json-lines",
        action="store_true",
        help="Stream one JSON object per result as it completes (NDJSON), then a summary line.",
    )
    scan.add_argument(
        "--only-found-export",
        action="store_true",
        help="When exporting, include only found results.",
    )
    scan.add_argument(
        "--fail-on-found",
        action="store_true",
        help="Exit with code 3 when at least one match is found (for automation).",
    )
    scan.add_argument(
        "--case",
        dest="case_id",
        help="Attach scan to an existing graph case/workspace id.",
    )
    scan.add_argument(
        "--enrich",
        action="store_true",
        help="Auto-enrich domains from found profile URLs (DNS/RDAP/WHOIS) into the graph.",
    )
    scan.add_argument(
        "--enrich-limit",
        type=int,
        default=3,
        help="Max discovered domains to enrich per scan (default 3, 0 disables).",
    )
    scan.add_argument(
        "--enrich-connector",
        action="append",
        choices=["dns", "rdap", "whois"],
        default=None,
        help="Connector for --enrich. Repeatable; default runs all three.",
    )

    platforms = sub.add_parser("platforms", help="Platform catalog commands.")
    platforms_sub = platforms.add_subparsers(dest="platforms_command", required=True)
    platforms_list = platforms_sub.add_parser("list", help="List supported platforms.")
    platforms_list.add_argument("--category", help="Filter by category.")
    platforms_list.add_argument(
        "--include-nsfw", action="store_true", help="Include NSFW platforms."
    )
    platforms_list.add_argument(
        "--search", help="Filter platforms by text in id, name, category, or notes."
    )
    platforms_search = platforms_sub.add_parser("search", help="Search supported platforms.")
    platforms_search.add_argument("query", help="Text to match in id, name, category, or notes.")
    platforms_search.add_argument("--category", help="Filter by category.")
    platforms_search.add_argument(
        "--include-nsfw", action="store_true", help="Include NSFW platforms."
    )
    platforms_info = platforms_sub.add_parser("info", help="Show details for one platform.")
    platforms_info.add_argument("name", help="Platform id or name.")
    platforms_sub.add_parser("categories", help="List available platform categories.")
    platforms_audit = platforms_sub.add_parser(
        "audit",
        help="Probe platforms with a nonexistent username to catch false positives.",
    )
    platforms_audit.add_argument(
        "--username",
        default="zzprobe9f3k2xq7",
        help="Nonexistent probe username (default: zzprobe9f3k2xq7).",
    )
    platforms_audit.add_argument(
        "-p",
        "--platform",
        action="append",
        default=[],
        help="Limit audit to platform id/name. Repeatable.",
    )
    platforms_audit.add_argument(
        "-c",
        "--category",
        action="append",
        default=[],
        help="Limit audit to category. Repeatable.",
    )
    platforms_audit.add_argument(
        "--limit", type=int, default=0, help="Audit only the first N selected platforms (0 = all)."
    )
    platforms_audit.add_argument(
        "--timeout", type=float, default=15.0, help="Request timeout in seconds."
    )
    platforms_audit.add_argument(
        "--concurrency", type=int, default=32, help="Max in-flight requests (default 32)."
    )
    platforms_audit.add_argument("--retries", type=int, default=0, help="Retry count.")
    platforms_audit.add_argument(
        "--include-nsfw", action="store_true", help="Include NSFW platforms."
    )
    platforms_audit.add_argument(
        "--json", action="store_true", dest="json_output", help="Print full results as JSON."
    )
    platforms_audit.add_argument(
        "--fail-on-found",
        action="store_true",
        help="Exit with code 3 when any platform reports found for the probe name.",
    )

    history = sub.add_parser("history", help="Show investigation history.")
    history_sub = history.add_subparsers(dest="history_command")
    history.add_argument("--limit", type=int, default=20, help="Number of investigations to show.")
    history.add_argument("--show", help="Show a specific investigation by id.")
    history_clear = history_sub.add_parser("clear", help="Delete all saved investigations.")
    history_clear.add_argument("--yes", action="store_true", help="Confirm deletion.")
    history_diff = history_sub.add_parser(
        "diff", help="Compare the statuses of two saved investigations."
    )
    history_diff.add_argument("old_id", help="Older investigation id (baseline).")
    history_diff.add_argument("new_id", help="Newer investigation id to compare against.")
    history_diff.add_argument("--json", action="store_true", help="Print the diff as JSON.")

    report = sub.add_parser("report", help="Export a saved investigation.")
    report_sub = report.add_subparsers(dest="report_command", required=True)
    report_export = report_sub.add_parser("export", help="Export investigation report.")
    report_export.add_argument(
        "--id", dest="investigation_id", help="Investigation id (defaults to latest)."
    )
    report_export.add_argument("--output", required=True, help="Output file path.")
    report_export.add_argument(
        "--format",
        choices=["json", "csv", "txt", "html", "md"],
        help="Export format (defaults to file extension).",
    )
    report_pack = report_sub.add_parser(
        "pack", help="Build a shareable zip pack (reports + manifest + checksums + optional graph)."
    )
    report_pack.add_argument(
        "--id", dest="investigation_id", help="Investigation id (defaults to latest)."
    )
    report_pack.add_argument("--output", required=True, help="Output .zip path.")
    report_pack.add_argument(
        "--formats",
        default="html,md",
        help="Comma-separated report formats to include (html, md, txt, csv).",
    )
    report_pack.add_argument(
        "--username", help="Include a graph subgraph for this username in the pack."
    )
    report_pack.add_argument(
        "--case", dest="case_id", help="Include a graph subgraph for this case in the pack."
    )
    report_pack.add_argument(
        "--graph", action="store_true", help="Include the full graph bundle (JSON + GraphML)."
    )
    report_pack.add_argument("--depth", type=int, default=2, help="Subgraph depth for graph files.")
    report_pack.add_argument(
        "--limit", type=int, default=5000, help="Max nodes/edges for graph files."
    )
    report_pack.add_argument("--json", action="store_true", help="Print JSON result.")
    report_verify = report_sub.add_parser(
        "verify", help="Verify a report pack's manifest and per-file checksums."
    )
    report_verify.add_argument("path", help="Path to the report pack .zip.")
    report_verify.add_argument("--json", action="store_true", help="Print JSON result.")

    config = sub.add_parser("config", help="Configuration commands.")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_sub.add_parser("show", help="Show effective configuration.")
    config_sub.add_parser("path", help="Show config file path.")
    config_sub.add_parser("init", help="Create config file with defaults.")

    cache = sub.add_parser("cache", help="Cache management commands.")
    cache_sub = cache.add_subparsers(dest="cache_command", required=True)
    cache_sub.add_parser("path", help="Show cache database path.")
    cache_sub.add_parser("stats", help="Show cache entry statistics.")
    cache_sub.add_parser("clear", help="Clear cached scan results.")

    graph = sub.add_parser("graph", help="Graph/workspace commands (Maltego-like entity graph).")
    graph_sub = graph.add_subparsers(dest="graph_command", required=True)
    graph_sub.add_parser("path", help="Show graph database path.")
    graph_stats = graph_sub.add_parser("stats", help="Show graph node/edge/evidence counts.")
    graph_stats.add_argument("--json", action="store_true", help="Print JSON result.")
    graph_entities = graph_sub.add_parser("entities", help="List graph entities.")
    graph_entities.add_argument(
        "--type",
        dest="entity_type",
        help="Filter by entity type (username, profile, provider, domain, url, ...).",
    )
    graph_entities.add_argument("--search", help="Search text in entity id/label/value.")
    graph_entities.add_argument("--limit", type=int, default=50, help="Max entities to show.")
    graph_entities.add_argument("--json", action="store_true", help="Print JSON result.")
    graph_subgraph = graph_sub.add_parser("subgraph", help="Show entity subgraph as JSON.")
    graph_subgraph.add_argument(
        "entity_id", nargs="?", help="Root entity id (or use --username/--case)."
    )
    graph_subgraph.add_argument(
        "--username", help="Resolve root by username value instead of entity id."
    )
    graph_subgraph.add_argument("--case", dest="case_id", help="Resolve root by case/workspace id.")
    graph_subgraph.add_argument("--depth", type=int, default=2, help="Traversal depth (0-4).")
    graph_subgraph.add_argument("--limit", type=int, default=500, help="Max edges/nodes to walk.")
    graph_subgraph.add_argument("--output", help="Write JSON to file instead of stdout.")

    graph_export = graph_sub.add_parser(
        "export", help="Export graph (full or subgraph) to JSON/GraphML."
    )
    graph_export.add_argument(
        "--output", required=True, help="Output file path (.json or .graphml)."
    )
    graph_export.add_argument(
        "--format", choices=["json", "graphml"], help="Export format (defaults to file extension)."
    )
    graph_export.add_argument("--username", help="Export only the subgraph for this username.")
    graph_export.add_argument("--entity-id", help="Export only the subgraph for this entity id.")
    graph_export.add_argument(
        "--case", dest="case_id", help="Export only the subgraph for this case id."
    )
    graph_export.add_argument(
        "--depth", type=int, default=2, help="Subgraph depth when username/entity-id/case is set."
    )
    graph_export.add_argument("--limit", type=int, default=5000, help="Max nodes/edges to export.")

    graph_import = graph_sub.add_parser(
        "import", help="Import a graph bundle from JSON or GraphML (merge/round-trip)."
    )
    graph_import.add_argument("path", help="Path to a .json or .graphml file.")
    graph_import.add_argument(
        "--format",
        choices=["json", "graphml"],
        help="Input format (defaults to the file extension).",
    )
    graph_import.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and count records without writing to the graph store.",
    )
    graph_import.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_build = graph_sub.add_parser(
        "build-from-history",
        help="Project saved scan history into the graph store (backfill/migration).",
    )
    graph_build.add_argument(
        "--limit", type=int, default=0, help="Max investigations to project (0 = all)."
    )

    graph_clear = graph_sub.add_parser("clear", help="Delete all graph nodes/edges/evidence.")
    graph_clear.add_argument("--yes", action="store_true", help="Confirm deletion.")

    graph_transforms = graph_sub.add_parser(
        "transforms", help="List available graph transforms (provider pivots)."
    )
    graph_transforms.add_argument(
        "--search", help="Filter transforms by id/name/category/provider."
    )
    graph_transforms.add_argument("--limit", type=int, default=200, help="Max transforms to show.")

    graph_pivot = graph_sub.add_parser(
        "pivot",
        help="Run one provider transform on a username and project results into graph.",
    )
    graph_pivot.add_argument("username", help="Username to pivot on.")
    graph_pivot.add_argument(
        "--transform",
        required=True,
        help="Transform id or provider id (e.g. provider:github or github).",
    )
    graph_pivot.add_argument(
        "--no-history", action="store_true", help="Do not save this pivot to history."
    )
    graph_pivot.add_argument("--case", dest="case_id", help="Attach pivot to a case/workspace id.")
    graph_pivot.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_local = graph_sub.add_parser(
        "local-pivot",
        help="Run a local graph transform (no network), e.g. URL/Profile -> Domain.",
    )
    graph_local.add_argument("entity_id", nargs="?", help="Source entity id to pivot from.")
    graph_local.add_argument(
        "--transform",
        default="builtin:domain-from-url",
        help="Local transform id (default: builtin:domain-from-url).",
    )
    graph_local.add_argument(
        "--case", dest="case_id", help="Optional case id to link new nodes to."
    )
    graph_local.add_argument(
        "--all-matching",
        action="store_true",
        help="Run on all entities whose type is supported by the transform.",
    )
    graph_local.add_argument(
        "--limit",
        type=int,
        default=1000,
        help="Max source entities when using --all-matching.",
    )
    graph_local.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_run = graph_sub.add_parser(
        "run",
        help="Run a transform on an entity (generic pivot: local or provider username transform).",
    )
    graph_run.add_argument("entity_id", help="Source entity id.")
    graph_run.add_argument(
        "--transform",
        required=True,
        help="Transform id (e.g. provider:github, builtin:domain-from-url).",
    )
    graph_run.add_argument("--case", dest="case_id", help="Optional case id to attach results to.")
    graph_run.add_argument(
        "--no-history", action="store_true", help="Do not save provider pivots to history."
    )
    graph_run.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_correlate = graph_sub.add_parser(
        "correlate", help="Score cross-platform identity correlation for graph usernames."
    )
    graph_correlate.add_argument(
        "username", nargs="?", help="Score one username instead of all graph usernames."
    )
    graph_correlate.add_argument(
        "--limit", type=int, default=50, help="Max username entities to score."
    )
    graph_correlate.add_argument(
        "--min-score", type=int, default=0, help="Only show scores at or above this value."
    )
    graph_correlate.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_pathfind = graph_sub.add_parser(
        "pathfind", help="Find the shortest path between two graph entities."
    )
    graph_pathfind.add_argument("source", help="Source entity id or username.")
    graph_pathfind.add_argument("target", help="Target entity id or username.")
    graph_pathfind.add_argument(
        "--max-depth", type=int, default=5, help="Maximum hops to explore (0-8, default 5)."
    )
    graph_pathfind.add_argument(
        "--directed",
        action="store_true",
        help="Follow edges from source to target only (default: undirected).",
    )
    graph_pathfind.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_merge = graph_sub.add_parser(
        "merge",
        help="Merge a duplicate entity into a primary entity and delete the duplicate.",
    )
    graph_merge.add_argument("primary", help="Primary entity id or value to keep.")
    graph_merge.add_argument("duplicate", help="Duplicate entity id or value to fold in.")
    graph_merge.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_timeline = graph_sub.add_parser(
        "timeline", help="Show graph evidence in reverse chronological order."
    )
    graph_timeline.add_argument(
        "--username", help="Scope to evidence recorded on a username entity."
    )
    graph_timeline.add_argument("--case", dest="case_id", help="Scope to a case and its members.")
    graph_timeline.add_argument("--kind", help="Filter by evidence kind (e.g. username_probe).")
    graph_timeline.add_argument(
        "--since", help="Only evidence observed at/after this ISO timestamp."
    )
    graph_timeline.add_argument(
        "--until", help="Only evidence observed at/before this ISO timestamp."
    )
    graph_timeline.add_argument("--limit", type=int, default=50, help="Max rows (1-1000).")
    graph_timeline.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_search = graph_sub.add_parser(
        "search", help="Search entities, evidence, and edges (optionally scoped to a case)."
    )
    graph_search.add_argument("query", help="Text to search for (case-insensitive).")
    graph_search.add_argument(
        "--type",
        dest="search_type",
        help="Restrict to an entity type (also filters evidence/edge endpoints to it).",
    )
    graph_search.add_argument("--case", dest="case_id", help="Scope to a case and its members.")
    graph_search.add_argument("--limit", type=int, default=50, help="Max hits per section (1-200).")
    graph_search.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_add_evidence = graph_sub.add_parser(
        "add-evidence", help="Attach an evidence record or analyst note to an entity or case."
    )
    graph_add_evidence.add_argument("subject", help="Subject entity id, value, or case label.")
    graph_add_evidence.add_argument("--kind", default="note", help="Evidence kind (default: note).")
    graph_add_evidence.add_argument("--summary", required=True, help="What was observed.")
    graph_add_evidence.add_argument(
        "--source", default="analyst", help="Evidence source (default: analyst)."
    )
    graph_add_evidence.add_argument("--observed-at", help="ISO timestamp (default: now).")
    graph_add_evidence.add_argument(
        "--confidence", choices=["low", "medium", "high"], help="Confidence level."
    )
    graph_add_evidence.add_argument("--raw-ref", help="Optional raw artifact reference.")
    graph_add_evidence.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_edit_evidence = graph_sub.add_parser(
        "edit-evidence", help="Edit an existing evidence record in place."
    )
    graph_edit_evidence.add_argument("evidence_id", help="Evidence id (ev:...).")
    graph_edit_evidence.add_argument("--kind", help="New kind.")
    graph_edit_evidence.add_argument("--summary", help="New summary.")
    graph_edit_evidence.add_argument("--source", help="New source.")
    graph_edit_evidence.add_argument("--observed-at", help="New ISO timestamp.")
    graph_edit_evidence.add_argument(
        "--confidence", choices=["low", "medium", "high"], help="New confidence level."
    )
    graph_edit_evidence.add_argument("--raw-ref", help="New raw artifact reference.")
    graph_edit_evidence.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_delete_evidence = graph_sub.add_parser(
        "delete-evidence", help="Delete an evidence record by id."
    )
    graph_delete_evidence.add_argument("evidence_id", help="Evidence id (ev:...).")
    graph_delete_evidence.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_case_summary = graph_sub.add_parser(
        "case-summary", help="Show dashboard metrics for a case (members, edges, evidence)."
    )
    graph_case_summary.add_argument("case", help="Case id or label.")
    graph_case_summary.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_case_pack = graph_sub.add_parser(
        "case-pack",
        help="Build a shareable case zip (case.html/md, case.json, graph, manifest).",
    )
    graph_case_pack.add_argument("case", help="Case id, label, or value.")
    pack_target = graph_case_pack.add_mutually_exclusive_group(required=True)
    pack_target.add_argument("--output", help="Output .zip path.")
    pack_target.add_argument(
        "--output-dir",
        help="Directory for timestamped case packs; older packs for the same case are pruned.",
    )
    graph_case_pack.add_argument(
        "--keep",
        type=int,
        default=10,
        help="With --output-dir: number of newest packs to keep per case (default 10).",
    )
    graph_case_pack.add_argument(
        "--formats",
        default="html,md",
        help="Comma-separated report formats to include (html, md; json is always included).",
    )
    graph_case_pack.add_argument(
        "--depth", type=int, default=4, help="Subgraph depth for graph files (0-4)."
    )
    graph_case_pack.add_argument(
        "--limit", type=int, default=5000, help="Max nodes/edges for graph files."
    )
    graph_case_pack.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_enrich = graph_sub.add_parser(
        "enrich", help="Enrich a domain with DNS (DoH), RDAP, and WHOIS records into the graph."
    )
    graph_enrich.add_argument("domain", help="Bare domain name to enrich (e.g. example.com).")
    graph_enrich.add_argument(
        "--connector",
        action="append",
        choices=["dns", "rdap", "whois"],
        default=None,
        help="Connector to run. Repeatable; default runs all three.",
    )
    graph_enrich.add_argument(
        "--no-graph",
        action="store_true",
        help="Only print records; do not write entities/edges/evidence to the graph.",
    )
    graph_enrich.add_argument("--case", dest="case_id", help="Attach enriched domain to a case id.")
    graph_enrich.add_argument(
        "--timeout", type=float, default=8.0, help="Per-connector network timeout (default 8s)."
    )
    graph_enrich.add_argument(
        "--whois-server", default="whois.iana.org", help="Initial WHOIS server (default IANA)."
    )
    graph_enrich.add_argument("--json", action="store_true", help="Print JSON result.")

    graph_serve = graph_sub.add_parser("serve", help="Serve local read-only graph API (JSON).")
    graph_serve.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    graph_serve.add_argument("--port", type=int, default=8787, help="Bind port (default: 8787).")

    graph_evidence = graph_sub.add_parser("evidence", help="List evidence records from the graph.")
    graph_evidence.add_argument("--subject", help="Filter by subject entity id.")
    graph_evidence.add_argument(
        "--username", help="Filter by username (resolves to username entity id)."
    )
    graph_evidence.add_argument("--limit", type=int, default=100, help="Max evidence rows to show.")

    graph_case = graph_sub.add_parser("case", help="Manage graph cases/workspaces.")
    graph_case_sub = graph_case.add_subparsers(dest="graph_case_command", required=True)
    graph_case_create = graph_case_sub.add_parser("create", help="Create a new case/workspace.")
    graph_case_create.add_argument("name", help="Case name.")
    graph_case_create.add_argument("--description", default="", help="Optional case description.")
    graph_case_list = graph_case_sub.add_parser("list", help="List cases/workspaces.")
    graph_case_list.add_argument("--limit", type=int, default=50, help="Max cases to show.")
    graph_case_list.add_argument("--json", action="store_true", help="Print JSON result.")
    graph_case_show = graph_case_sub.add_parser("show", help="Show one case by id.")
    graph_case_show.add_argument("case_id", help="Case entity id.")
    graph_case_show.add_argument("--json", action="store_true", help="Print JSON result.")
    graph_case_add = graph_case_sub.add_parser(
        "add-entity", help="Attach an existing graph entity to a case."
    )
    graph_case_add.add_argument("case_id", help="Case entity id.")
    graph_case_add.add_argument("entity_id", help="Entity id to attach.")
    graph_case_add.add_argument(
        "--run-id", default=None, help="Optional run/investigation id for the edge."
    )
    graph_case_members = graph_case_sub.add_parser(
        "members", help="List entities attached to a case."
    )
    graph_case_members.add_argument("case_id", help="Case entity id.")
    graph_case_members.add_argument("--limit", type=int, default=100, help="Max members to show.")
    graph_case_members.add_argument("--json", action="store_true", help="Print JSON result.")
    graph_case_remove = graph_case_sub.add_parser(
        "remove-entity", help="Detach an entity from a case."
    )
    graph_case_remove.add_argument("case_id", help="Case entity id.")
    graph_case_remove.add_argument("entity_id", help="Entity id to detach.")

    graph_layout = graph_sub.add_parser(
        "layout", help="Manage named shared node layouts stored with the graph."
    )
    graph_layout_sub = graph_layout.add_subparsers(dest="graph_layout_command", required=True)
    layout_list = graph_layout_sub.add_parser("list", help="List saved shared layouts.")
    layout_list.add_argument("--root", help="Only list layouts for this root entity id.")
    layout_list.add_argument("--limit", type=int, default=200, help="Max layouts to show.")
    layout_list.add_argument("--json", action="store_true", help="Print JSON result.")
    layout_show = graph_layout_sub.add_parser("show", help="Show one saved layout.")
    layout_show.add_argument("name", help="Layout name.")
    layout_show.add_argument("--json", action="store_true", help="Print full layout JSON.")
    layout_save = graph_layout_sub.add_parser(
        "save", help="Save a layout JSON file (UI export format) under a name."
    )
    layout_save.add_argument("name", help="Layout name.")
    layout_save.add_argument(
        "--file",
        required=True,
        help="Layout JSON file path, or '-' to read the layout from stdin.",
    )
    layout_save.add_argument("--json", action="store_true", help="Print JSON result.")
    layout_delete = graph_layout_sub.add_parser("delete", help="Delete a saved layout.")
    layout_delete.add_argument("name", help="Layout name.")
    layout_delete.add_argument("--json", action="store_true", help="Print JSON result.")

    watch = sub.add_parser(
        "watch",
        help="Watchlist: monitor usernames on an interval and report profile changes.",
    )
    watch_sub = watch.add_subparsers(dest="watch_command", required=True)
    watch_add = watch_sub.add_parser("add", help="Add or update a watched username.")
    watch_add.add_argument("username", help="Username to watch.")
    watch_add.add_argument(
        "-p",
        "--platform",
        action="append",
        default=[],
        help="Limit checks to platform id/name. Repeatable.",
    )
    watch_add.add_argument(
        "-c",
        "--category",
        action="append",
        default=[],
        help="Limit checks to category. Repeatable.",
    )
    watch_add.add_argument(
        "--exclude-platform",
        action="append",
        default=[],
        help="Exclude a platform id/name. Repeatable.",
    )
    watch_add.add_argument(
        "--exclude-category",
        action="append",
        default=[],
        help="Exclude a category. Repeatable.",
    )
    watch_add.add_argument(
        "--every", default="6h", help="Check interval: 30m, 6h, 1d, or seconds (minimum 60s)."
    )
    watch_add.add_argument("--json", action="store_true", help="Print JSON result.")
    watch_list = watch_sub.add_parser("list", help="List watched usernames and their schedule.")
    watch_list.add_argument("--limit", type=int, default=100, help="Max watches to show.")
    watch_list.add_argument("--json", action="store_true", help="Print JSON result.")
    watch_show = watch_sub.add_parser(
        "show", help="Show one watch with its baseline and last change."
    )
    watch_show.add_argument("username", help="Watched username.")
    watch_show.add_argument("--json", action="store_true", help="Print JSON result.")
    watch_history = watch_sub.add_parser("history", help="Show recorded watch runs, newest first.")
    watch_history.add_argument(
        "username", nargs="?", help="Limit history to this watched username."
    )
    watch_history.add_argument(
        "--limit", type=int, default=50, help="Max runs to show (default 50)."
    )
    watch_history.add_argument("--json", action="store_true", help="Print JSON result.")
    watch_remove = watch_sub.add_parser("remove", help="Remove a watched username.")
    watch_remove.add_argument("username", help="Watched username.")
    watch_run = watch_sub.add_parser(
        "run", help="Check watches now, diff against the baseline, and report changes."
    )
    watch_run.add_argument("username", nargs="?", help="Run only this watched username.")
    watch_run.add_argument(
        "--due", action="store_true", help="Run only watches whose interval has elapsed."
    )
    watch_run.add_argument(
        "--no-cache", action="store_true", help="Bypass the local cache for these checks."
    )
    watch_run.add_argument(
        "--fail-on-change",
        action="store_true",
        help="Exit with code 3 when any watch changed (for cron/Task Scheduler).",
    )
    watch_run.add_argument(
        "--case",
        help="Record detected changes in a graph case (id or label) and link the watched username.",
    )
    watch_run.add_argument(
        "--case-pack",
        help="With --case: write a case pack zip after changes were recorded.",
    )
    watch_run.add_argument(
        "--case-pack-dir",
        help="With --case: write a timestamped case pack into this directory and prune old ones.",
    )
    watch_run.add_argument(
        "--case-pack-keep",
        type=int,
        default=10,
        help="With --case-pack-dir: number of newest packs to keep per case (default 10).",
    )
    watch_run.add_argument(
        "--case-pack-formats",
        default="html,md",
        help="Comma-separated case pack formats: html,md (default: html,md).",
    )
    watch_run.add_argument(
        "--webhook",
        action="append",
        default=[],
        help="POST a JSON summary to this URL when watches change or fail. Repeatable.",
    )
    watch_run.add_argument(
        "--webhook-event",
        choices=["change", "always"],
        default="change",
        help="When the webhook fires: on changes/errors (change) or after every run (always).",
    )
    watch_run.add_argument(
        "--webhook-timeout",
        type=float,
        default=5.0,
        help="Seconds to wait for each webhook receiver (default 5).",
    )
    watch_run.add_argument(
        "--webhook-secret",
        default=None,
        help="HMAC-SHA256 secret for X-Unforgotten-Signature (default: UNFORGOTTEN_WEBHOOK_SECRET).",
    )
    watch_run.add_argument(
        "--webhook-retries",
        type=int,
        default=0,
        help="Retry failed webhook deliveries (network/429/5xx) up to N times, max 5 (default 0).",
    )
    watch_run.add_argument(
        "--lock",
        action="store_true",
        help="Skip the run when another watch run holds the lock file (safe for cron overlap).",
    )
    watch_run.add_argument(
        "--lock-file",
        default=None,
        help="Lock file path for --lock (default: watch-run.lock next to watchlist.db).",
    )
    watch_run.add_argument(
        "--lock-stale",
        type=float,
        default=3600.0,
        help="Treat lock files older than this many seconds as abandoned (default 3600).",
    )
    watch_run.add_argument("--json", action="store_true", help="Print JSON result.")
    watch_schedule = watch_sub.add_parser(
        "schedule",
        help="Generate native scheduler files (systemd timers, cron, Windows Task Scheduler).",
    )
    watch_schedule.add_argument("username", nargs="?", help="Generate only this watched username.")
    watch_schedule.add_argument(
        "--format",
        dest="schedule_format",
        choices=["auto", "systemd", "cron", "task"],
        default="auto",
        help="Scheduler format (default auto: systemd on Linux, task on Windows, cron elsewhere).",
    )
    watch_schedule.add_argument(
        "--output", help="Write generated files into this directory instead of printing them."
    )
    watch_schedule.add_argument(
        "--command",
        dest="schedule_command",
        default="unforgotten",
        help="Executable used in scheduled commands.",
    )
    watch_schedule.add_argument(
        "--workdir", default=None, help="Working directory for scheduled commands."
    )
    watch_schedule.add_argument(
        "--webhook",
        action="append",
        default=[],
        help="Embed this webhook URL into generated scheduled commands. Repeatable.",
    )
    watch_schedule.add_argument(
        "--webhook-event",
        choices=["change", "always"],
        default="change",
        help="Webhook trigger embedded into scheduled commands (default: change).",
    )
    watch_schedule.add_argument(
        "--lock",
        action="store_true",
        help="Embed --lock into scheduled commands so overlapping runs are skipped.",
    )
    watch_schedule.add_argument("--json", action="store_true", help="Print JSON result.")

    shell = sub.add_parser(
        "shell",
        help="Open the interactive prompt: animated hero, slash commands, line editing.",
    )
    shell.add_argument("--no-animate", action="store_true", help="Skip the hero animation.")
    shell.add_argument(
        "--stealth", action="store_true", help="Start the session with stealth mode enabled."
    )
    shell.add_argument(
        "--ghost", action="store_true", help="Start the session with ghost preset enabled."
    )
    shell.add_argument(
        "--bypass-challenges",
        action="store_true",
        help="Start the session with anti-bot challenge solving enabled.",
    )

    intro = sub.add_parser("intro", help="Show the hero screen (animated on a TTY).")
    intro.add_argument("--no-animate", action="store_true", help="Show the static hero screen.")

    return parser


def _resolve_format(path: str, explicit: str | None, default: str | None = None) -> str:
    aliases = {"markdown": "md"}
    valid = {"json", "csv", "txt", "html", "md"}
    if explicit:
        return aliases.get(explicit, explicit)
    suffix = Path(path).suffix.lower().lstrip(".")
    if suffix in valid:
        return suffix
    candidate = aliases.get((default or "").strip().lower(), (default or "").strip().lower())
    if candidate in valid:
        return candidate
    raise ValidationError("Could not infer export format. Use --format json|csv|txt|html|md.")


def _load_usernames(args: argparse.Namespace) -> list[str]:
    names: list[str] = list(args.usernames or [])
    if args.file:
        names.extend(read_usernames_file(args.file))
    if not names:
        raise ValidationError("Provide at least one username or use --file.")
    return validate_usernames(names)


def _handle_scan(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    usernames = _load_usernames(args)
    quiet = bool(getattr(args, "quiet", False))
    as_json = bool(getattr(args, "json", False))
    json_lines = bool(getattr(args, "json_lines", False))
    if as_json and json_lines:
        raise ValidationError("Choose either --json or --json-lines, not both.")
    machine_output = as_json or json_lines
    animate_flag = bool(getattr(args, "animate", False)) or bool(app.config.output.animate)
    animate = (
        animate_flag
        and not quiet
        and not machine_output
        and supports_animation(no_color=bool(getattr(args, "no_color", False)))
    )
    if not args.no_banner and not quiet and not machine_output:
        render_banner(
            console,
            animate=animate,
            no_color=bool(getattr(args, "no_color", False)),
        )

    # Mirror the coordinator's selection exactly so the progress total is real.
    include_nsfw = (
        bool(args.include_nsfw) if args.include_nsfw is not None else app.config.scan.include_nsfw
    )
    providers = select_providers(
        app.registry,
        platforms=args.platform or None,
        categories=args.category or None,
        exclude_platforms=args.exclude_platform or None,
        exclude_categories=args.exclude_category or None,
        include_nsfw=include_nsfw,
        max_platforms=(
            args.max_platforms if args.max_platforms is not None else app.config.scan.max_platforms
        ),
        favorites=app.config.favorite_platforms,
    )
    total = len(usernames) * max(1, len(providers))
    if animate and not quiet and not machine_output:
        try:
            play_scan_intro(
                usernames=usernames,
                provider_count=len(providers),
                no_color=bool(getattr(args, "no_color", False)),
            )
        except Exception:
            pass

    disable_progress = (
        bool(args.no_progress)
        or quiet
        or machine_output
        or (not console.is_terminal)
        or not app.config.output.show_progress
    )
    progress = Progress(
        SpinnerColumn(style="cyan"),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=None),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
        transient=False,
        disable=disable_progress,
    )

    task_id = None
    live_counts = {"found": 0, "not_found": 0, "unknown": 0, "error": 0, "invalid": 0}

    def on_progress(completed: int, total_count: int, result) -> None:
        nonlocal task_id
        if json_lines:
            try:
                import json

                line = {"type": "result", **result.to_dict()}
                print(json.dumps(line, ensure_ascii=False), flush=True)
            except Exception:
                pass
        if task_id is None:
            return
        status = getattr(getattr(result, "status", None), "value", "")
        name = getattr(result, "provider_name", "platform")
        if status in live_counts:
            live_counts[status] += 1
        marker = {
            "found": "[FOUND]",
            "not_found": "[----]",
            "unknown": "[????]",
            "error": "[ERR!]",
            "invalid": "[skip]",
        }.get(status, "[....]")
        desc = (
            f"Scanning {completed}/{total_count} "
            f"| found:{live_counts['found']} unknown:{live_counts['unknown']} err:{live_counts['error']} "
            f"| {marker} {name}"
        )
        progress.update(task_id, completed=completed, total=total_count, description=desc)

        # Live hit ticker (animated mode only, TTY-safe through Rich console).
        if animate and status == "found" and not quiet and not machine_output:
            try:
                url = getattr(result, "profile_url", None) or "-"
                console.print(f"  [bold green]+ hit[/bold green] {name}: {url}")
            except Exception:
                pass

    with progress:
        task_id = progress.add_task("Scanning platforms...", total=total)
        investigation, summary = app.scan(
            usernames,
            platforms=args.platform or None,
            categories=args.category or None,
            exclude_platforms=args.exclude_platform or None,
            exclude_categories=args.exclude_category or None,
            timeout=args.timeout,
            concurrency=args.concurrency,
            retries=args.retries,
            include_nsfw=args.include_nsfw,
            proxy=args.proxy,
            user_agent=args.user_agent,
            stealth=True if getattr(args, "stealth", False) else None,
            delay_ms=getattr(args, "delay_ms", None),
            jitter_ms=getattr(args, "jitter_ms", None),
            ghost=True if getattr(args, "ghost", False) else None,
            human_pacing=True if getattr(args, "human_pacing", False) else None,
            host_concurrency=getattr(args, "host_concurrency", None),
            host_block_limit=getattr(args, "host_block_limit", None),
            bypass_challenges=getattr(args, "bypass_challenges", None),
            challenge_solver=getattr(args, "challenge_solver", None),
            challenge_solver_url=getattr(args, "challenge_solver_url", None),
            challenge_timeout=getattr(args, "challenge_timeout", None),
            max_platforms=args.max_platforms,
            no_cache=args.no_cache,
            save_history=not args.no_history,
            case_id=getattr(args, "case_id", None),
            only_found=args.found_only,
            status=args.status,
            min_confidence=args.min_confidence,
            progress_callback=on_progress,
            enrich=bool(getattr(args, "enrich", False)),
            enrich_limit=int(getattr(args, "enrich_limit", 3) or 0),
            enrich_connectors=getattr(args, "enrich_connector", None),
        )
        progress.update(task_id, completed=total, total=total)
    app.last_investigation = investigation

    if as_json:
        import json

        payload = {"investigation": investigation.to_dict(), "summary": summary}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif json_lines:
        import json

        trailer = {
            "type": "summary",
            "investigation_id": investigation.id,
            "summary": summary,
        }
        print(json.dumps(trailer, ensure_ascii=False), flush=True)
    elif quiet:
        for scan in investigation.scans:
            for result in scan.results:
                if result.status.value == "found" and result.profile_url:
                    print(result.profile_url)
    else:
        if animate:
            try:
                play_completion_pulse(
                    found=int(summary.get("total_found", 0)),
                    total=int(summary.get("total_checks", 0)),
                    no_color=bool(getattr(args, "no_color", False)),
                )
            except Exception:
                pass
        render_scan_table(
            console,
            investigation,
            show_all=args.all,
            exploded=bool(getattr(args, "exploded", False)),
        )
        render_summary(console, investigation, summary)
        for item in investigation.options.get("enrichment") or []:
            suffix = " (cached)" if item.get("cached") else ""
            render_notice(
                console,
                f"Enriched {item['domain']}: {item['records']} record(s){suffix}",
            )
            for connector, error in (item.get("errors") or {}).items():
                console.print(f"  ! {connector}: {error}", markup=False)

    if args.export:
        fmt = _resolve_format(args.export, args.format, default=app.config.output.default_format)
        export_investigation = investigation
        if args.only_found_export and not args.found_only:
            from unforgotten.core.models import Investigation, MatchStatus, UsernameScan

            filtered_scans = []
            for scan in investigation.scans:
                filtered_scans.append(
                    UsernameScan(
                        username=scan.username,
                        results=[r for r in scan.results if r.status == MatchStatus.FOUND],
                    )
                )
            export_investigation = Investigation(
                id=investigation.id,
                usernames=list(investigation.usernames),
                started_at=investigation.started_at,
                finished_at=investigation.finished_at,
                duration_ms=investigation.duration_ms,
                scans=filtered_scans,
                requested_platforms=list(investigation.requested_platforms),
                requested_categories=list(investigation.requested_categories),
                options=dict(investigation.options),
            )
        out = ExportEngine().export(export_investigation, output=args.export, fmt=fmt)
        if not quiet and not machine_output:
            render_notice(console, f"Report exported: {out}")

    if getattr(args, "fail_on_found", False):
        total_found = summary.get("total_found", 0)
        if isinstance(total_found, int) and total_found > 0:
            return 3
    return 0


def _handle_platforms(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    if args.platforms_command == "list":
        providers = app.list_platforms(
            category=args.category,
            include_nsfw=bool(args.include_nsfw) or app.config.scan.include_nsfw,
            search=getattr(args, "search", None),
        )
        render_platforms_table(console, providers)
        console.print(f"Total: {len(providers)}")
        return 0
    if args.platforms_command == "search":
        query = args.query.strip()
        if not query:
            raise ValidationError("Search query cannot be empty.")
        providers = app.list_platforms(
            category=args.category,
            include_nsfw=bool(args.include_nsfw) or app.config.scan.include_nsfw,
            search=query,
        )
        if not providers:
            render_notice(console, f"No platforms matched '{query}'.")
            return 0
        render_platforms_table(console, providers)
        console.print(f"Total: {len(providers)}")
        return 0
    if args.platforms_command == "categories":
        categories = app.registry.categories()
        for category in categories:
            console.print(f"- {category}")
        console.print(f"Total: {len(categories)}")
        return 0
    if args.platforms_command == "info":
        needle = args.name.strip().lower()
        providers = app.registry.list(include_nsfw=True)
        match = None
        for provider in providers:
            meta = provider.metadata
            if meta.id.lower() == needle or meta.name.lower() == needle:
                match = meta
                break
        if match is None:
            raise ValidationError(f"Unknown platform: {args.name}")
        console.print(f"ID:       {match.id}")
        console.print(f"Name:     {match.name}")
        console.print(f"Category: {match.category}")
        console.print(f"Method:   {match.method.value}")
        console.print(f"Site:     {match.site_url}")
        console.print(f"Profile:  {match.profile_url_template}")
        if match.notes:
            console.print(f"Notes:    {match.notes}")
        return 0
    if args.platforms_command == "audit":
        from collections import Counter

        from unforgotten.core.models import MatchStatus

        results = app.audit_platforms(
            args.username,
            platforms=args.platform or None,
            categories=args.category or None,
            include_nsfw=bool(args.include_nsfw) or app.config.scan.include_nsfw,
            limit=args.limit,
            timeout=args.timeout,
            concurrency=args.concurrency,
            retries=args.retries,
        )
        statuses = ("found", "error", "unknown", "not_found")
        counts = Counter(result.status.value for result in results)
        ordered = sorted(
            results,
            key=lambda result: (
                result.status != MatchStatus.FOUND,
                result.status != MatchStatus.ERROR,
                result.provider_id,
            ),
        )
        if args.json_output:
            import json

            payload = {
                "username": args.username,
                "total": len(results),
                "counts": {status: counts.get(status, 0) for status in statuses},
                "results": [
                    {
                        "id": result.provider_id,
                        "name": result.provider_name,
                        "category": result.category,
                        "status": result.status.value,
                        "http_status": result.http_status,
                        "reason": result.reason,
                        "profile_url": result.profile_url,
                        "final_url": result.final_url,
                        "evidence": result.evidence,
                        "elapsed_ms": result.elapsed_ms,
                        "error": result.error,
                    }
                    for result in ordered
                ],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            console.print(
                f"Audited {len(results)} platforms with nonexistent username '{args.username}'."
            )
            for status in statuses:
                console.print(f"  {status}: {counts.get(status, 0)}")
            flagged = [
                result
                for result in ordered
                if result.status in (MatchStatus.FOUND, MatchStatus.ERROR)
            ]
            for result in flagged:
                console.print(
                    f"  ! {result.provider_id}: {result.status.value} "
                    f"(HTTP {result.http_status}) {result.reason}"
                )
        if args.fail_on_found and counts.get("found", 0) > 0:
            return 3
        return 0
    raise ValidationError("Unknown platforms command.")


def _investigation_from_record(record: dict) -> Investigation:
    from unforgotten.core.models import (
        Confidence,
        Investigation,
        MatchStatus,
        QueryMethod,
        ScanResult,
        UsernameScan,
    )

    investigation = Investigation(
        id=record["id"],
        usernames=record.get("usernames", []),
        started_at=record["started_at"],
        finished_at=record.get("finished_at"),
        duration_ms=record.get("duration_ms"),
        options=record.get("options", {}),
    )
    for scan in record.get("scans", []):
        results = []
        for item in scan.get("results", []):
            results.append(
                ScanResult(
                    username=item["username"],
                    provider_id=item["provider_id"],
                    provider_name=item["provider_name"],
                    category=item["category"],
                    site_url=item["site_url"],
                    profile_url=item.get("profile_url"),
                    status=MatchStatus(item["status"]),
                    confidence=Confidence(item["confidence"]),
                    reason=item.get("reason", ""),
                    evidence=item.get("evidence", ""),
                    method=QueryMethod(item["method"]),
                    http_status=item.get("http_status"),
                    elapsed_ms=item.get("elapsed_ms"),
                    checked_at=item.get("checked_at", investigation.started_at),
                    from_cache=bool(item.get("from_cache", False)),
                    error=item.get("error"),
                    final_url=item.get("final_url"),
                )
            )
        investigation.scans.append(UsernameScan(username=scan["username"], results=results))
    return investigation


def _handle_history(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    if getattr(args, "history_command", None) == "clear":
        if not args.yes:
            raise ValidationError("Refusing to clear history without --yes.")
        removed = app.history.clear()
        render_notice(console, f"History cleared ({removed} investigations).")
        return 0
    if getattr(args, "history_command", None) == "diff":
        for label, investigation_id in (("old", args.old_id), ("new", args.new_id)):
            if app.history.get(investigation_id) is None:
                raise ValidationError(f"Investigation not found ({label}): {investigation_id}")
        diff = app.history.diff(args.old_id, args.new_id)
        if diff is None:
            raise ValidationError("Could not compare the requested investigations.")
        if getattr(args, "json", False):
            import json

            print(json.dumps(diff, ensure_ascii=False, indent=2))
        else:
            render_history_diff(console, diff)
        return 0
    if args.show:
        record = app.history.get(args.show)
        if record is None:
            raise ValidationError(f"Investigation not found: {args.show}")
        investigation = _investigation_from_record(record)
        from unforgotten.intelligence.analysis import summarize_investigation

        render_scan_table(console, investigation, show_all=True)
        render_summary(console, investigation, summarize_investigation(investigation))
        return 0

    items = app.history.list(limit=args.limit)
    if not items:
        render_notice(console, "No investigations found yet.")
        return 0
    render_history_table(console, items)
    return 0


def _handle_report(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    if args.report_command == "pack":
        import json

        from unforgotten.core.graph import EntityType, entity_id
        from unforgotten.export.report_pack import build_report_pack

        record = (
            app.history.get(args.investigation_id)
            if getattr(args, "investigation_id", None)
            else app.history.latest()
        )
        if record is None:
            raise ValidationError("No investigation found to pack.")
        investigation = _investigation_from_record(record)
        root_id = None
        username = getattr(args, "username", None)
        if username:
            root_id = entity_id(EntityType.USERNAME, username)
            if app.graph.get_entity(root_id) is None:
                raise ValidationError(f"Graph entity not found for username: {username}")
        case_id = getattr(args, "case_id", None)
        if case_id:
            root_id = case_id
            if app.graph.get_entity(root_id) is None:
                raise ValidationError(f"Graph case not found: {case_id}")
        include_graph = bool(getattr(args, "graph", False)) or root_id is not None
        out = build_report_pack(
            investigation,
            output=args.output,
            formats=getattr(args, "formats", None),
            graph=app.graph if include_graph else None,
            root_id=root_id,
            depth=max(0, min(int(getattr(args, "depth", 2) or 2), 4)),
            limit=max(1, int(getattr(args, "limit", 5000) or 5000)),
        )
        if getattr(args, "json", False):
            print(json.dumps({"output": str(out)}, ensure_ascii=False, indent=2))
            return 0
        render_notice(console, f"Report pack created: {out}")
        return 0

    if args.report_command == "verify":
        import json

        from unforgotten.export.report_pack import verify_report_pack

        result = verify_report_pack(args.path)
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["ok"] else 1
        if result["ok"]:
            render_notice(
                console,
                f"Report pack OK: {result['path']} ({result['files']} files verified)",
            )
            return 0
        render_notice(
            console,
            f"Report pack FAILED: {result['path']} ({len(result['mismatches'])} mismatches)",
        )
        for item in result["mismatches"]:
            console.print(f"  - {item}")
        return 1

    if args.report_command != "export":
        raise ValidationError("Unknown report command.")
    record = (
        app.history.get(args.investigation_id) if args.investigation_id else app.history.latest()
    )
    if record is None:
        raise ValidationError("No investigation found to export.")
    investigation = _investigation_from_record(record)

    fmt = _resolve_format(args.output, args.format, default=app.config.output.default_format)
    out = ExportEngine().export(investigation, output=args.output, fmt=fmt)
    render_notice(console, f"Report exported: {out}")
    return 0


def _handle_config(args: argparse.Namespace, console) -> int:
    if args.config_command == "path":
        console.print(str(get_paths().config_file))
        return 0
    if args.config_command == "init":
        path = ensure_config_exists()
        render_notice(console, f"Config ready: {path}")
        return 0
    if args.config_command == "show":
        cfg = load_config()
        import yaml

        console.print(
            yaml.safe_dump(config_to_dict(cfg), sort_keys=False, allow_unicode=True).rstrip()
        )
        return 0
    raise ValidationError("Unknown config command.")


def _handle_cache(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    if args.cache_command == "path":
        console.print(str(get_paths().cache_db))
        return 0
    if args.cache_command == "stats":
        stats = app.cache.stats()
        console.print(f"Path:    {get_paths().cache_db}")
        console.print(f"Entries: {stats['total']}")
        console.print(f"Valid:   {stats['valid']}")
        console.print(f"Expired: {stats['expired']}")
        return 0
    if args.cache_command == "clear":
        removed = app.cache.clear()
        render_notice(console, f"Cache cleared ({removed} entries).")
        return 0
    raise ValidationError("Unknown cache command.")


def _handle_graph(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    import json

    from rich.table import Table

    from unforgotten.config.paths import get_paths as _get_paths
    from unforgotten.core.graph import EntityType, entity_id

    if args.graph_command == "path":
        console.print(str(_get_paths().graph_db))
        return 0

    if args.graph_command == "stats":
        entities = app.graph.list_entities(limit=100000)
        edges = app.graph.list_edges(limit=100000)
        evidence = app.graph.list_evidence(limit=100000)
        by_type: dict[str, int] = {}
        for entity in entities:
            key = entity.type.value
            by_type[key] = by_type.get(key, 0) + 1
        payload = {
            "path": str(_get_paths().graph_db),
            "nodes": len(entities),
            "edges": len(edges),
            "evidence": len(evidence),
            "by_type": dict(sorted(by_type.items())),
        }
        if getattr(args, "json", False):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        console.print(f"Path:     {payload['path']}")
        console.print(f"Nodes:    {payload['nodes']}")
        console.print(f"Edges:    {payload['edges']}")
        console.print(f"Evidence: {payload['evidence']}")
        if by_type:
            console.print("By type:")
            for key in sorted(by_type):
                console.print(f"  - {key}: {by_type[key]}")
        return 0

    if args.graph_command == "entities":
        etype = None
        raw_type = getattr(args, "entity_type", None)
        if raw_type:
            try:
                etype = EntityType(raw_type.strip().lower())
            except ValueError as exc:
                valid = ", ".join(t.value for t in EntityType)
                raise ValidationError(f"Unknown entity type '{raw_type}'. Valid: {valid}") from exc
        items = app.graph.list_entities(
            entity_type=etype,
            search=getattr(args, "search", None),
            limit=max(1, int(args.limit)),
        )
        if getattr(args, "json", False):
            print(json.dumps([item.to_dict() for item in items], ensure_ascii=False, indent=2))
            return 0
        if not items:
            render_notice(console, "No graph entities found.")
            return 0
        table = Table(title="Graph entities", show_lines=False)
        table.add_column("Type", style="cyan")
        table.add_column("Label")
        table.add_column("Value")
        table.add_column("ID", style="dim")
        table.add_column("Last seen", style="dim")
        for item in items:
            table.add_row(item.type.value, item.label, item.value, item.id, item.last_seen)
        console.print(table)
        console.print(f"Total: {len(items)}")
        return 0

    if args.graph_command == "subgraph":
        root_id = args.entity_id
        username = getattr(args, "username", None)
        case_id = getattr(args, "case_id", None)
        if username:
            root_id = entity_id(EntityType.USERNAME, username)
        if case_id:
            root_id = case_id
        if not root_id:
            raise ValidationError("Provide entity_id, --username, or --case.")
        entity = app.graph.get_entity(root_id)
        if entity is None:
            hint = f" (username={username})" if username else ""
            hint = f" (case={case_id})" if case_id else hint
            raise ValidationError(f"Graph entity not found: {root_id}{hint}")
        data = app.graph.subgraph(
            root_id,
            depth=max(0, min(int(args.depth), 4)),
            limit=max(1, int(args.limit)),
        )
        payload = json.dumps(data, ensure_ascii=False, indent=2)
        out = getattr(args, "output", None)
        if out:
            out_path = Path(out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(payload, encoding="utf-8")
            render_notice(console, f"Subgraph exported: {out_path}")
        else:
            print(payload)
        return 0

    if args.graph_command == "export":
        from unforgotten.export.graph_export import export_graph_graphml, export_graph_json

        root_id = getattr(args, "entity_id", None)
        username = getattr(args, "username", None)
        case_id = getattr(args, "case_id", None)
        if username:
            root_id = entity_id(EntityType.USERNAME, username)
        if case_id:
            root_id = case_id
        if root_id and app.graph.get_entity(root_id) is None:
            hint = f" (username={username})" if username else ""
            hint = f" (case={case_id})" if case_id else hint
            raise ValidationError(f"Graph entity not found: {root_id}{hint}")

        out_path = Path(args.output)
        fmt = (getattr(args, "format", None) or out_path.suffix.lstrip(".") or "json").lower()
        if fmt not in {"json", "graphml"}:
            raise ValidationError("Graph export format must be json or graphml.")
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if fmt == "json":
            data = export_graph_json(
                store=app.graph,
                root_id=root_id,
                depth=max(0, min(int(args.depth), 4)),
                limit=max(1, int(args.limit)),
            )
            out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            xml = export_graph_graphml(
                store=app.graph,
                root_id=root_id,
                depth=max(0, min(int(args.depth), 4)),
                limit=max(1, int(args.limit)),
            )
            out_path.write_text(xml, encoding="utf-8")
        render_notice(console, f"Graph exported: {out_path}")
        return 0

    if args.graph_command == "import":
        from unforgotten.export.graph_import import import_graph_file

        dry_run = bool(getattr(args, "dry_run", False))
        counts = import_graph_file(
            args.path,
            fmt=getattr(args, "format", None),
            store=app.graph,
            dry_run=dry_run,
        )
        payload = {"path": str(args.path), "dry_run": dry_run, **counts}
        if getattr(args, "json", False):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        prefix = "Graph import validated" if dry_run else "Graph imported"
        render_notice(
            console,
            f"{prefix}: nodes={counts['nodes']}, edges={counts['edges']}, "
            f"evidence={counts['evidence']}, skipped={counts['skipped']}",
        )
        return 0

    if args.graph_command == "build-from-history":
        records = app.history.all_investigations()
        limit = max(0, int(getattr(args, "limit", 0) or 0))
        if limit:
            records = records[-limit:]
        projected = 0
        counts = {"entities": 0, "edges": 0, "evidence": 0}
        for record in records:
            investigation = _investigation_from_record(record)
            delta = app.graph_projection.project_investigation(investigation)
            projected += 1
            for key in counts:
                counts[key] += int(delta.get(key, 0))
        render_notice(
            console,
            f"Projected {projected} investigations into graph "
            f"(+{counts['entities']} entities, +{counts['edges']} edges, +{counts['evidence']} evidence).",
        )
        return 0

    if args.graph_command == "clear":
        if not getattr(args, "yes", False):
            raise ValidationError("Refusing to clear graph without --yes.")
        deleted = app.graph.clear()
        render_notice(
            console,
            f"Graph cleared (nodes={deleted.get('nodes', 0)}, edges={deleted.get('edges', 0)}, evidence={deleted.get('evidence', 0)}).",
        )
        return 0

    if args.graph_command == "transforms":
        from unforgotten.core.transform_registry import TransformRegistry

        specs = TransformRegistry().specs()
        needle = (getattr(args, "search", None) or "").strip().lower()
        if needle:
            specs = [
                s
                for s in specs
                if needle in s.id.lower()
                or needle in s.name.lower()
                or needle in s.provider_id.lower()
                or needle in s.category.lower()
            ]
        specs = specs[: max(1, int(getattr(args, "limit", 200) or 200))]
        if not specs:
            render_notice(console, "No transforms matched.")
            return 0
        table = Table(title="Graph transforms", show_lines=False)
        table.add_column("Transform", style="cyan")
        table.add_column("Input")
        table.add_column("Output")
        table.add_column("Category", style="dim")
        table.add_column("Provider", style="dim")
        for spec in specs:
            table.add_row(
                spec.id,
                ",".join(spec.input_types),
                ",".join(spec.output_types),
                spec.category,
                spec.provider_id,
            )
        console.print(table)
        console.print(f"Total: {len(specs)}")
        return 0

    if args.graph_command == "pivot":
        from unforgotten.core.transform_registry import TransformRegistry

        transform = TransformRegistry().get(args.transform)
        investigation, summary = app.scan(
            [args.username],
            platforms=[transform.provider.metadata.id],
            save_history=not bool(getattr(args, "no_history", False)),
            case_id=getattr(args, "case_id", None),
        )
        if getattr(args, "json", False):
            payload = {
                "transform": transform.id,
                "username": args.username,
                "investigation": investigation.to_dict(),
                "summary": summary,
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        render_scan_table(console, investigation, show_all=True)
        render_summary(console, investigation, summary)
        render_notice(console, f"Pivot complete: {transform.id} -> graph updated")
        return 0

    if args.graph_command == "local-pivot":
        from unforgotten.core.graph import Entity
        from unforgotten.core.transform import TransformContext
        from unforgotten.core.transform_registry import TransformRegistry

        transform = TransformRegistry().get(args.transform)
        if not hasattr(transform, "run_local"):
            raise ValidationError(f"Transform is not a local transform: {args.transform}")

        case_id = getattr(args, "case_id", None)
        case = None
        if case_id:
            case = app.graph.get_case(case_id)
            if case is None:
                raise ValidationError(f"Unknown case id: {case_id}")

        sources: list[Entity] = []
        if getattr(args, "all_matching", False):
            for etype in transform.input_types:
                sources.extend(
                    app.graph.list_entities(entity_type=etype, limit=max(1, int(args.limit)))
                )
            # de-dupe by id
            seen: set[str] = set()
            uniq: list[Entity] = []
            for entity in sources:
                if entity.id in seen:
                    continue
                seen.add(entity.id)
                uniq.append(entity)
            sources = [e for e in uniq if transform.supports(e)]
        else:
            if not args.entity_id:
                raise ValidationError("Provide entity_id or use --all-matching.")
            source = app.graph.get_entity(args.entity_id)
            if source is None:
                raise ValidationError(f"Graph entity not found: {args.entity_id}")
            if not transform.supports(source):
                raise ValidationError(
                    f"Transform {transform.id} does not support entity type {source.type.value}."
                )
            sources = [source]

        total = {"sources": 0, "entities": 0, "edges": 0, "evidence": 0}
        new_entities: list[Entity] = []
        for source in sources:
            result = transform.run_local(source, TransformContext(case_id=case_id))
            total["sources"] += 1
            for entity in result.entities:
                app.graph.upsert_entity(entity)
                new_entities.append(entity)
            for edge in result.edges:
                app.graph.upsert_edge(edge)
            for ev in result.evidence:
                app.graph.add_evidence(ev)
            total["entities"] += len(result.entities)
            total["edges"] += len(result.edges)
            total["evidence"] += len(result.evidence)

            if case is not None:
                from unforgotten.core.graph import Confidence, Edge, EdgeType

                for entity in result.entities:
                    app.graph.upsert_edge(
                        Edge.create(
                            entity.id,
                            case.id,
                            EdgeType.PART_OF_CASE,
                            label="part of case",
                            confidence=Confidence.HIGH,
                            properties={"case_id": case.id},
                        )
                    )
                    total["edges"] += 1

        payload = {
            "transform": transform.id,
            "totals": total,
            "entities": [e.to_dict() for e in new_entities[:200]],
        }
        if getattr(args, "json", False):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            render_notice(
                console,
                f"Local pivot complete: {transform.id} (sources={total['sources']}, +{total['entities']} entities, +{total['edges']} edges)",
            )
            if new_entities:
                table = Table(title="New entities", show_lines=False)
                table.add_column("Type", style="cyan")
                table.add_column("Label")
                table.add_column("Value")
                table.add_column("ID", style="dim")
                for entity in new_entities[:50]:
                    table.add_row(entity.type.value, entity.label, entity.value, entity.id)
                console.print(table)
        return 0

    if args.graph_command == "run":
        from unforgotten.core.transform import TransformContext
        from unforgotten.core.transform_registry import TransformRegistry

        entity = app.graph.get_entity(args.entity_id)
        if entity is None:
            raise ValidationError(f"Graph entity not found: {args.entity_id}")
        transform = TransformRegistry().get(args.transform)

        if hasattr(transform, "run_local"):
            if not transform.supports(entity):
                raise ValidationError(
                    f"Transform {transform.id} does not support entity type {entity.type.value}."
                )
            result = transform.run_local(
                entity, TransformContext(case_id=getattr(args, "case_id", None))
            )
            for item in result.entities:
                app.graph.upsert_entity(item)
            for edge in result.edges:
                app.graph.upsert_edge(edge)
            for ev in result.evidence:
                app.graph.add_evidence(ev)
            case_id = getattr(args, "case_id", None)
            if case_id:
                case = app.graph.get_case(case_id)
                if case is None:
                    raise ValidationError(f"Unknown case id: {case_id}")
                from unforgotten.core.graph import Confidence, Edge

                for item in result.entities:
                    app.graph.upsert_edge(
                        Edge.create(
                            item.id,
                            case.id,
                            EdgeType.PART_OF_CASE,
                            label="part of case",
                            confidence=Confidence.HIGH,
                            properties={"case_id": case.id},
                        )
                    )
            payload = {
                "transform": transform.id,
                "source": entity.to_dict(),
                "result": result.to_dict(),
            }
            if getattr(args, "json", False):
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                render_notice(
                    console,
                    f"Transform complete: {transform.id} (+{len(result.entities)} entities, +{len(result.edges)} edges)",
                )
            return 0

        # Provider transform: only username -> profile pivots supported right now.
        if entity.type != EntityType.USERNAME:
            raise ValidationError("Provider transforms currently support username entities only.")
        investigation, summary = app.scan(
            [entity.value],
            platforms=[transform.provider.metadata.id],
            save_history=not bool(getattr(args, "no_history", False)),
            case_id=getattr(args, "case_id", None),
        )
        payload = {
            "transform": transform.id,
            "source": entity.to_dict(),
            "investigation": investigation.to_dict(),
            "summary": summary,
        }
        if getattr(args, "json", False):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            render_scan_table(console, investigation, show_all=True)
            render_summary(console, investigation, summary)
            render_notice(console, f"Transform complete: {transform.id} -> graph updated")
        return 0

    if args.graph_command == "correlate":
        from unforgotten.intelligence.correlation import correlate_graph

        username = getattr(args, "username", None)
        rows = correlate_graph(
            app.graph,
            username=username,
            limit=max(1, int(getattr(args, "limit", 50) or 50)),
        )
        if username and not rows:
            raise ValidationError(f"Username entity not found in graph: {username}")
        min_score = int(getattr(args, "min_score", 0) or 0)
        rows = [row for row in rows if int(row["score"]) >= min_score]
        if getattr(args, "json", False):
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        if not rows:
            render_notice(console, "No username correlation scores found.")
            return 0
        table = Table(title="Cross-platform correlation", show_lines=False)
        table.add_column("Score", style="cyan", justify="right")
        table.add_column("Level")
        table.add_column("Username")
        table.add_column("Profiles", justify="right")
        table.add_column("Providers", justify="right")
        table.add_column("Categories")
        table.add_column("Domains", style="dim")
        for row in rows:
            table.add_row(
                str(row["score"]),
                str(row["level"]),
                str(row["username"]),
                str(row["profiles"]),
                str(row["providers"]),
                ", ".join(row["categories"]) or "-",
                ", ".join(row["domains"]) or "-",
            )
        console.print(table)
        console.print(f"Total: {len(rows)}")
        return 0

    if args.graph_command == "pathfind":

        def _resolve_endpoint(value: str):
            entity = app.graph.find_entity(value)
            if entity is None:
                raise ValidationError(
                    f"Graph entity not found: {value} (use an entity id, username, or value)."
                )
            return entity

        source = _resolve_endpoint(args.source)
        target = _resolve_endpoint(args.target)
        result = app.graph.shortest_path(
            source.id,
            target.id,
            max_depth=int(args.max_depth),
            directed=bool(args.directed),
        )
        if result is None:
            raise ValidationError("Path endpoints could not be resolved.")
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["found"] else 1
        if not result["found"]:
            render_notice(
                console,
                f"No path found within {result['max_depth']} hop(s); explored {result['explored']} node(s).",
            )
            return 1
        nodes_by_id = {node["id"]: node for node in result["nodes"]}
        edges = result["edges"]
        table = Table(
            title=f"Shortest path ({result['hops']} hop{'s' if result['hops'] != 1 else ''})",
            show_lines=False,
        )
        table.add_column("Step", justify="right")
        table.add_column("Node")
        table.add_column("Type")
        table.add_column("Via edge")
        table.add_column("Node id", style="dim")
        for index, node_id in enumerate([node["id"] for node in result["nodes"]]):
            node = nodes_by_id[node_id]
            via = edges[index - 1]["type"] if index > 0 else "-"
            table.add_row(
                str(index),
                str(node.get("label") or node.get("value") or node_id),
                str(node.get("type") or ""),
                str(via),
                node_id,
            )
        console.print(table)
        console.print(
            f"Path: {source.label or source.value} -> {target.label or target.value} "
            f"({result['hops']} hop(s))",
            markup=False,
        )
        return 0

    if args.graph_command == "merge":

        def _resolve_merge(value: str):
            entity = app.graph.find_entity(value)
            if entity is None:
                raise ValidationError(f"Graph entity not found: {value}")
            return entity

        primary = _resolve_merge(args.primary)
        duplicate = _resolve_merge(args.duplicate)
        if primary.id == duplicate.id:
            raise ValidationError("Primary and duplicate resolve to the same entity.")
        try:
            result = app.graph.merge_entities(primary.id, duplicate.id)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        console.print(
            f"Merged {result['merged_id']} into {result['primary']['id']}: "
            f"{result['edges_moved']} edge(s) moved, {result['edges_dropped']} dropped, "
            f"{result['evidence_moved']} evidence item(s) moved."
        )
        return 0

    if args.graph_command == "timeline":
        subject_id = None
        username = getattr(args, "username", None)
        if username:
            subject = app.graph.find_entity(username)
            if subject is None:
                raise ValidationError(f"Graph entity not found: {username}")
            subject_id = subject.id
        case_id = getattr(args, "case_id", None)
        if case_id and app.graph.get_case(case_id) is None:
            raise ValidationError(f"Graph case not found: {case_id}")
        result = app.graph.timeline(
            subject_id=subject_id,
            case_id=case_id,
            kind=getattr(args, "kind", None),
            since=getattr(args, "since", None),
            until=getattr(args, "until", None),
            limit=max(1, int(getattr(args, "limit", 50) or 50)),
        )
        result["username"] = username
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        items = result["items"]
        if not items:
            render_notice(console, "No evidence timeline entries found.")
            return 0
        table = Table(
            title=f"Evidence timeline ({result['returned']} of {result['total']})",
            show_lines=False,
        )
        table.add_column("When", style="dim")
        table.add_column("Subject")
        table.add_column("Kind")
        table.add_column("Summary")
        table.add_column("Source", style="dim")
        for item in items:
            subject_label = item.get("subject_label") or item.get("subject_id") or ""
            subject_type = item.get("subject_type") or ""
            subject_text = (
                f"{subject_label} ({subject_type})" if subject_type else str(subject_label)
            )
            table.add_row(
                str(item.get("observed_at", ""))[:19].replace("T", " "),
                subject_text,
                str(item.get("kind", "")),
                str(item.get("summary", "")),
                str(item.get("source", "")),
            )
        console.print(table)
        return 0

    if args.graph_command == "search":
        entity_type = getattr(args, "search_type", None)
        if entity_type:
            try:
                entity_type = EntityType(entity_type).value
            except ValueError as exc:
                raise ValidationError(f"Unknown entity type: {entity_type}") from exc
        case_id = getattr(args, "case_id", None)
        resolved_case = None
        if case_id:
            case = app.graph.get_case(case_id)
            if case is None:
                found = app.graph.find_entity(case_id)
                if found is not None and found.type == EntityType.CASE:
                    case = found
            if case is None:
                raise ValidationError(f"Graph case not found: {case_id}")
            resolved_case = case.id
        try:
            result = app.graph.search(
                args.query,
                entity_type=entity_type,
                case_id=resolved_case,
                limit=max(1, int(getattr(args, "limit", 50) or 50)),
            )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if getattr(args, "json", False):
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        counts = result["counts"]
        console.print(
            f"Search '{result['query']}': {counts['entities']} entity(ies), "
            f"{counts['evidence']} evidence item(s), {counts['edges']} edge(s)."
        )
        if result["entities"]:
            table = Table(title="Entities")
            table.add_column("type", style="cyan")
            table.add_column("label")
            table.add_column("value")
            table.add_column("id", style="dim")
            for entity in result["entities"]:
                table.add_row(entity["type"], entity["label"], entity["value"], entity["id"])
            console.print(table)
        if result["evidence"]:
            table = Table(title="Evidence")
            table.add_column("when", style="dim")
            table.add_column("subject")
            table.add_column("kind")
            table.add_column("summary")
            table.add_column("source", style="dim")
            for item in result["evidence"]:
                subject = item.get("subject_label") or item.get("subject_id") or ""
                table.add_row(
                    str(item.get("observed_at", ""))[:19].replace("T", " "),
                    subject,
                    str(item.get("kind", "")),
                    str(item.get("summary", "")),
                    str(item.get("source", "")),
                )
            console.print(table)
        if result["edges"]:
            table = Table(title="Edges")
            table.add_column("source")
            table.add_column("type", style="cyan")
            table.add_column("target")
            table.add_column("confidence")
            for edge in result["edges"]:
                table.add_row(
                    edge.get("source_label") or edge["source_id"],
                    edge["type"],
                    edge.get("target_label") or edge["target_id"],
                    edge.get("confidence", ""),
                )
            console.print(table)
        if not any(counts.values()):
            render_notice(console, "No search matches.")
        return 0

    if args.graph_command == "add-evidence":
        from unforgotten.core.graph import Confidence, Evidence

        subject = app.graph.find_entity(args.subject) or app.graph.get_entity(args.subject)
        if subject is None:
            raise ValidationError(f"Graph subject not found: {args.subject}")
        text = " ".join(str(args.summary or "").split())
        if not text:
            raise ValidationError("summary is required")
        try:
            confidence = (
                Confidence(str(args.confidence).lower()) if args.confidence else Confidence.MEDIUM
            )
        except ValueError as exc:
            raise ValidationError(f"Unknown confidence: {args.confidence}") from exc
        record = Evidence.create(
            subject.id,
            kind=str(args.kind or "").strip() or "note",
            summary=text,
            source=str(args.source or "").strip() or "analyst",
            observed_at=args.observed_at or None,
            confidence=confidence,
            raw_ref=args.raw_ref or None,
        )
        saved = app.graph.add_evidence(record).to_dict()
        if getattr(args, "json", False):
            print(json.dumps(saved, ensure_ascii=False, indent=2))
            return 0
        console.print(
            f"Evidence added to {subject.label} ({subject.id}): "
            f"{saved['kind']} - {saved['summary']}"
        )
        return 0

    if args.graph_command in {"edit-evidence", "delete-evidence"}:
        from unforgotten.core.graph import Confidence

        target_id = str(args.evidence_id or "").strip()
        existing = app.graph.get_evidence(target_id) if target_id else None
        if existing is None:
            raise ValidationError(f"Evidence not found: {args.evidence_id}")
        if args.graph_command == "delete-evidence":
            deleted = app.graph.delete_evidence(target_id)
            if getattr(args, "json", False):
                print(
                    json.dumps(
                        {"ok": True, "id": target_id, "deleted": deleted},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            console.print(f"Evidence deleted: {target_id} ({existing.kind} - {existing.summary})")
            return 0
        try:
            confidence = Confidence(str(args.confidence).lower()) if args.confidence else None
        except ValueError as exc:
            raise ValidationError(f"Unknown confidence: {args.confidence}") from exc
        try:
            updated = app.graph.update_evidence(
                target_id,
                kind=args.kind,
                summary=args.summary,
                source=args.source,
                observed_at=args.observed_at,
                confidence=confidence,
                raw_ref=args.raw_ref,
            )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        payload = updated.to_dict()
        if getattr(args, "json", False):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        note = f" (id changed from {target_id})" if updated.id != target_id else ""
        console.print(f"Evidence updated: {updated.id}{note} - {updated.kind}: {updated.summary}")
        return 0

    if args.graph_command == "case-summary":
        target = args.case
        case = app.graph.get_case(target)
        if case is None:
            found = app.graph.find_entity(target)
            if found is not None and found.type == EntityType.CASE:
                case = found
        if case is None:
            raise ValidationError(f"Graph case not found: {target}")
        summary = app.graph.case_metrics(case.id)
        if getattr(args, "json", False):
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0
        console.print(
            f"Case {summary['label']} ({summary['case_id']}): "
            f"{summary['member_count']} member(s), {summary['edge_count']} edge(s), "
            f"{summary['evidence_count']} evidence item(s)."
        )
        if summary["description"]:
            console.print(summary["description"])
        if summary["first_observed"] or summary["last_observed"]:
            console.print(
                f"Observed: {summary['first_observed'] or '?'} -> {summary['last_observed'] or '?'}"
            )
        if summary["member_types"]:
            table = Table(title="Members by type")
            table.add_column("type", style="cyan")
            table.add_column("count", justify="right")
            for key, count in summary["member_types"].items():
                table.add_row(key, str(count))
            console.print(table)
        if summary["evidence_kinds"]:
            table = Table(title="Evidence by kind")
            table.add_column("kind", style="cyan")
            table.add_column("count", justify="right")
            for key, count in summary["evidence_kinds"].items():
                table.add_row(key, str(count))
            console.print(table)
        if summary["top_members"]:
            table = Table(title="Top members")
            table.add_column("type", style="cyan")
            table.add_column("label")
            table.add_column("edges", justify="right")
            table.add_column("evidence", justify="right")
            for member in summary["top_members"]:
                table.add_row(
                    member["type"],
                    member["label"] or member["value"],
                    str(member["edges"]),
                    str(member["evidence"]),
                )
            console.print(table)
        return 0

    if args.graph_command == "case-pack":
        from unforgotten.export.case_pack import write_case_pack, write_rotated_case_pack

        target = args.case
        case = app.graph.get_case(target)
        if case is None:
            found = app.graph.find_entity(target)
            if found is not None and found.type == EntityType.CASE:
                case = found
        if case is None:
            raise ValidationError(f"Graph case not found: {target}")
        pruned: list = []
        if getattr(args, "output_dir", None):
            out, manifest, pruned = write_rotated_case_pack(
                app.graph,
                case.id,
                directory=args.output_dir,
                keep=getattr(args, "keep", 10),
                formats=getattr(args, "formats", "html,md"),
                depth=getattr(args, "depth", 4),
                limit=getattr(args, "limit", 5000),
            )
        else:
            try:
                out, manifest = write_case_pack(
                    app.graph,
                    case.id,
                    output=args.output,
                    formats=getattr(args, "formats", "html,md"),
                    depth=getattr(args, "depth", 4),
                    limit=getattr(args, "limit", 5000),
                )
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
        if getattr(args, "json", False):
            payload = {"path": str(out), **manifest}
            if getattr(args, "output_dir", None):
                payload["keep"] = getattr(args, "keep", 10)
                payload["pruned"] = [str(path) for path in pruned]
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        console.print(
            f"Case pack created: {out} "
            f"({manifest['member_count']} member(s), {manifest['edge_count']} edge(s), "
            f"{manifest['evidence_count']} evidence item(s), "
            f"{len(manifest['files'])} file(s) + manifest)"
        )
        if pruned:
            render_notice(
                console,
                f"Pruned {len(pruned)} old case pack(s) for {manifest['case_label']}.",
            )
        return 0

    if args.graph_command == "enrich":
        from unforgotten.intelligence.enrichment import enrich_domain, project_enrichment

        report = enrich_domain(
            args.domain,
            connectors=args.connector,
            timeout=float(args.timeout),
            whois_server=str(args.whois_server),
        )
        graph_counts = None
        if not getattr(args, "no_graph", False):
            graph_counts = project_enrichment(
                app.graph, report, case_id=getattr(args, "case_id", None)
            )
        if getattr(args, "json", False):
            payload = {**report, "graph": graph_counts}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        if not report["records"] and not report["errors"]:
            render_notice(console, f"No enrichment records found for {report['domain']}.")
            return 0
        if report["records"]:
            table = Table(title=f"Domain enrichment: {report['domain']}", show_lines=False)
            table.add_column("Source", style="cyan")
            table.add_column("Type")
            table.add_column("Value")
            for record in report["records"]:
                table.add_row(record["source"], record["type"], record["value"])
            console.print(table)
        for connector, error in (report.get("errors") or {}).items():
            console.print(f"! {connector}: {error}", markup=False)
        summary = f"Enriched {report['domain']}: {len(report['records'])} record(s)"
        if graph_counts is not None:
            summary += (
                f" -> graph updated (entities={graph_counts['entities']}, "
                f"edges={graph_counts['edges']}, evidence={graph_counts['evidence']})"
            )
        render_notice(console, summary)
        return 0 if not report["errors"] or report["records"] else 1

    if args.graph_command == "serve":
        from unforgotten.api.server import serve_graph_api

        server = serve_graph_api(host=args.host, port=args.port, store=app.graph)
        render_notice(
            console,
            f"Graph API serving on http://{args.host}:{args.port} (Ctrl+C to stop)",
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0

    if args.graph_command == "evidence":
        subject_id = getattr(args, "subject", None)
        username = getattr(args, "username", None)
        if username:
            subject_id = entity_id(EntityType.USERNAME, username)
        items = app.graph.list_evidence(subject_id=subject_id, limit=max(1, int(args.limit)))
        if not items:
            render_notice(console, "No evidence found.")
            return 0
        table = Table(title="Graph evidence", show_lines=False)
        table.add_column("Observed", style="dim")
        table.add_column("Confidence")
        table.add_column("Kind", style="cyan")
        table.add_column("Source", style="dim")
        table.add_column("Summary")
        table.add_column("Subject", style="dim")
        for item in items:
            table.add_row(
                item.observed_at,
                item.confidence.value,
                item.kind,
                item.source,
                item.summary,
                item.subject_id,
            )
        console.print(table)
        console.print(f"Total: {len(items)}")
        return 0

    if args.graph_command == "case":
        case_cmd = args.graph_case_command
        if case_cmd == "create":
            name = (args.name or "").strip()
            if not name:
                raise ValidationError("Case name cannot be empty.")
            case = app.graph.create_case(name, description=getattr(args, "description", ""))
            console.print(f"Case created: {case.id}")
            console.print(f"Name: {case.label}")
            if case.properties.get("description"):
                console.print(f"Description: {case.properties['description']}")
            return 0
        if case_cmd == "list":
            cases = app.graph.list_cases(limit=max(1, int(args.limit)))
            if getattr(args, "json", False):
                payload = []
                for case in cases:
                    item = case.to_dict()
                    item["member_count"] = app.graph.case_member_count(case.id)
                    payload.append(item)
                print(json.dumps(payload, ensure_ascii=False, indent=2))
                return 0
            if not cases:
                render_notice(console, "No cases found.")
                return 0
            table = Table(title="Graph cases", show_lines=False)
            table.add_column("ID", style="cyan")
            table.add_column("Name")
            table.add_column("Members")
            table.add_column("Description")
            table.add_column("Last seen", style="dim")
            for case in cases:
                table.add_row(
                    case.id,
                    case.label,
                    str(app.graph.case_member_count(case.id)),
                    str(case.properties.get("description", "")),
                    case.last_seen,
                )
            console.print(table)
            console.print(f"Total: {len(cases)}")
            return 0
        if case_cmd == "show":
            case = app.graph.get_case(args.case_id)
            if case is None:
                raise ValidationError(f"Case not found: {args.case_id}")
            if getattr(args, "json", False):
                members = app.graph.case_members(case.id, limit=100000)
                payload = {"case": case.to_dict(), "members": [m.to_dict() for m in members]}
                print(json.dumps(payload, ensure_ascii=False, indent=2))
                return 0
            console.print(f"ID:          {case.id}")
            console.print(f"Name:        {case.label}")
            console.print(f"Description: {case.properties.get('description', '')}")
            console.print(f"First seen:  {case.first_seen}")
            console.print(f"Last seen:   {case.last_seen}")
            return 0
        if case_cmd == "add-entity":
            try:
                edge = app.graph.add_entity_to_case(
                    args.case_id,
                    args.entity_id,
                    run_id=getattr(args, "run_id", None),
                )
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            console.print(f"Attached entity to case: {args.entity_id} -> {args.case_id}")
            console.print(f"Edge: {edge.id}")
            return 0
        if case_cmd == "members":
            try:
                members = app.graph.case_members(args.case_id, limit=max(1, int(args.limit)))
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            if getattr(args, "json", False):
                print(
                    json.dumps(
                        {"case_id": args.case_id, "members": [m.to_dict() for m in members]},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            if not members:
                render_notice(console, "No case members found.")
                return 0
            table = Table(title=f"Case members: {args.case_id}", show_lines=False)
            table.add_column("Type", style="cyan")
            table.add_column("Label")
            table.add_column("Value")
            table.add_column("ID", style="dim")
            for item in members:
                table.add_row(item.type.value, item.label, item.value, item.id)
            console.print(table)
            console.print(f"Total: {len(members)}")
            return 0
        if case_cmd == "remove-entity":
            try:
                removed = app.graph.remove_entity_from_case(args.case_id, args.entity_id)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            if removed <= 0:
                raise ValidationError("No case membership edge found for that entity.")
            console.print(f"Detached entity from case: {args.entity_id} -> {args.case_id}")
            return 0
        raise ValidationError("Unknown graph case command.")

    if args.graph_command == "layout":
        layout_cmd = args.graph_layout_command
        if layout_cmd == "list":
            items = app.graph.list_layouts(
                root_id=getattr(args, "root", None) or None,
                limit=getattr(args, "limit", 200),
            )
            if getattr(args, "json", False):
                print(json.dumps(items, ensure_ascii=False, indent=2))
                return 0
            if not items:
                render_notice(console, "No saved layouts found.")
                return 0
            table = Table(title="Shared layouts", show_lines=False)
            table.add_column("Name", style="cyan")
            table.add_column("Root", style="dim")
            table.add_column("Nodes", justify="right")
            table.add_column("Saved at", style="dim")
            for item in items:
                table.add_row(
                    item["name"],
                    item["root_id"],
                    str(item["node_count"]),
                    item["savedAt"],
                )
            console.print(table)
            console.print(f"Total: {len(items)}")
            return 0
        if layout_cmd == "show":
            item = app.graph.get_layout(args.name)
            if item is None:
                raise ValidationError(f"Layout not found: {args.name}")
            if getattr(args, "json", False):
                print(json.dumps(item, ensure_ascii=False, indent=2))
                return 0
            console.print(f"Name:     {item['name']}")
            console.print(f"Root:     {item['root_id']}")
            console.print(f"Nodes:    {len(item.get('positions') or {})}")
            console.print(f"Saved at: {item.get('savedAt', '')}")
            if item.get("view"):
                console.print(f"View:     {json.dumps(item['view'], ensure_ascii=False)}")
            return 0
        if layout_cmd == "save":
            source = args.file
            try:
                raw = (
                    sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
                )
            except OSError as exc:
                raise ValidationError(f"Could not read layout file '{source}': {exc}") from exc
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValidationError(f"Invalid layout JSON: {exc}") from exc
            if (
                isinstance(data, dict)
                and isinstance(data.get("layout"), dict)
                and not data.get("positions")
            ):
                data = data["layout"]
            try:
                saved = app.graph.save_layout(args.name, data)
            except KeyError as exc:
                raise ValidationError(
                    f"Graph entity not found for layout root: {exc.args[0]}"
                ) from exc
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            if getattr(args, "json", False):
                print(json.dumps(saved, ensure_ascii=False, indent=2))
                return 0
            console.print(
                f"Layout saved: {saved['name']} ({len(saved['positions'])} nodes, "
                f"root {saved['root_id']})"
            )
            return 0
        if layout_cmd == "delete":
            if not app.graph.delete_layout(args.name):
                raise ValidationError(f"Layout not found: {args.name}")
            if getattr(args, "json", False):
                print(
                    json.dumps({"deleted": True, "name": args.name}, ensure_ascii=False, indent=2)
                )
                return 0
            console.print(f"Layout deleted: {args.name}")
            return 0
        raise ValidationError("Unknown graph layout command.")

    raise ValidationError("Unknown graph command.")


def _watch_filters_label(watch: dict) -> str:
    parts: list[str] = []
    if watch.get("platforms"):
        parts.append("platforms: " + ", ".join(watch["platforms"]))
    if watch.get("categories"):
        parts.append("categories: " + ", ".join(watch["categories"]))
    if watch.get("exclude_platforms"):
        parts.append("exclude: " + ", ".join(watch["exclude_platforms"]))
    if watch.get("exclude_categories"):
        parts.append("exclude categories: " + ", ".join(watch["exclude_categories"]))
    return "; ".join(parts) if parts else "all platforms"


def _print_watch_result(console, result: dict) -> None:
    username = result["username"]
    if result.get("error"):
        console.print(f"[bold red]Error:[/bold red] {username}: {result['error']}")
        return
    if result.get("first_run"):
        render_notice(
            console,
            f"{username}: baseline established ({result['found']} found, "
            f"investigation {result['investigation_id']})",
        )
        return
    render_notice(
        console,
        f"{username}: {result['found']} found "
        f"(+{len(result['added'])} new, -{len(result['removed'])} removed, "
        f"~{len(result['changed'])} changed) "
        f"[investigation {result['investigation_id']}]",
    )
    for item in result["added"]:
        console.print(
            f"  + {item.get('provider_name') or item['provider_id']} ({item['provider_id']}) "
            f"{item.get('profile_url') or '-'} [{item.get('confidence') or '?'}]",
            markup=False,
        )
    for item in result["removed"]:
        console.print(
            f"  - {item.get('provider_name') or item['provider_id']} ({item['provider_id']}) "
            f"{item.get('profile_url') or '-'} [{item.get('confidence') or '?'}]",
            markup=False,
        )
    for item in result["changed"]:
        old = item.get("old") or {}
        new = item.get("new") or {}
        diffs = [
            f"{field}: {old.get(field)!r} -> {new.get(field)!r}"
            for field in ("confidence", "profile_url", "category", "provider_name")
            if old.get(field) != new.get(field)
        ]
        detail = ", ".join(diffs) if diffs else "updated"
        console.print(
            f"  ~ {item.get('provider_name') or item['provider_id']} ({item['provider_id']}): {detail}",
            markup=False,
        )
    if not result["has_changes"]:
        console.print("  no changes")


def _handle_watch(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    import json

    from rich.table import Table

    from unforgotten.core.validation import validate_username
    from unforgotten.core.watchlist import (
        change_counts,
        format_interval,
        is_watch_due,
        normalize_watch_filters,
        parse_interval,
        run_watches,
        watch_next_run_at,
    )

    cmd = args.watch_command
    if cmd == "add":
        username = validate_username(args.username)
        filters = normalize_watch_filters(
            app,
            platforms=args.platform,
            categories=args.category,
            exclude_platforms=args.exclude_platform,
            exclude_categories=args.exclude_category,
        )
        interval = parse_interval(args.every)
        existing = app.watchlist.get(username)
        watch = app.watchlist.add(username, interval_seconds=interval, **filters)
        payload = {
            **watch,
            "interval": format_interval(watch["interval_seconds"]),
            "due": is_watch_due(watch),
            "next_run_at": watch_next_run_at(watch),
            "updated": existing is not None,
        }
        if getattr(args, "json", False):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        action = "updated" if existing is not None else "added"
        render_notice(
            console,
            f"Watch {action}: {watch['username']} (every {payload['interval']}, "
            f"{_watch_filters_label(watch)})",
        )
        if existing is not None and existing.get("baseline") is not None:
            console.print("Baseline preserved; run 'unforgotten watch run' to check for changes.")
        return 0

    if cmd == "list":
        watches = app.watchlist.list(limit=max(1, int(args.limit)))
        rows = [
            {
                **watch,
                "interval": format_interval(watch["interval_seconds"]),
                "due": is_watch_due(watch),
                "next_run_at": watch_next_run_at(watch),
                "change_counts": change_counts(watch.get("last_change")),
            }
            for watch in watches
        ]
        if getattr(args, "json", False):
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        if not rows:
            render_notice(
                console, "No watches configured. Add one with: unforgotten watch add <username>"
            )
            return 0
        table = Table(title="Watchlist", show_lines=False)
        table.add_column("Username", style="cyan")
        table.add_column("Every")
        table.add_column("Last run", style="dim")
        table.add_column("Next due", style="dim")
        table.add_column("Found", justify="right")
        table.add_column("Last change")
        table.add_column("Filters")
        for row in rows:
            last_run = (row.get("last_run_at") or "-")[:19].replace("T", " ")
            if row.get("last_run_at") is None:
                next_due = "now" if row["due"] else "-"
            else:
                next_due = (
                    "now" if row["due"] else (row.get("next_run_at") or "-")[:19].replace("T", " ")
                )
            counts = row["change_counts"]
            if row.get("last_change") is None:
                change_label = "-"
            else:
                change_label = f"+{counts['added']} -{counts['removed']} ~{counts['changed']}"
            table.add_row(
                row["username"],
                row["interval"],
                last_run,
                next_due,
                str(row.get("last_found_count", 0)),
                change_label,
                _watch_filters_label(row),
            )
        console.print(table)
        console.print(f"Total: {len(rows)}")
        errors = [row for row in rows if row.get("last_error")]
        for row in errors:
            console.print(f"  ! {row['username']}: {row['last_error']}")
        return 0

    if cmd == "show":
        watch = app.watchlist.get(args.username)
        if watch is None:
            raise ValidationError(f"Watch not found: {args.username}")
        counts = change_counts(watch.get("last_change"))
        payload = {
            **watch,
            "interval": format_interval(watch["interval_seconds"]),
            "due": is_watch_due(watch),
            "next_run_at": watch_next_run_at(watch),
            "change_counts": counts,
        }
        if getattr(args, "json", False):
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        console.print(f"Username:      {watch['username']}")
        console.print(f"Every:         {payload['interval']}")
        console.print(f"Filters:       {_watch_filters_label(watch)}")
        console.print(f"Created:       {watch['created_at']}")
        console.print(f"Updated:       {watch['updated_at']}")
        console.print(f"Last run:      {watch.get('last_run_at') or 'never'}")
        console.print(
            f"Next due:      {'now' if payload['due'] else payload.get('next_run_at') or '-'}"
        )
        console.print(f"Investigation: {watch.get('last_investigation_id') or '-'}")
        if watch.get("last_error"):
            console.print(f"Last error:    {watch['last_error']}")
        baseline = watch.get("baseline") or {}
        console.print(f"Baseline:      {len(baseline)} found")
        for provider_id in sorted(baseline):
            item = baseline[provider_id]
            console.print(
                f"  - {item.get('provider_name') or provider_id} ({provider_id}) "
                f"{item.get('profile_url') or '-'} [{item.get('confidence') or '?'}]"
            )
        if watch.get("last_change") is not None:
            console.print(
                f"Last change:   +{counts['added']} new, -{counts['removed']} removed, "
                f"~{counts['changed']} changed"
            )
        return 0

    if cmd == "history":
        username = args.username.strip() if args.username else None
        runs = app.watchlist.history(username, limit=max(1, min(int(args.limit), 1000)))
        if getattr(args, "json", False):
            print(json.dumps(runs, ensure_ascii=False, indent=2))
            return 0
        if not runs:
            target = f" for {username}" if username else ""
            render_notice(console, f"No watch runs recorded{target}.")
            return 0
        table = Table(title="Watch history", show_lines=False)
        table.add_column("When", style="dim")
        table.add_column("Username", style="cyan")
        table.add_column("Found", justify="right")
        table.add_column("Changes")
        table.add_column("Status")
        for run in runs:
            when = (run.get("run_at") or "-")[:19].replace("T", " ")
            if run.get("error"):
                changes = "-"
                status = f"error: {run['error']}"
            elif run.get("first_run"):
                changes = "-"
                status = "baseline"
            else:
                changes = f"+{run['added']} -{run['removed']} ~{run['changed']}"
                status = "changed" if run.get("has_changes") else "clean"
            table.add_row(when, run["username"], str(run["found"]), changes, status)
        console.print(table)
        console.print(f"Total: {len(runs)}")
        return 0

    if cmd == "remove":
        if not app.watchlist.remove(args.username):
            raise ValidationError(f"Watch not found: {args.username}")
        render_notice(console, f"Watch removed: {args.username}")
        return 0

    if cmd == "schedule":
        from pathlib import Path

        from unforgotten.core.scheduler import (
            build_schedule_bundle,
            default_scheduler_format,
            write_schedule_files,
        )
        from unforgotten.core.webhooks import normalize_webhook_urls

        schedule_webhooks = normalize_webhook_urls(getattr(args, "webhook", None))
        schedule_webhook_event = getattr(args, "webhook_event", "change")
        schedule_lock = bool(getattr(args, "lock", False))

        if args.username:
            watch = app.watchlist.get(args.username)
            if watch is None:
                raise ValidationError(f"Watch not found: {args.username}")
            watches = [watch]
        else:
            watches = app.watchlist.list(limit=10000)
        if not watches:
            raise ValidationError(
                "No watches configured. Add one with: unforgotten watch add <username>"
            )
        fmt = args.schedule_format
        if fmt == "auto":
            fmt = default_scheduler_format()
        files = build_schedule_bundle(
            watches,
            fmt=fmt,
            command=args.schedule_command,
            workdir=args.workdir,
            webhooks=schedule_webhooks,
            webhook_event=schedule_webhook_event,
            lock=schedule_lock,
        )
        written: list[str] = []
        if args.output:
            written = [
                str(path) for path in write_schedule_files(files, Path(args.output).expanduser())
            ]
        if getattr(args, "json", False):
            payload = {
                "format": fmt,
                "watches": [w["username"] for w in watches],
                "webhooks": schedule_webhooks,
                "webhook_event": schedule_webhook_event,
                "lock": schedule_lock,
                "files": files,
                "written": written,
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        if written:
            render_notice(
                console,
                f"Wrote {len(written)} scheduler file(s) to {args.output}",
            )
            for path in written:
                console.print(f"  {path}", markup=False)
            hints = {
                "systemd": (
                    "Install: copy the .service/.timer files to ~/.config/systemd/user/, then "
                    "systemctl --user daemon-reload && systemctl --user enable --now 'unforgotten-watch-*.timer'"
                ),
                "cron": "Install: crontab -e and paste the generated line.",
                "task": (
                    "Install: powershell -ExecutionPolicy Bypass -File .\\unforgotten-watches.ps1"
                ),
            }
            console.print(f"  {hints[fmt]}", markup=False)
            return 0
        for name, content in files.items():
            print(f"# ===== {name} =====")
            print(content, end="" if content.endswith("\n") else "\n")
        return 0

    if cmd == "run":
        import os

        from unforgotten.core.webhooks import (
            build_webhook_payload,
            clamp_webhook_retries,
            clamp_webhook_timeout,
            deliver_webhooks,
            normalize_webhook_secret,
            normalize_webhook_urls,
            should_notify,
        )

        webhook_urls = normalize_webhook_urls(getattr(args, "webhook", None))
        webhook_timeout = clamp_webhook_timeout(getattr(args, "webhook_timeout", 5.0))
        webhook_event = getattr(args, "webhook_event", "change")
        webhook_retries = clamp_webhook_retries(getattr(args, "webhook_retries", 0))
        webhook_secret = normalize_webhook_secret(
            getattr(args, "webhook_secret", None) or os.environ.get("UNFORGOTTEN_WEBHOOK_SECRET")
        )
        watch_case = None
        if (
            getattr(args, "case", None)
            or getattr(args, "case_pack", None)
            or getattr(args, "case_pack_dir", None)
        ):
            from unforgotten.core.graph import EntityType

            if getattr(args, "case_pack", None) and getattr(args, "case_pack_dir", None):
                raise ValidationError("--case-pack and --case-pack-dir are mutually exclusive")
            target = getattr(args, "case", None)
            if not target:
                raise ValidationError("--case-pack/--case-pack-dir requires --case")
            watch_case = app.graph.get_case(target)
            if watch_case is None:
                found = app.graph.find_entity(target)
                if found is not None and found.type == EntityType.CASE:
                    watch_case = found
            if watch_case is None:
                raise ValidationError(f"Graph case not found: {target}")
        if args.username:
            watch = app.watchlist.get(args.username)
            if watch is None:
                raise ValidationError(f"Watch not found: {args.username}")
            watches = [watch]
        else:
            watches = app.watchlist.list(limit=10000)
            if args.due:
                watches = [watch for watch in watches if is_watch_due(watch)]
        if not watches:
            if getattr(args, "json", False):
                print("[]")
                return 0
            message = (
                "No watches due."
                if args.due
                else "No watches configured. Add one with: unforgotten watch add <username>"
            )
            render_notice(console, message)
            return 0
        lock_path = None
        lock_info = None
        if getattr(args, "lock", False) or getattr(args, "lock_file", None):
            import math
            from pathlib import Path

            from unforgotten.core.lockfile import acquire_lock, release_lock

            lock_stale = float(getattr(args, "lock_stale", 3600.0))
            if not math.isfinite(lock_stale) or lock_stale < 1:
                raise ValidationError("Lock stale time must be a finite number >= 1 second.")
            raw_lock = getattr(args, "lock_file", None)
            lock_path = (
                Path(raw_lock).expanduser()
                if raw_lock
                else app.watchlist.path.parent / "watch-run.lock"
            )
            lock_info = acquire_lock(lock_path, stale_seconds=lock_stale)
            if not lock_info.acquired:
                if getattr(args, "json", False):
                    print(
                        json.dumps(
                            {
                                "skipped": True,
                                "reason": "locked",
                                "lock_file": str(lock_info.path),
                                "pid": lock_info.pid,
                                "started_at": lock_info.started_at,
                            },
                            ensure_ascii=False,
                            indent=2,
                        )
                    )
                else:
                    holder = (
                        f" by PID {lock_info.pid} since {lock_info.started_at}"
                        if lock_info.pid
                        else ""
                    )
                    render_notice(
                        console,
                        f"Watch run skipped: lock is held{holder} ({lock_info.path}).",
                    )
                return 0
        try:
            results = run_watches(app, watches, no_cache=bool(args.no_cache))
            case_summary = None
            pack_summary = None
            wants_pack = bool(
                getattr(args, "case_pack", None) or getattr(args, "case_pack_dir", None)
            )
            if watch_case is not None:
                from unforgotten.core.watchlist import record_watch_results

                case_summary = record_watch_results(app.graph, watch_case.id, results)
                if wants_pack and case_summary["evidence_added"] > 0:
                    from unforgotten.export.case_pack import (
                        write_case_pack,
                        write_rotated_case_pack,
                    )

                    if getattr(args, "case_pack_dir", None):
                        out, manifest, pruned = write_rotated_case_pack(
                            app.graph,
                            watch_case.id,
                            directory=args.case_pack_dir,
                            keep=getattr(args, "case_pack_keep", 10),
                            formats=getattr(args, "case_pack_formats", "html,md"),
                        )
                        pack_summary = {
                            "path": str(out),
                            **manifest,
                            "keep": getattr(args, "case_pack_keep", 10),
                            "pruned": [str(path) for path in pruned],
                        }
                    else:
                        try:
                            out, manifest = write_case_pack(
                                app.graph,
                                watch_case.id,
                                output=args.case_pack,
                                formats=getattr(args, "case_pack_formats", "html,md"),
                            )
                        except ValueError as exc:
                            raise ValidationError(str(exc)) from exc
                        pack_summary = {"path": str(out), **manifest}
            webhook_deliveries: list[dict] = []
            if webhook_urls and should_notify(results, webhook_event):
                payload_extra = (
                    {"case": case_summary, "case_pack": pack_summary}
                    if watch_case is not None
                    else None
                )
                webhook_deliveries = deliver_webhooks(
                    webhook_urls,
                    build_webhook_payload(results, extra=payload_extra),
                    timeout=webhook_timeout,
                    secret=webhook_secret,
                    retries=webhook_retries,
                )
            if getattr(args, "json", False):
                if watch_case is not None or webhook_urls:
                    payload_out: dict = {"results": results}
                    if watch_case is not None:
                        payload_out["case"] = case_summary
                        payload_out["case_pack"] = pack_summary
                    if webhook_urls:
                        payload_out["webhooks"] = webhook_deliveries
                    print(json.dumps(payload_out, ensure_ascii=False, indent=2))
                else:
                    print(json.dumps(results, ensure_ascii=False, indent=2))
            else:
                for result in results:
                    _print_watch_result(console, result)
                if case_summary is not None:
                    render_notice(
                        console,
                        f"Recorded {case_summary['evidence_added']} watch change(s) in case "
                        f"{case_summary['case_label']} ({case_summary['case_id']}); "
                        f"{len(case_summary['usernames'])} username(s) linked.",
                    )
                if wants_pack:
                    if pack_summary is not None:
                        render_notice(console, f"Case pack created: {pack_summary['path']}")
                        if pack_summary.get("pruned"):
                            render_notice(
                                console,
                                f"Pruned {len(pack_summary['pruned'])} old case pack(s).",
                            )
                    elif case_summary is not None:
                        render_notice(console, "No watch changes detected; case pack not written.")
                if webhook_urls:
                    if webhook_deliveries:
                        for delivery in webhook_deliveries:
                            if delivery["ok"]:
                                render_notice(
                                    console,
                                    f"Webhook delivered: {delivery['url']} (HTTP {delivery['status']})",
                                )
                            else:
                                render_notice(
                                    console,
                                    f"Webhook failed: {delivery['url']} ({delivery['error']})",
                                )
                    else:
                        render_notice(console, "Webhook skipped: no watch changes or errors.")
            errors = [r for r in results if r.get("error")]
            changed = any(r.get("has_changes") for r in results)
            if getattr(args, "fail_on_change", False) and changed:
                return 3
            if errors:
                return 1
            return 0
        finally:
            if lock_path is not None:
                release_lock(lock_path)

    raise ValidationError("Unknown watch command.")


def _interactive_terminal() -> bool:
    try:
        return bool(sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty())
    except Exception:  # noqa: BLE001 - closed/redirected streams fall back to help
        return False


def _handle_intro(args: argparse.Namespace, console) -> int:
    from unforgotten.cli.hero import play_hero

    animate = not bool(getattr(args, "no_animate", False)) and supports_animation(
        no_color=bool(getattr(args, "no_color", False))
    )
    play_hero(stream=console.file, no_color=bool(args.no_color), animate=animate)
    return 0


def _handle_shell(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    from unforgotten.cli.shell import UnforgottenShell

    no_animate = bool(getattr(args, "no_animate", False))
    animate = not no_animate and supports_animation(no_color=bool(args.no_color))
    shell = UnforgottenShell(
        app,
        console,
        no_color=bool(args.no_color),
        animate=animate,
        stealth=bool(getattr(args, "stealth", False) or getattr(args, "ghost", False)),
        ghost=bool(getattr(args, "ghost", False)),
        bypass=bool(getattr(args, "bypass_challenges", False) or getattr(args, "ghost", False)),
    )
    return shell.run()


def main(argv: list[str] | None = None, *, app: UnforgottenApp | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    console = get_console(no_color=args.no_color)

    try:
        cfg = app.config if app is not None else load_config()
        configure_logging(verbose=args.verbose or cfg.output.verbose)
        app = app or UnforgottenApp(cfg)
        if args.command == "scan":
            return _handle_scan(args, app, console)
        if args.command == "platforms":
            return _handle_platforms(args, app, console)
        if args.command == "history":
            return _handle_history(args, app, console)
        if args.command == "report":
            return _handle_report(args, app, console)
        if args.command == "config":
            return _handle_config(args, console)
        if args.command == "cache":
            return _handle_cache(args, app, console)
        if args.command == "graph":
            return _handle_graph(args, app, console)
        if args.command == "watch":
            return _handle_watch(args, app, console)
        if args.command == "intro":
            return _handle_intro(args, console)
        if args.command == "shell":
            return _handle_shell(args, app, console)
        if args.command is None and _interactive_terminal():
            return _handle_shell(args, app, console)
        parser.print_help()
        return 0
    except KeyboardInterrupt:
        console.print("\nInterrupted.")
        return 130
    except UnforgottenError as exc:
        render_error(console, str(exc))
        return 2
    except Exception as exc:  # noqa: BLE001
        render_error(console, f"Unexpected error: {exc}")
        if args.verbose:
            raise
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
