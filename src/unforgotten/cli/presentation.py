from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from unforgotten.cli.animation import BANNER_LINES, render_banner_lines
from unforgotten.core.models import Investigation, MatchStatus
from unforgotten.version import __version__

BANNER = "\n" + "\n".join(BANNER_LINES) + "\n"


STATUS_STYLES = {
    MatchStatus.FOUND: "bold green",
    MatchStatus.NOT_FOUND: "dim",
    MatchStatus.UNKNOWN: "yellow",
    MatchStatus.ERROR: "red",
    MatchStatus.INVALID: "magenta",
}

STATUS_LABELS = {
    MatchStatus.FOUND: "FOUND",
    MatchStatus.NOT_FOUND: "NOT FOUND",
    MatchStatus.UNKNOWN: "UNKNOWN",
    MatchStatus.ERROR: "ERROR",
    MatchStatus.INVALID: "INVALID",
}


def get_console(*, no_color: bool = False) -> Console:
    return Console(no_color=no_color, highlight=False, soft_wrap=False)


def render_banner(
    console: Console,
    *,
    animate: bool = False,
    no_color: bool = False,
    tagline: str = "Trace public footprints. Keep results evidence-based.",
) -> None:
    if animate and console.is_terminal:
        # Animated mode uses the shaded hero emblem (see cli/hero.py); the plain
        # ASCII wordmark below stays for static/no-color output.
        from unforgotten.cli.hero import play_hero

        play_hero(stream=console.file, no_color=no_color, animate=True, duration=1.1)
        console.print()
        return
    rendered = render_banner_lines(animate=False, no_color=no_color)
    if rendered:
        banner_text = Text("\n".join(rendered), style="cyan")
        console.print(banner_text)
    subtitle = Text(f"Unforgotten v{__version__}  |  Public username reconnaissance", style="dim")
    console.print(subtitle)
    console.print(Text(tagline, style="dim"))
    console.print()


def status_text(status: MatchStatus) -> Text:
    return Text(STATUS_LABELS[status], style=STATUS_STYLES[status])


def render_scan_table(
    console: Console,
    investigation: Investigation,
    *,
    show_all: bool = False,
    exploded: bool = False,
) -> None:
    for scan in investigation.scans:
        found = sum(1 for r in scan.results if r.status == MatchStatus.FOUND)
        console.print(Text(f"[*] results for {scan.username}  (hits: {found})", style="bold cyan"))
        table = Table(
            title=f"Username: {scan.username}",
            title_style="bold",
            header_style="bold",
            expand=True,
            show_lines=False,
        )
        table.add_column("Status", no_wrap=True)
        table.add_column("Platform", style="bold")
        table.add_column("Category", no_wrap=True)
        table.add_column("Confidence", no_wrap=True)
        table.add_column("Latency", no_wrap=True)
        table.add_column("Profile / Reason")

        visible = (
            scan.results
            if show_all
            else [r for r in scan.results if r.status != MatchStatus.NOT_FOUND]
        )
        if not visible and not show_all:
            # No notable matches; show a small sample so the user sees the scan ran.
            visible = scan.results[:10]

        for result in visible:
            detail = result.profile_url or result.reason or "-"
            if result.status != MatchStatus.FOUND and result.reason and result.profile_url:
                detail = f"{result.profile_url} ({result.reason})"
            latency = f"{result.elapsed_ms} ms" if result.elapsed_ms is not None else "-"
            table.add_row(
                status_text(result.status),
                result.provider_name,
                result.category,
                result.confidence.value,
                latency,
                detail,
            )

        console.print(table)
        counts = scan.counts
        summary = (
            f"found={counts['found']}  not_found={counts['not_found']}  "
            f"unknown={counts['unknown']}  error={counts['error']}  invalid={counts['invalid']}"
        )
        console.print(Text(summary, style="dim"))

        if exploded:
            console.print(Text("  Evidence details (exploded view)", style="bold cyan"))
            for result in visible:
                console.print(
                    Text(f"  [{result.status.value.upper()}] {result.provider_name}", style="bold")
                )
                console.print(f"    url:       {result.profile_url or '-'}")
                console.print(f"    final_url: {result.final_url or '-'}")
                console.print(f"    reason:    {result.reason or '-'}")
                console.print(f"    evidence:  {result.evidence or '-'}")
                console.print(
                    f"    http:      {result.http_status if result.http_status is not None else '-'}"
                )
                console.print(
                    f"    latency:   {result.elapsed_ms if result.elapsed_ms is not None else '-'} ms"
                )
                console.print(f"    method:    {result.method.value}")
                console.print(f"    cache:     {'hit' if result.from_cache else 'miss'}")
                console.print(f"    checked:   {result.checked_at}")
            console.print()
        console.print()


