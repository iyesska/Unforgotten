from __future__ import annotations

import io
import json

from rich.console import Console

from unforgotten.cli.app import main
from unforgotten.cli.shell import UnforgottenShell
from unforgotten.config.settings import AppConfig
from unforgotten.core.app import UnforgottenApp
from unforgotten.core.errors import ValidationError
from unforgotten.core.models import (
    Confidence,
    Investigation,
    MatchStatus,
    QueryMethod,
    ScanResult,
    UsernameScan,
)
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.history import HistoryStore
from unforgotten.storage.watchlist import WatchStore


def _result(
    username: str,
    provider_id: str,
    *,
    confidence: Confidence = Confidence.HIGH,
    url: str | None = None,
    category: str = "development",
    status: MatchStatus = MatchStatus.FOUND,
) -> ScanResult:
    return ScanResult(
        username=username,
        provider_id=provider_id,
        provider_name=provider_id.title(),
        category=category,
        site_url=f"https://{provider_id}.example",
        profile_url=url if url is not None else f"https://{provider_id}.example/{username}",
        status=status,
        confidence=confidence,
        reason="mock",
        evidence="",
        method=QueryMethod.STATUS_CODE,
        http_status=200,
        elapsed_ms=1,
        checked_at="2026-01-01T00:00:00+00:00",
    )


def _investigation(inv_id: str, username: str, results: list[ScanResult]) -> Investigation:
    inv = Investigation(id=inv_id, usernames=[username], started_at="2026-01-01T00:00:00+00:00")
    inv.scans.append(UsernameScan(username=username, results=results))
    return inv


def _setup_stores(monkeypatch, tmp_path):
    import unforgotten.core.app as app_module

    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    watchlist = WatchStore(tmp_path / "watchlist.db")
    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)
    monkeypatch.setattr(app_module, "WatchStore", lambda: watchlist)
    return history, graph, cache, watchlist


