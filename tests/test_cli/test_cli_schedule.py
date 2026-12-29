from __future__ import annotations

import json

from unforgotten.cli.app import main
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.history import HistoryStore
from unforgotten.storage.watchlist import WatchStore


def _setup(monkeypatch, tmp_path):
    import unforgotten.core.app as app_module

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    watchlist = WatchStore(tmp_path / "watchlist.db")
    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)
    monkeypatch.setattr(app_module, "WatchStore", lambda: watchlist)
    return watchlist


def test_cli_watch_schedule_prints_and_writes(monkeypatch, tmp_path, capsys):
    watchlist = _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "watch", "schedule", "--format", "systemd"])
    assert code == 2
    capsys.readouterr()

    watchlist.add("alice", interval_seconds=21600)
    watchlist.add("bob", interval_seconds=43200)

    code = main(
        [
            "--no-color",
            "watch",
            "schedule",
            "--format",
            "systemd",
            "--command",
            "uv run unforgotten",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["format"] == "systemd"
    assert payload["watches"] == ["alice", "bob"]
    assert payload["written"] == []
    assert "unforgotten-watch-alice.timer" in payload["files"]
    assert (
        "uv run unforgotten watch run alice --fail-on-change"
        in (payload["files"]["unforgotten-watch-alice.service"])
    )

    code = main(["--no-color", "watch", "schedule", "alice", "--format", "cron"])
    assert code == 0
    out = capsys.readouterr().out
    assert "# ===== unforgotten-watches.cron =====" in out
    assert "# Unforgotten watchlist: alice" in out
    assert "watch run --due" in out

    out_dir = tmp_path / "schedules"
    code = main(
        [
            "--no-color",
            "watch",
            "schedule",
            "--format",
            "task",
            "--workdir",
            str(tmp_path),
            "--output",
            str(out_dir),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Wrote 1 scheduler file(s)" in out
    assert "unforgotten-watches.ps1" in out
    script = (out_dir / "unforgotten-watches.ps1").read_text(encoding="utf-8")
    assert "Register-ScheduledTask -TaskName 'Unforgotten Watch - alice'" in script
    assert "Register-ScheduledTask -TaskName 'Unforgotten Watch - bob'" in script
    assert f"-WorkingDirectory '{tmp_path}'" in script

    code = main(
        [
            "--no-color",
            "watch",
            "schedule",
            "alice",
            "--format",
            "task",
            "--webhook",
            "https://hooks.example.test/watch",
            "--webhook",
            "https://hooks.example.test/watch",
            "--webhook-event",
            "always",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["webhooks"] == ["https://hooks.example.test/watch"]
    assert payload["webhook_event"] == "always"
    assert payload["lock"] is False
    script = payload["files"]["unforgotten-watches.ps1"]
    assert (
        "-Argument 'watch run alice --fail-on-change "
        "--webhook https://hooks.example.test/watch --webhook-event always'" in script
    )

    code = main(
        [
            "--no-color",
            "watch",
            "schedule",
            "alice",
            "--format",
            "cron",
            "--lock",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["lock"] is True
    assert "unforgotten watch run --due --lock\n" in payload["files"]["unforgotten-watches.cron"]

    code = main(
        [
            "--no-color",
            "watch",
            "schedule",
            "--format",
            "cron",
            "--webhook",
            "notaurl",
        ]
    )
    assert code == 2
    capsys.readouterr()

    code = main(["--no-color", "watch", "schedule", "ghost", "--format", "cron"])
    assert code == 2
    capsys.readouterr()


def test_cli_watch_schedule_auto_format(monkeypatch, tmp_path, capsys):
    watchlist = _setup(monkeypatch, tmp_path)
    watchlist.add("alice", interval_seconds=3600)
    import unforgotten.core.scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "default_scheduler_format", lambda: "cron")
    code = main(["--no-color", "watch", "schedule", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["format"] == "cron"
    assert "unforgotten-watches.cron" in payload["files"]
