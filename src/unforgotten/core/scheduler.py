from __future__ import annotations

import math
import re
import sys
from pathlib import Path
from typing import Any

from unforgotten.core.errors import ValidationError

SCHEDULE_FORMATS = ("systemd", "cron", "task")


def default_scheduler_format(platform: str | None = None) -> str:
    """Pick the native scheduler for the current OS: systemd, cron, or Windows Task Scheduler."""
    name = (platform or sys.platform).lower()
    if name.startswith("win"):
        return "task"
    if name.startswith("linux"):
        return "systemd"
    return "cron"


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", str(value).strip().lower()).strip("-")
    return cleaned or "watch"


def _interval_minutes(watch: dict[str, Any]) -> int:
    seconds = int(watch.get("interval_seconds") or 21600)
    return max(1, math.ceil(seconds / 60))


def _interval_seconds(watch: dict[str, Any]) -> int:
    return max(60, int(watch.get("interval_seconds") or 21600))


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _scheduled_extra_args(
    webhooks: list[str] | tuple[str, ...] | None,
    webhook_event: str = "change",
    lock: bool = False,
) -> list[str]:
    """Return CLI flags shared by every generated watch command."""
    from unforgotten.core.webhooks import WEBHOOK_EVENTS, normalize_webhook_urls

    urls = normalize_webhook_urls(webhooks)
    if webhook_event not in WEBHOOK_EVENTS:
        raise ValidationError(f"Unknown webhook event: {webhook_event}")
    args: list[str] = ["--lock"] if lock else []
    for url in urls:
        args.extend(["--webhook", url])
    if urls and webhook_event != "change":
        args.extend(["--webhook-event", webhook_event])
    return args


def _webhook_args(
    webhooks: list[str] | tuple[str, ...] | None,
    webhook_event: str = "change",
) -> list[str]:
    """Return the CLI flag list appended to scheduled watch commands."""
    return _scheduled_extra_args(webhooks, webhook_event)


def _systemd_escape(value: str) -> str:
    """Escape '%' so systemd does not expand specifiers inside ExecStart."""
    return value.replace("%", "%%")


def _cron_escape(value: str) -> str:
    """Escape '%' which cron treats as a newline delimiter."""
    return value.replace("%", "\\%")


def render_systemd(
    watches: list[dict[str, Any]],
    *,
    command: str = "unforgotten",
    workdir: str | None = None,
    webhooks: list[str] | tuple[str, ...] | None = None,
    webhook_event: str = "change",
    lock: bool = False,
) -> dict[str, str]:
    """Return {filename: content} with a .service/.timer pair for every watch."""
    files: dict[str, str] = {}
    extra = " ".join(
        _systemd_escape(arg) for arg in _scheduled_extra_args(webhooks, webhook_event, lock)
    )
    suffix = f" {extra}" if extra else ""
    for watch in watches:
        username = str(watch.get("username") or "").strip()
        if not username:
            raise ValidationError("Watch entry has no username.")
        slug = _slug(username)
        unit = f"unforgotten-watch-{slug}"
        seconds = _interval_seconds(watch)
        exec_start = f"{command} watch run {username} --fail-on-change{suffix}"
        service_lines = [
            "[Unit]",
            f"Description=Unforgotten watch for {username}",
            "",
            "[Service]",
            "Type=oneshot",
        ]
        if workdir:
            service_lines.append(f"WorkingDirectory={workdir}")
        service_lines.extend([f"ExecStart={exec_start}", ""])
        files[f"{unit}.service"] = "\n".join(service_lines)
        files[f"{unit}.timer"] = "\n".join(
            [
                "[Unit]",
                f"Description=Run Unforgotten watch {username} every {seconds}s",
                "",
                "[Timer]",
                "OnBootSec=2min",
                f"OnUnitActiveSec={seconds}s",
                "Persistent=true",
                f"Unit={unit}.service",
                "",
                "[Install]",
                "WantedBy=timers.target",
                "",
            ]
        )
    return files


def cron_schedule(intervals: list[int]) -> str:
    """Return the most precise cron expression that divides every watch interval."""
    seconds = [max(60, int(value)) for value in intervals] or [21600]
    gcd_seconds = seconds[0]
    for value in seconds[1:]:
        gcd_seconds = math.gcd(gcd_seconds, value)
    if gcd_seconds < 60 or gcd_seconds % 60 != 0:
        return "* * * * *"
    minutes = gcd_seconds // 60
    if minutes < 60:
        return "* * * * *" if minutes == 1 else f"*/{minutes} * * * *"
    if minutes % 60 != 0:
        return f"*/{min(minutes, 59)} * * * *"
    hours = minutes // 60
    if hours < 24:
        return "0 * * * *" if hours == 1 else f"0 */{hours} * * *"
    if hours % 24 == 0:
        days = hours // 24
        if days == 1:
            return "0 0 * * *"
        if days == 7:
            return "0 0 * * 0"
        if days <= 31:
            return f"0 0 */{days} * *"
    return "0 0 * * *"