def render_summary(
    console: Console, investigation: Investigation, summary: dict[str, object]
) -> None:
    status_counts = summary.get("status_counts", {}) if isinstance(summary, dict) else {}
    confidence = summary.get("found_by_confidence", {}) if isinstance(summary, dict) else {}
    categories = summary.get("found_by_category", {}) if isinstance(summary, dict) else {}
    lines = [
        f"Investigation: {investigation.id}",
        f"Duration:      {investigation.duration_ms or 0} ms",
        f"Checks:        {summary.get('total_checks', 0)}",
        f"Matches:       {summary.get('total_found', 0)}",
    ]
    if isinstance(status_counts, dict) and status_counts:
        parts = [f"{k}={v}" for k, v in status_counts.items() if v]
        if parts:
            lines.append("Status mix:    " + "  ".join(parts))
    if isinstance(confidence, dict) and confidence:
        parts = [f"{k}={v}" for k, v in confidence.items() if v]
        if parts:
            lines.append("Confidence:    " + "  ".join(parts))
    if isinstance(categories, dict) and categories:
        top = sorted(categories.items(), key=lambda kv: (-int(kv[1]), str(kv[0])))[:5]
        lines.append("Categories:    " + ", ".join(f"{k} ({v})" for k, v in top))
    lines.append("")
    lines.append("Note: username matches are not identity proof.")
    console.print(Panel("\n".join(lines), title="Summary", border_style="cyan"))


def render_platforms_table(console: Console, providers) -> None:
    console.print(Text("[*] Platform catalog", style="bold cyan"))
    table = Table(title="Available platforms", header_style="bold", expand=True)
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Name", style="bold")
    table.add_column("Category", no_wrap=True)
    table.add_column("Method", no_wrap=True)
    table.add_column("URL")
    table.add_column("Notes")
    for provider in providers:
        meta = provider.metadata
        table.add_row(
            meta.id, meta.name, meta.category, meta.method.value, meta.site_url, meta.notes or "-"
        )
    console.print(table)


def render_history_table(console: Console, items: list[dict]) -> None:
    table = Table(title="Investigation history", header_style="bold", expand=True)
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Started", no_wrap=True)
    table.add_column("Usernames")
    table.add_column("Found", no_wrap=True)
    table.add_column("Checks", no_wrap=True)
    table.add_column("Duration", no_wrap=True)
    for item in items:
        summary = item.get("summary", {}) if isinstance(item, dict) else {}
        usernames = ", ".join(item.get("usernames", [])) if isinstance(item, dict) else ""
        table.add_row(
            str(item.get("id", "")),
            str(item.get("started_at", "")),
            usernames,
            str(summary.get("found", 0)),
            str(summary.get("total_results", 0)),
            f"{item.get('duration_ms', 0)} ms",
        )
    console.print(table)


def render_history_diff(console: Console, diff: dict) -> None:
    table = Table(
        title=f"History diff: {diff.get('old_id', '')} -> {diff.get('new_id', '')}",
        header_style="bold",
        expand=True,
    )
    table.add_column("Change", style="cyan", no_wrap=True)
    table.add_column("Username", no_wrap=True)
    table.add_column("Provider")
    table.add_column("Old", no_wrap=True)
    table.add_column("New", no_wrap=True)
    rows = 0
    for section, label in (("added", "added"), ("removed", "removed"), ("changed", "changed")):
        for item in diff.get(section, []):
            rows += 1
            table.add_row(
                label,
                str(item.get("username", "")),
                str(item.get("provider_name") or item.get("provider_id", "")),
                str(item.get("old_status") or "-"),
                str(item.get("new_status") or "-"),
            )
    if rows:
        console.print(table)
    else:
        render_notice(console, "No differences found.")
    console.print(
        f"Added: {len(diff.get('added', []))}  "
        f"Removed: {len(diff.get('removed', []))}  "
        f"Changed: {len(diff.get('changed', []))}  "
        f"Unchanged: {diff.get('unchanged', 0)}"
    )


def render_error(console: Console, message: str) -> None:
    console.print(Text(f"Error: {message}", style="bold red"))


def render_notice(console: Console, message: str) -> None:
    console.print(Text(message, style="cyan"))
