from __future__ import annotations

import argparse
from pathlib import Path

from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)

from unforgotten.cli.presentation import (
    get_console,
    render_banner,
    render_error,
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
from unforgotten.core.validation import read_usernames_file, validate_usernames
from unforgotten.export.engine import ExportEngine
from unforgotten.utils.logging import configure_logging
from unforgotten.version import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unforgotten",
        description="Unforgotten - professional OSINT username reconnaissance CLI.",
    )
    parser.add_argument("--version", action="version", version=f"unforgotten {__version__}")
    parser.add_argument("--no-color", action="store_true", help="Disable colored output.")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging.")

    sub = parser.add_subparsers(dest="command", required=True)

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
    scan.add_argument("--concurrency", type=int, default=None, help="Max concurrent requests.")
    scan.add_argument(
        "--retries", type=int, default=None, help="Retry count for transient failures."
    )
    scan.add_argument(
        "--include-nsfw", action="store_true", help="Include NSFW platforms when available."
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
        choices=["json", "csv", "txt", "html"],
        help="Export format (defaults to file extension).",
    )
    scan.add_argument("--no-banner", action="store_true", help="Hide ASCII banner.")
    scan.add_argument(
        "--animate", action="store_true", help="Play a short banner reveal animation (TTY only)."
    )
    scan.add_argument(
        "--exploded", action="store_true", help="Show expanded evidence view for each result."
    )

    platforms = sub.add_parser("platforms", help="Platform catalog commands.")
    platforms_sub = platforms.add_subparsers(dest="platforms_command", required=True)
    platforms_list = platforms_sub.add_parser("list", help="List supported platforms.")
    platforms_list.add_argument("--category", help="Filter by category.")
    platforms_list.add_argument(
        "--include-nsfw", action="store_true", help="Include NSFW platforms."
    )
    platforms_info = platforms_sub.add_parser("info", help="Show details for one platform.")
    platforms_info.add_argument("name", help="Platform id or name.")

    history = sub.add_parser("history", help="Show investigation history.")
    history.add_argument("--limit", type=int, default=20, help="Number of investigations to show.")
    history.add_argument("--show", help="Show a specific investigation by id.")

    report = sub.add_parser("report", help="Export a saved investigation.")
    report_sub = report.add_subparsers(dest="report_command", required=True)
    report_export = report_sub.add_parser("export", help="Export investigation report.")
    report_export.add_argument(
        "--id", dest="investigation_id", help="Investigation id (defaults to latest)."
    )
    report_export.add_argument("--output", required=True, help="Output file path.")
    report_export.add_argument(
        "--format",
        choices=["json", "csv", "txt", "html"],
        help="Export format (defaults to file extension).",
    )

    config = sub.add_parser("config", help="Configuration commands.")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_sub.add_parser("show", help="Show effective configuration.")
    config_sub.add_parser("path", help="Show config file path.")
    config_sub.add_parser("init", help="Create config file with defaults.")

    return parser


def _resolve_format(path: str, explicit: str | None) -> str:
    if explicit:
        return explicit
    suffix = Path(path).suffix.lower().lstrip(".")
    if suffix in {"json", "csv", "txt", "html"}:
        return suffix
    raise ValidationError("Could not infer export format. Use --format json|csv|txt|html.")


def _load_usernames(args: argparse.Namespace) -> list[str]:
    names: list[str] = list(args.usernames or [])
    if args.file:
        names.extend(read_usernames_file(args.file))
    if not names:
        raise ValidationError("Provide at least one username or use --file.")
    return validate_usernames(names)


def _handle_scan(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    usernames = _load_usernames(args)
    if not args.no_banner:
        render_banner(
            console,
            animate=bool(getattr(args, "animate", False)),
            no_color=bool(getattr(args, "no_color", False)),
        )

    # Narrow count to match filters for progress accuracy.
    providers = app.registry.list(include_nsfw=args.include_nsfw)
    if args.platform:
        wanted = {p.lower() for p in args.platform}
        providers = [
            p
            for p in providers
            if p.metadata.id.lower() in wanted or p.metadata.name.lower() in wanted
        ]
    if args.category:
        wanted_categories = {c.lower() for c in args.category}
        providers = [p for p in providers if p.metadata.category.lower() in wanted_categories]
    total = len(usernames) * max(1, len(providers))
    progress = Progress(
        SpinnerColumn(style="cyan"),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=None),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
        transient=False,
        disable=not console.is_terminal,
    )

    task_id = None

    def on_progress(completed: int, total_count: int, result) -> None:
        nonlocal task_id
        if task_id is None:
            return
        progress.update(
            task_id, completed=completed, total=total_count, description="Scanning platforms"
        )

    with progress:
        task_id = progress.add_task("Scanning platforms", total=total)
        investigation, summary = app.scan(
            usernames,
            platforms=args.platform or None,
            categories=args.category or None,
            timeout=args.timeout,
            concurrency=args.concurrency,
            retries=args.retries,
            include_nsfw=args.include_nsfw,
            no_cache=args.no_cache,
            only_found=args.found_only,
            status=args.status,
            min_confidence=args.min_confidence,
            progress_callback=on_progress,
        )
        progress.update(task_id, completed=total, total=total)

    render_scan_table(
        console, investigation, show_all=args.all, exploded=bool(getattr(args, "exploded", False))
    )
    render_summary(console, investigation, summary)

    if args.export:
        fmt = _resolve_format(args.export, args.format)
        out = ExportEngine().export(investigation, output=args.export, fmt=fmt)
        render_notice(console, f"Report exported: {out}")
    return 0


def _handle_platforms(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    if args.platforms_command == "list":
        providers = app.list_platforms(category=args.category, include_nsfw=args.include_nsfw)
        render_platforms_table(console, providers)
        console.print(f"Total: {len(providers)}")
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
    raise ValidationError("Unknown platforms command.")


def _handle_history(args: argparse.Namespace, app: UnforgottenApp, console) -> int:
    if args.show:
        record = app.history.get(args.show)
        if record is None:
            raise ValidationError(f"Investigation not found: {args.show}")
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
            usernames=record["usernames"],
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
                    )
                )
            investigation.scans.append(UsernameScan(username=scan["username"], results=results))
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
    if args.report_command != "export":
        raise ValidationError("Unknown report command.")
    record = (
        app.history.get(args.investigation_id) if args.investigation_id else app.history.latest()
    )
    if record is None:
        raise ValidationError("No investigation found to export.")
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
        usernames=record["usernames"],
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
                )
            )
        investigation.scans.append(UsernameScan(username=scan["username"], results=results))

    fmt = _resolve_format(args.output, args.format)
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


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    console = get_console(no_color=args.no_color)
    configure_logging(verbose=args.verbose)

    try:
        app = UnforgottenApp(load_config())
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
        parser.print_help()
        return 2
    except KeyboardInterrupt:
        console.print("\\nInterrupted.")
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