def render_cron(
    watches: list[dict[str, Any]],
    *,
    command: str = "unforgotten",
    workdir: str | None = None,
    webhooks: list[str] | tuple[str, ...] | None = None,
    webhook_event: str = "change",
    lock: bool = False,
) -> str:
    """Return a crontab snippet that runs due watches on a shared cadence."""
    intervals = [_interval_seconds(watch) for watch in watches]
    schedule = cron_schedule(intervals)
    names = ", ".join(str(watch.get("username") or "") for watch in watches)
    prefix = f"cd {workdir} && " if workdir else ""
    extra = " ".join(
        _cron_escape(arg) for arg in _scheduled_extra_args(webhooks, webhook_event, lock)
    )
    suffix = f" {extra}" if extra else ""
    lines = [
        f"# Unforgotten watchlist: {names}",
        "# Install with: crontab -e (paste this line; adjust the schedule if needed)",
        f"{schedule} {prefix}{command} watch run --due{suffix}",
        "",
    ]
    return "\n".join(lines)


def render_task_script(
    watches: list[dict[str, Any]],
    *,
    command: str = "unforgotten",
    workdir: str | None = None,
    webhooks: list[str] | tuple[str, ...] | None = None,
    webhook_event: str = "change",
    lock: bool = False,
) -> dict[str, str]:
    """Return a PowerShell script registering one Windows scheduled task per watch."""
    extra = _scheduled_extra_args(webhooks, webhook_event, lock)
    lines = [
        "$ErrorActionPreference = 'Stop'",
        "# Register Unforgotten watch tasks. Run: powershell -ExecutionPolicy Bypass -File .\\unforgotten-watches.ps1",
    ]
    for watch in watches:
        username = str(watch.get("username") or "").strip()
        if not username:
            raise ValidationError("Watch entry has no username.")
        minutes = _interval_minutes(watch)
        task_name = f"Unforgotten Watch - {username}"
        args = " ".join([f"watch run {username} --fail-on-change", *extra]).strip()
        action_parts = [
            f"New-ScheduledTaskAction -Execute {_ps_quote(command)}",
            f"-Argument {_ps_quote(args)}",
        ]
        if workdir:
            action_parts.append(f"-WorkingDirectory {_ps_quote(workdir)}")
        lines.extend(
            [
                f"$action = {' '.join(action_parts)}",
                "$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) "
                f"-RepetitionInterval (New-TimeSpan -Minutes {minutes})",
                f"Register-ScheduledTask -TaskName {_ps_quote(task_name)} -Action $action "
                f"-Trigger $trigger -Description {_ps_quote('Unforgotten watchlist diff check')} "
                "-Force | Out-Null",
            ]
        )
    lines.append(f"Write-Output {_ps_quote('Registered ' + str(len(watches)) + ' watch task(s).')}")
    return {"unforgotten-watches.ps1": "\n".join(lines) + "\n"}


def build_schedule_bundle(
    watches: list[dict[str, Any]],
    *,
    fmt: str,
    command: str = "unforgotten",
    workdir: str | None = None,
    webhooks: list[str] | tuple[str, ...] | None = None,
    webhook_event: str = "change",
    lock: bool = False,
) -> dict[str, str]:
    """Return {filename: content} for the requested scheduler format."""
    options = {
        "command": command,
        "workdir": workdir,
        "webhooks": webhooks,
        "webhook_event": webhook_event,
        "lock": lock,
    }
    if fmt == "systemd":
        return render_systemd(watches, **options)
    if fmt == "cron":
        return {"unforgotten-watches.cron": render_cron(watches, **options)}
    if fmt == "task":
        return render_task_script(watches, **options)
    raise ValidationError(f"Unknown scheduler format: {fmt}")


def write_schedule_files(files: dict[str, str], output_dir: Path) -> list[Path]:
    """Write each generated file into output_dir and return the written paths."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, content in files.items():
        target = output_dir / name
        target.write_text(content, encoding="utf-8")
        written.append(target)
    return written
