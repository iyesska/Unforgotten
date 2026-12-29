from __future__ import annotations

import pytest

from unforgotten.core.errors import ValidationError
from unforgotten.core.scheduler import (
    build_schedule_bundle,
    cron_schedule,
    default_scheduler_format,
    render_cron,
    render_systemd,
    render_task_script,
    write_schedule_files,
)


def _watch(username: str, seconds: int) -> dict:
    return {"username": username, "interval_seconds": seconds}


def test_default_scheduler_format_by_platform():
    assert default_scheduler_format("win32") == "task"
    assert default_scheduler_format("linux") == "systemd"
    assert default_scheduler_format("darwin") == "cron"


def test_render_systemd_units_pair_per_watch():
    files = render_systemd(
        [_watch("alice", 3600), _watch("bob", 86400)],
        command="python -m unforgotten",
        workdir="/home/alice/Unforgotten",
    )
    assert set(files) == {
        "unforgotten-watch-alice.service",
        "unforgotten-watch-alice.timer",
        "unforgotten-watch-bob.service",
        "unforgotten-watch-bob.timer",
    }
    service = files["unforgotten-watch-alice.service"]
    assert "ExecStart=python -m unforgotten watch run alice --fail-on-change" in service
    assert "WorkingDirectory=/home/alice/Unforgotten" in service
    timer = files["unforgotten-watch-alice.timer"]
    assert "OnUnitActiveSec=3600s" in timer
    assert "Unit=unforgotten-watch-alice.service" in timer
    assert "WantedBy=timers.target" in timer
    assert "OnUnitActiveSec=86400s" in files["unforgotten-watch-bob.timer"]


@pytest.mark.parametrize(
    ("intervals", "expected"),
    [
        ([21600], "0 */6 * * *"),
        ([21600, 43200], "0 */6 * * *"),
        ([1800], "*/30 * * * *"),
        ([60], "* * * * *"),
        ([90], "* * * * *"),
        ([5400, 3600], "*/30 * * * *"),
        ([3600], "0 * * * *"),
        ([86400], "0 0 * * *"),
        ([172800], "0 0 */2 * *"),
        ([604800], "0 0 * * 0"),
    ],
)
def test_cron_schedule_cadence(intervals, expected):
    assert cron_schedule(intervals) == expected


def test_render_cron_and_bundle_dispatch():
    watches = [_watch("alice", 21600), _watch("bob", 43200)]
    cron = render_cron(watches, command="uv run unforgotten", workdir="/srv/unforgotten")
    assert "# Unforgotten watchlist: alice, bob" in cron
    assert "0 */6 * * * cd /srv/unforgotten && uv run unforgotten watch run --due" in cron

    bundle = build_schedule_bundle(watches, fmt="cron")
    assert set(bundle) == {"unforgotten-watches.cron"}
    assert build_schedule_bundle(watches, fmt="systemd")["unforgotten-watch-bob.timer"]
    with pytest.raises(ValidationError):
        build_schedule_bundle(watches, fmt="cronjob")


def test_render_task_script_escapes_and_uses_minute_intervals():
    script = render_task_script(
        [_watch("alice", 21600), {"username": "o'brien", "interval_seconds": 90}],
        command="C:\\Tools\\unforgotten.exe",
        workdir="C:\\Users\\o'neil\\Unforgotten",
    )["unforgotten-watches.ps1"]
    assert "Register-ScheduledTask -TaskName 'Unforgotten Watch - alice'" in script
    assert "-Execute 'C:\\Tools\\unforgotten.exe'" in script
    assert "-Argument 'watch run alice --fail-on-change'" in script
    assert "-WorkingDirectory 'C:\\Users\\o''neil\\Unforgotten'" in script
    assert "-RepetitionInterval (New-TimeSpan -Minutes 360)" in script
    assert "-TaskName 'Unforgotten Watch - o''brien'" in script
    assert "-RepetitionInterval (New-TimeSpan -Minutes 2)" in script
    assert "Registered 2 watch task(s)." in script


def test_write_schedule_files(tmp_path):
    files = {"a.timer": "one\n", "b.service": "two\n"}
    written = write_schedule_files(files, tmp_path / "out")
    assert [path.name for path in written] == ["a.timer", "b.service"]
    assert (tmp_path / "out" / "a.timer").read_text(encoding="utf-8") == "one\n"
    assert (tmp_path / "out" / "b.service").read_text(encoding="utf-8") == "two\n"


def test_schedule_embeds_webhook_flags_per_format():
    watches = [_watch("alice", 3600)]
    urls = ["https://hooks.example.test/watch", "https://b.example.test/hook?x=100%25"]

    systemd = render_systemd(watches, webhooks=urls, webhook_event="always")
    service = systemd["unforgotten-watch-alice.service"]
    assert (
        "ExecStart=unforgotten watch run alice --fail-on-change "
        "--webhook https://hooks.example.test/watch "
        "--webhook https://b.example.test/hook?x=100%%25 --webhook-event always" in service
    )

    cron = render_cron(watches, webhooks=urls)
    assert (
        "unforgotten watch run --due --webhook https://hooks.example.test/watch "
        "--webhook https://b.example.test/hook?x=100\\%25" in cron
    )
    assert "--webhook-event" not in cron

    script = render_task_script(watches, webhooks=urls, webhook_event="always")[
        "unforgotten-watches.ps1"
    ]
    assert (
        "-Argument 'watch run alice --fail-on-change "
        "--webhook https://hooks.example.test/watch "
        "--webhook https://b.example.test/hook?x=100%25 --webhook-event always'" in script
    )

    plain = build_schedule_bundle(watches, fmt="cron", webhooks=["", "  "])
    assert "--webhook" not in plain["unforgotten-watches.cron"]
    with pytest.raises(ValidationError):
        build_schedule_bundle(watches, fmt="cron", webhooks=["ftp://bad.example/hook"])
    with pytest.raises(ValidationError):
        build_schedule_bundle(watches, fmt="cron", webhooks=urls, webhook_event="sometimes")


def test_schedule_embeds_lock_flag_per_format():
    watches = [_watch("alice", 3600)]
    urls = ["https://hooks.example.test/watch"]

    service = render_systemd(watches, webhooks=urls, lock=True)["unforgotten-watch-alice.service"]
    assert (
        "ExecStart=unforgotten watch run alice --fail-on-change --lock "
        "--webhook https://hooks.example.test/watch" in service
    )

    cron = render_cron(watches, lock=True)
    assert "unforgotten watch run --due --lock\n" in cron
    assert render_cron(watches, lock=False).count("--lock") == 0

    script = render_task_script(watches, lock=True)["unforgotten-watches.ps1"]
    assert "-Argument 'watch run alice --fail-on-change --lock'" in script

    bundle = build_schedule_bundle(watches, fmt="cron", lock=True)
    assert "--due --lock" in bundle["unforgotten-watches.cron"]
    with pytest.raises(ValidationError):
        build_schedule_bundle(watches, fmt="cron", webhooks=["ftp://bad.example/hook"], lock=True)