def test_cli_watch_add_list_show_remove(monkeypatch, tmp_path, capsys):
    _history, _graph, _cache, watchlist = _setup_stores(monkeypatch, tmp_path)

    code = main(["--no-color", "watch", "list"])
    assert code == 0
    assert "No watches configured" in capsys.readouterr().out

    code = main(
        [
            "--no-color",
            "watch",
            "add",
            "alice",
            "-p",
            "GitHub",
            "-c",
            "development",
            "--every",
            "1d",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["username"] == "alice"
    assert payload["platforms"] == ["github"]
    assert payload["categories"] == ["development"]
    assert payload["interval"] == "1d"
    assert payload["interval_seconds"] == 86400
    assert payload["updated"] is False
    assert payload["due"] is True
    assert payload["last_run_at"] is None
    watch_id = payload["id"]

    code = main(["--no-color", "watch", "add", "alice", "--every", "12h", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["id"] == watch_id
    assert payload["interval"] == "12h"
    assert payload["updated"] is True
    assert payload["platforms"] == []
    assert watch_id == watchlist.get("alice")["id"]

    code = main(["--no-color", "watch", "add", "bob", "--every", "5s"])
    assert code == 2
    capsys.readouterr()
    code = main(["--no-color", "watch", "add", "bob", "-p", "no-such-platform"])
    assert code == 2
    capsys.readouterr()
    code = main(["--no-color", "watch", "add", "bob", "-c", "no-such-category"])
    assert code == 2
    capsys.readouterr()

    code = main(["--no-color", "watch", "list"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Watchlist" in out
    assert "alice" in out
    assert "12h" in out
    assert "Total: 1" in out

    code = main(["--no-color", "watch", "list", "--json"])
    assert code == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1
    assert rows[0]["username"] == "alice"
    assert rows[0]["interval"] == "12h"
    assert rows[0]["due"] is True
    assert rows[0]["change_counts"] == {"added": 0, "removed": 0, "changed": 0}

    code = main(["--no-color", "watch", "show", "alice"])
    assert code == 0
    shown = capsys.readouterr().out
    assert "Username:      alice" in shown
    assert "Every:         12h" in shown
    assert "Filters:       all platforms" in shown
    assert "Baseline:      0 found" in shown
    assert "never" in shown

    code = main(["--no-color", "watch", "show", "nobody"])
    assert code == 2
    capsys.readouterr()

    code = main(["--no-color", "watch", "remove", "alice"])
    assert code == 0
    assert "Watch removed: alice" in capsys.readouterr().out
    code = main(["--no-color", "watch", "remove", "alice"])
    assert code == 2


def test_cli_watch_run_baseline_and_change_detection(monkeypatch, tmp_path, capsys):
    _history, _graph, _cache, _watchlist = _setup_stores(monkeypatch, tmp_path)
    scans = [
        _investigation(
            "inv-1",
            "alice",
            [
                _result("alice", "github"),
                _result("alice", "reddit", confidence=Confidence.MEDIUM, category="social"),
                _result("alice", "twitter", status=MatchStatus.NOT_FOUND, category="social"),
            ],
        ),
        _investigation(
            "inv-2",
            "alice",
            [
                _result("alice", "github", confidence=Confidence.MEDIUM),
                _result("alice", "gitlab", url="https://gitlab.com/alice"),
            ],
        ),
        _investigation(
            "inv-3",
            "alice",
            [
                _result("alice", "github", confidence=Confidence.MEDIUM),
                _result("alice", "gitlab", url="https://gitlab.com/alice"),
            ],
        ),
        _investigation(
            "inv-4",
            "alice",
            [
                _result("alice", "github", confidence=Confidence.MEDIUM),
                _result("alice", "gitlab", url="https://gitlab.com/alice"),
                _result("alice", "twitter", category="social"),
            ],
        ),
    ]
    calls: list[dict] = []

    def fake_scan(self, usernames, **kwargs):
        calls.append({"usernames": list(usernames), **kwargs})
        return scans.pop(0), {}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)

    code = main(["--no-color", "watch", "add", "alice", "-p", "github", "--every", "1h"])
    assert code == 0
    capsys.readouterr()

    code = main(["--no-color", "watch", "run", "alice"])
    assert code == 0
    out = capsys.readouterr().out
    assert "alice: baseline established (2 found, investigation inv-1)" in out
    assert calls[0]["usernames"] == ["alice"]
    assert calls[0]["platforms"] == ["github"]
    assert calls[0]["save_history"] is True

    code = main(["--no-color", "watch", "run", "alice", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload) == 1
    result = payload[0]
    assert result["first_run"] is False
    assert result["has_changes"] is True
    assert result["found"] == 2
    assert result["previous_found"] == 2
    assert result["investigation_id"] == "inv-2"
    assert [item["provider_id"] for item in result["added"]] == ["gitlab"]
    assert [item["provider_id"] for item in result["removed"]] == ["reddit"]
    assert [item["provider_id"] for item in result["changed"]] == ["github"]
    assert result["changed"][0]["old"]["confidence"] == "high"
    assert result["changed"][0]["new"]["confidence"] == "medium"
    assert result["error"] is None

    code = main(["--no-color", "watch", "run"])
    assert code == 0
    out = capsys.readouterr().out
    assert "alice: 2 found (+0 new, -0 removed, ~0 changed) [investigation inv-3]" in out
    assert "no changes" in out

    code = main(["--no-color", "watch", "run", "--due"])
    assert code == 0
    assert "No watches due." in capsys.readouterr().out

    code = main(["--no-color", "watch", "run", "--due", "--json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out) == []

    code = main(["--no-color", "watch", "run", "alice", "--fail-on-change"])
    assert code == 3
    out = capsys.readouterr().out
    assert "alice: 3 found (+1 new, -0 removed, ~0 changed) [investigation inv-4]" in out
    assert "+ Twitter (twitter) https://twitter.example/alice [high]" in out

    code = main(["--no-color", "watch", "show", "alice"])
    assert code == 0
    shown = capsys.readouterr().out
    assert "Baseline:      3 found" in shown
    assert "Last change:   +1 new, -0 removed, ~0 changed" in shown
    assert "Investigation: inv-4" in shown

    code = main(["--no-color", "watch", "run", "nobody"])
    assert code == 2


def test_cli_watch_run_errors_continue_and_show_in_list(monkeypatch, tmp_path, capsys):
    _history, _graph, _cache, _watchlist = _setup_stores(monkeypatch, tmp_path)

    def fake_scan(self, usernames, **kwargs):
        if usernames[0] == "bad":
            raise ValidationError("No platforms matched the selected filters.")
        return _investigation("inv-good", "good", [_result("good", "github")]), {}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)

    assert main(["--no-color", "watch", "add", "bad", "-p", "github"]) == 0
    assert main(["--no-color", "watch", "add", "good", "-p", "github"]) == 0
    capsys.readouterr()

    code = main(["--no-color", "watch", "run"])
    assert code == 1
    out = capsys.readouterr().out
    assert "bad: No platforms matched the selected filters." in out
    assert "good: baseline established (1 found, investigation inv-good)" in out

    code = main(["--no-color", "watch", "run", "--json"])
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    by_name = {item["username"]: item for item in payload}
    assert by_name["bad"]["error"] == "No platforms matched the selected filters."
    assert by_name["bad"]["investigation_id"] is None
    assert by_name["good"]["error"] is None
    assert by_name["good"]["first_run"] is False
    assert by_name["good"]["has_changes"] is False

    code = main(["--no-color", "watch", "list"])
    assert code == 0
    listed = capsys.readouterr().out
    assert "! bad: No platforms matched the selected filters." in listed
    assert "bad" in listed and "good" in listed


def test_cli_watch_history_json_and_table(monkeypatch, tmp_path, capsys):
    _history, _graph, _cache, _watchlist = _setup_stores(monkeypatch, tmp_path)
    scans = [
        _investigation("inv-1", "alice", [_result("alice", "github")]),
        _investigation(
            "inv-2",
            "alice",
            [_result("alice", "github"), _result("alice", "gitlab")],
        ),
    ]

    def fake_scan(self, usernames, **kwargs):
        return scans.pop(0), {}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    assert main(["--no-color", "watch", "add", "alice", "-p", "github"]) == 0
    capsys.readouterr()
    assert main(["--no-color", "watch", "run", "alice"]) == 0
    capsys.readouterr()
    assert main(["--no-color", "watch", "run", "alice"]) == 0
    capsys.readouterr()

    code = main(["--no-color", "watch", "history", "--json"])
    assert code == 0
    runs = json.loads(capsys.readouterr().out)
    assert [run["investigation_id"] for run in runs] == ["inv-2", "inv-1"]
    assert runs[0]["username"] == "alice"
    assert runs[0]["first_run"] is False
    assert runs[0]["has_changes"] is True
    assert runs[0]["added"] == 1
    assert runs[0]["change"]["added"][0]["provider_id"] == "gitlab"
    assert runs[1]["first_run"] is True
    assert runs[1]["found"] == 1

    code = main(["--no-color", "watch", "history", "alice"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Watch history" in out
    assert "+1 -0 ~0" in out
    assert "baseline" in out
    assert "Total: 2" in out

    code = main(["--no-color", "watch", "history", "alice", "--limit", "1", "--json"])
    assert code == 0
    assert len(json.loads(capsys.readouterr().out)) == 1

    code = main(["--no-color", "watch", "history", "nobody"])
    assert code == 0
    assert "No watch runs recorded for nobody." in capsys.readouterr().out


def test_shell_watch_slash_routes_to_cli(tmp_path):
    app = UnforgottenApp(
        AppConfig(),
        history=HistoryStore(tmp_path / "history.db"),
        cache=CacheStore(tmp_path / "cache.db"),
        graph=GraphStore(tmp_path / "graph.db"),
        watchlist=WatchStore(tmp_path / "watchlist.db"),
    )
    calls: list[list[str]] = []

    def fake_cli(argv: list[str]) -> int:
        calls.append(argv)
        return 0

    buffer = io.StringIO()
    shell = UnforgottenShell(
        app,
        Console(file=buffer, no_color=True, force_terminal=False, width=100),
        no_color=True,
        animate=False,
        read_line_fn=lambda _placeholder: None,
        cli_main=fake_cli,
    )
    assert shell.handle_line("/watch") is True
    assert shell.handle_line("/watch run alice --due") is True
    assert shell.handle_line("watch add bob -p github") is True
    assert calls == [
        ["--no-color", "watch", "list"],
        ["--no-color", "watch", "run", "alice", "--due"],
        ["--no-color", "watch", "add", "bob", "-p", "github"],
    ]


def test_cli_watch_run_webhooks(monkeypatch, tmp_path, capsys):
    import unforgotten.core.webhooks as webhooks_module

    _history, _graph, _cache, _watchlist = _setup_stores(monkeypatch, tmp_path)
    monkeypatch.delenv("UNFORGOTTEN_WEBHOOK_SECRET", raising=False)
    scans = [
        _investigation("inv-1", "alice", [_result("alice", "github")]),
        _investigation(
            "inv-2",
            "alice",
            [_result("alice", "github"), _result("alice", "gitlab")],
        ),
        _investigation(
            "inv-3",
            "alice",
            [_result("alice", "github"), _result("alice", "gitlab")],
        ),
        _investigation(
            "inv-4",
            "alice",
            [_result("alice", "github"), _result("alice", "gitlab")],
        ),
        _investigation(
            "inv-5",
            "alice",
            [_result("alice", "github"), _result("alice", "gitlab")],
        ),
        _investigation(
            "inv-6",
            "alice",
            [_result("alice", "github"), _result("alice", "gitlab")],
        ),
    ]

    def fake_scan(self, usernames, **kwargs):
        return scans.pop(0), {}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    deliveries: list[dict] = []

    def fake_deliver(urls, payload, *, timeout=5.0, secret=None, retries=0):
        deliveries.append(
            {
                "urls": list(urls),
                "payload": payload,
                "timeout": timeout,
                "secret": secret,
                "retries": retries,
            }
        )
        return [{"url": url, "ok": True, "status": 200, "error": None} for url in urls]

    monkeypatch.setattr(webhooks_module, "deliver_webhooks", fake_deliver)

    assert main(["--no-color", "watch", "add", "alice", "-p", "github"]) == 0
    capsys.readouterr()

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--webhook",
            "https://hooks.example.test/one",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"results", "webhooks"}
    assert payload["webhooks"] == []
    assert payload["results"][0]["first_run"] is True
    assert deliveries == []

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--webhook",
            "https://hooks.example.test/one",
            "--webhook",
            "https://hooks.example.test/two",
            "--webhook-secret",
            "s3cret",
            "--webhook-timeout",
            "0",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["webhooks"]) == 2
    assert [item["ok"] for item in payload["webhooks"]] == [True, True]
    assert len(deliveries) == 1
    delivery = deliveries[0]
    assert delivery["urls"] == ["https://hooks.example.test/one", "https://hooks.example.test/two"]
    assert delivery["secret"] == "s3cret"
    assert delivery["timeout"] == 0.5
    assert delivery["payload"]["event"] == "watch.run"
    assert delivery["payload"]["changed"] is True
    assert delivery["payload"]["failed"] is False
    assert delivery["payload"]["total"] == 1
    assert delivery["payload"]["results"][0]["investigation_id"] == "inv-2"

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--webhook",
            "https://hooks.example.test/one",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Webhook skipped: no watch changes or errors." in out
    assert len(deliveries) == 1

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--webhook",
            "https://hooks.example.test/one",
            "--webhook-event",
            "always",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Webhook delivered: https://hooks.example.test/one (HTTP 200)" in out
    assert len(deliveries) == 2
    assert deliveries[1]["payload"]["changed"] is False
    assert deliveries[1]["secret"] is None
    assert deliveries[1]["retries"] == 0

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--webhook",
            "https://hooks.example.test/one",
            "--webhook-event",
            "always",
            "--webhook-retries",
            "9",
            "--json",
        ]
    )
    assert code == 0
    capsys.readouterr()
    assert len(deliveries) == 3
    assert deliveries[2]["retries"] == 5

    monkeypatch.setenv("UNFORGOTTEN_WEBHOOK_SECRET", "envsecret")
    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--webhook",
            "https://hooks.example.test/one",
            "--webhook-event",
            "always",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["webhooks"]) == 1
    assert deliveries[3]["secret"] == "envsecret"

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--webhook",
            "ftp://hooks.example.test/one",
        ]
    )
    assert code == 2
    captured = capsys.readouterr()
    assert "Webhook URL must start with http:// or https://" in captured.out + captured.err

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--webhook",
            "https://hooks.example.test/one",
            "--webhook-timeout",
            "nan",
        ]
    )
    assert code == 2
    captured = capsys.readouterr()
    assert "Invalid webhook timeout" in captured.out + captured.err

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--webhook",
            "https://hooks.example.test/one",
            "--webhook-retries",
            "-1",
        ]
    )
    assert code == 2
    captured = capsys.readouterr()
    assert "Webhook retries must be zero or positive." in captured.out + captured.err
    assert scans == []


def test_cli_watch_run_lock_skips_overlap_and_recovers_stale(monkeypatch, tmp_path, capsys):
    import json
    import time

    _history, _graph, _cache, watchlist = _setup_stores(monkeypatch, tmp_path)
    calls: list[list[str]] = []

    def fake_scan(self, usernames, **kwargs):
        calls.append(list(usernames))
        return (
            _investigation(
                f"inv-{len(calls)}",
                "alice",
                [_result("alice", "github")],
            ),
            {},
        )

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    assert main(["--no-color", "watch", "add", "alice", "-p", "github"]) == 0
    capsys.readouterr()

    lock_path = tmp_path / "custom.lock"
    lock_path.write_text(json.dumps({"pid": 4242, "started_at": "2026-01-01T00:00:00+00:00"}))
    capsys.readouterr()

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--lock-file",
            str(lock_path),
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == {
        "skipped": True,
        "reason": "locked",
        "lock_file": str(lock_path),
        "pid": 4242,
        "started_at": "2026-01-01T00:00:00+00:00",
    }
    assert calls == []
    assert lock_path.exists()

    code = main(["--no-color", "watch", "run", "alice", "--lock-file", str(lock_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "Watch run skipped: lock is held by PID 4242" in out
    assert calls == []

    old = time.time() - 7200
    import os

    os.utime(lock_path, (old, old))
    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--lock-file",
            str(lock_path),
            "--lock-stale",
            "60",
        ]
    )
    assert code == 0
    capsys.readouterr()
    assert calls == [["alice"]]
    assert not lock_path.exists()

    default_lock = watchlist.path.parent / "watch-run.lock"
    code = main(["--no-color", "watch", "run", "alice", "--lock", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["username"] == "alice"
    assert not default_lock.exists()
    assert len(calls) == 2

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--lock",
            "--lock-stale",
            "0",
        ]
    )
    assert code == 2
    captured = capsys.readouterr()
    assert "Lock stale time must be a finite number >= 1 second." in captured.out + captured.err
    assert calls == [["alice"], ["alice"]]

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--lock",
            "--lock-stale",
            "nan",
        ]
    )
    assert code == 2
    capsys.readouterr()
    assert calls == [["alice"], ["alice"]]
