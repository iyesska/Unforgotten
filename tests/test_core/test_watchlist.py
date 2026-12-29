from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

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
from unforgotten.core.watchlist import (
    DEFAULT_INTERVAL_SECONDS,
    change_counts,
    diff_snapshots,
    format_interval,
    found_snapshot,
    is_watch_due,
    normalize_watch_filters,
    parse_interval,
    run_watch,
    run_watches,
    watch_next_run_at,
)
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.history import HistoryStore
from unforgotten.storage.watchlist import WatchStore


def _result(
    provider_id: str,
    *,
    username: str = "alice",
    status: MatchStatus = MatchStatus.FOUND,
    confidence: Confidence = Confidence.HIGH,
    url: str | None = None,
    category: str = "development",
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
        reason="test",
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


def _app(tmp_path) -> UnforgottenApp:
    return UnforgottenApp(
        AppConfig(),
        history=HistoryStore(tmp_path / "history.db"),
        cache=CacheStore(tmp_path / "cache.db"),
        graph=GraphStore(tmp_path / "graph.db"),
        watchlist=WatchStore(tmp_path / "watchlist.db"),
    )


def test_parse_and_format_interval():
    assert parse_interval(None) == DEFAULT_INTERVAL_SECONDS
    assert parse_interval("30m") == 1800
    assert parse_interval("6h") == 21600
    assert parse_interval("1d") == 86400
    assert parse_interval(" 2H ") == 7200
    assert parse_interval("90") == 90
    assert parse_interval("120s") == 120
    for bad in ("abc", "0m", "30s", "-5m", "1w"):
        with pytest.raises(ValidationError):
            parse_interval(bad)
    assert format_interval(21600) == "6h"
    assert format_interval(86400) == "1d"
    assert format_interval(5400) == "90m"
    assert format_interval(90) == "90s"
    assert format_interval(1800) == "30m"


def test_found_snapshot_and_diff():
    inv = _investigation(
        "inv-1",
        "alice",
        [
            _result("github", url="https://github.com/alice"),
            _result("reddit", confidence=Confidence.MEDIUM, category="social"),
            _result("twitter", status=MatchStatus.NOT_FOUND),
            _result("other", username="bob"),
        ],
    )
    snapshot = found_snapshot(inv, "ALICE")
    assert set(snapshot) == {"github", "reddit"}
    assert snapshot["github"]["profile_url"] == "https://github.com/alice"
    assert snapshot["github"]["confidence"] == "high"
    assert snapshot["reddit"]["category"] == "social"

    baseline = {
        "github": {
            "provider_name": "Github",
            "profile_url": "https://github.com/alice",
            "confidence": "high",
            "category": "development",
        },
        "reddit": {
            "provider_name": "Reddit",
            "profile_url": "https://reddit.example/alice",
            "confidence": "low",
            "category": "social",
        },
        "twitter": {
            "provider_name": "Twitter",
            "profile_url": "https://twitter.example/alice",
            "confidence": "high",
            "category": "social",
        },
    }
    current = {
        "github": {
            "provider_name": "Github",
            "profile_url": "https://github.com/alice",
            "confidence": "high",
            "category": "development",
        },
        "reddit": {
            "provider_name": "Reddit",
            "profile_url": "https://reddit.example/alice",
            "confidence": "medium",
            "category": "social",
        },
        "gitlab": {
            "provider_name": "Gitlab",
            "profile_url": "https://gitlab.example/alice",
            "confidence": "high",
            "category": "development",
        },
    }
    diff = diff_snapshots(baseline, current)
    assert [item["provider_id"] for item in diff["added"]] == ["gitlab"]
    assert [item["provider_id"] for item in diff["removed"]] == ["twitter"]
    assert [item["provider_id"] for item in diff["changed"]] == ["reddit"]
    assert diff["changed"][0]["old"]["confidence"] == "low"
    assert diff["changed"][0]["new"]["confidence"] == "medium"
    assert diff["unchanged"] == 1
    assert change_counts(diff) == {"added": 1, "removed": 1, "changed": 1}
    empty = diff_snapshots(None, {})
    assert change_counts(empty) == {"added": 0, "removed": 0, "changed": 0}
    assert empty["unchanged"] == 0


def test_watch_due_scheduling():
    run_at = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    watch = {"last_run_at": None, "interval_seconds": 3600}
    assert is_watch_due(watch, now=run_at) is True
    assert watch_next_run_at(watch) is None

    watch["last_run_at"] = run_at.isoformat()
    assert watch_next_run_at(watch) == (run_at + timedelta(hours=1)).isoformat()
    assert is_watch_due(watch, now=run_at + timedelta(minutes=30)) is False
    assert is_watch_due(watch, now=run_at + timedelta(hours=1)) is True
    assert is_watch_due(watch, now=run_at + timedelta(hours=2)) is True


def test_watch_store_crud_and_baseline_preservation(tmp_path):
    store = WatchStore(tmp_path / "watchlist.db")
    watch = store.add(
        "Alice",
        platforms=["github", "github", "reddit"],
        categories=["development"],
        interval_seconds=3600,
    )
    assert watch["username"] == "Alice"
    assert watch["platforms"] == ["github", "reddit"]
    assert watch["categories"] == ["development"]
    assert watch["baseline"] is None
    assert watch["last_run_at"] is None
    assert store.get("alice") is not None
    assert store.get("ALICE")["id"] == watch["id"]

    store.record_run(
        watch["id"],
        investigation_id="inv-1",
        found_count=1,
        baseline={
            "github": {
                "provider_name": "Github",
                "profile_url": None,
                "confidence": "high",
                "category": "development",
            }
        },
        change=None,
        run_at="2026-01-01T00:00:00+00:00",
    )
    store.record_error(watch["id"], "boom")
    failed = store.get("alice")
    assert failed["last_error"] == "boom"
    assert failed["baseline"]["github"]["confidence"] == "high"

    updated = store.add("alice", platforms=["gitlab"], interval_seconds=7200)
    assert updated["id"] == watch["id"]
    assert updated["platforms"] == ["gitlab"]
    assert updated["interval_seconds"] == 7200
    assert updated["baseline"]["github"]["confidence"] == "high"
    assert updated["last_investigation_id"] == "inv-1"

    store.record_run(
        watch["id"],
        investigation_id="inv-2",
        found_count=0,
        baseline={},
        change={"added": [], "removed": [], "changed": [], "unchanged": 0},
    )
    clean = store.get("alice")
    assert clean["last_error"] is None
    assert clean["last_change"] == {"added": [], "removed": [], "changed": [], "unchanged": 0}

    assert [item["username"] for item in store.list()] == ["Alice"]
    assert store.remove("ALICE") is True
    assert store.remove("alice") is False
    assert store.list() == []
    with pytest.raises(ValidationError):
        store.add("  ")
    with pytest.raises(ValidationError):
        store.add("alice", interval_seconds=10)
    store.add("bob")
    assert store.clear() == 1
    assert store.list() == []


def test_watch_store_history_and_error_rows(tmp_path):
    store = WatchStore(tmp_path / "watchlist.db")
    watch = store.add("alice", platforms=["github"], interval_seconds=3600)
    store.record_run(
        watch["id"],
        investigation_id="inv-1",
        found_count=2,
        baseline={"github": {}, "reddit": {}},
        change=None,
        run_at="2026-01-01T00:00:00+00:00",
    )
    store.record_run(
        watch["id"],
        investigation_id="inv-2",
        found_count=3,
        baseline={"github": {}, "reddit": {}, "gitlab": {}},
        change={
            "added": [{"provider_id": "gitlab"}],
            "removed": [{"provider_id": "reddit"}],
            "changed": [
                {
                    "provider_id": "github",
                    "old": {"confidence": "high"},
                    "new": {"confidence": "low"},
                }
            ],
            "unchanged": 0,
        },
        run_at="2026-01-01T01:00:00+00:00",
    )
    store.record_error(watch["id"], "boom")

    runs = store.history("alice")
    assert [run["investigation_id"] for run in runs] == [None, "inv-2", "inv-1"]
    assert runs[0]["error"] == "boom"
    assert runs[0]["first_run"] is False
    assert runs[0]["has_changes"] is False
    assert runs[1]["added"] == 1
    assert runs[1]["removed"] == 1
    assert runs[1]["changed"] == 1
    assert runs[1]["unchanged"] == 0
    assert runs[1]["has_changes"] is True
    assert runs[1]["change"]["added"][0]["provider_id"] == "gitlab"
    assert runs[2]["first_run"] is True
    assert runs[2]["found"] == 2
    assert runs[2]["has_changes"] is False
    assert store.history("ALICE", limit=1) == runs[:1]
    assert store.history("bob") == []

    store.add("bob")
    assert len(store.history()) == 3
    assert store.clear() == 2
    assert store.history() == []


def test_run_watch_first_run_and_change_detection(tmp_path):
    app = _app(tmp_path)
    calls: list[dict] = []
    scans = [
        _investigation(
            "inv-1",
            "alice",
            [
                _result("github"),
                _result("reddit", confidence=Confidence.MEDIUM, category="social"),
                _result("twitter", status=MatchStatus.NOT_FOUND, category="social"),
            ],
        ),
        _investigation(
            "inv-2",
            "alice",
            [
                _result("github", confidence=Confidence.LOW),
                _result("gitlab", url="https://gitlab.com/alice"),
            ],
        ),
        _investigation(
            "inv-3",
            "alice",
            [
                _result("github", confidence=Confidence.LOW),
                _result("gitlab", url="https://gitlab.com/alice"),
            ],
        ),
    ]

    def fake_scan(usernames, **kwargs):
        calls.append({"usernames": list(usernames), **kwargs})
        return scans.pop(0), {}

    app.scan = fake_scan  # type: ignore[method-assign]
    watch = app.watchlist.add("alice", platforms=["github", "reddit"], interval_seconds=3600)

    first = run_watch(app, watch)
    assert first["first_run"] is True
    assert first["has_changes"] is False
    assert first["found"] == 2
    assert first["investigation_id"] == "inv-1"
    assert first["error"] is None
    assert calls[0]["platforms"] == ["github", "reddit"]
    assert calls[0]["save_history"] is True
    stored = app.watchlist.get("alice")
    assert stored["last_investigation_id"] == "inv-1"
    assert stored["last_found_count"] == 2
    assert set(stored["baseline"]) == {"github", "reddit"}
    assert stored["last_change"] is None

    second = run_watch(app, stored)
    assert second["first_run"] is False
    assert second["has_changes"] is True
    assert [item["provider_id"] for item in second["added"]] == ["gitlab"]
    assert [item["provider_id"] for item in second["removed"]] == ["reddit"]
    assert [item["provider_id"] for item in second["changed"]] == ["github"]
    assert second["changed"][0]["old"]["confidence"] == "high"
    assert second["changed"][0]["new"]["confidence"] == "low"
    assert second["unchanged"] == 0
    stored = app.watchlist.get("alice")
    assert stored["last_found_count"] == 2
    assert stored["last_change"]["changed"][0]["provider_id"] == "github"

    third = run_watch(app, stored)
    assert third["has_changes"] is False
    assert third["unchanged"] == 2
    assert third["found"] == 2


def test_run_watch_error_is_recorded_and_batch_continues(tmp_path):
    app = _app(tmp_path)

    def fake_scan(usernames, **kwargs):
        if usernames[0] == "bad":
            raise ValidationError("No platforms matched the selected filters.")
        return _investigation("inv-ok", "good", [_result("github", username="good")]), {}

    app.scan = fake_scan  # type: ignore[method-assign]
    bad = app.watchlist.add("bad", platforms=["nope"])
    good = app.watchlist.add("good", platforms=["github"])

    results = run_watches(app, [bad, good])
    assert results[0]["username"] == "bad"
    assert results[0]["error"] == "No platforms matched the selected filters."
    assert results[0]["investigation_id"] is None
    assert results[0]["has_changes"] is False
    assert results[1]["username"] == "good"
    assert results[1]["error"] is None
    assert results[1]["investigation_id"] == "inv-ok"

    assert app.watchlist.get("bad")["last_error"].startswith("No platforms matched")
    assert app.watchlist.get("bad")["last_run_at"] is None
    assert app.watchlist.get("good")["last_error"] is None
    assert app.watchlist.get("good")["last_found_count"] == 1


def test_normalize_watch_filters(tmp_path):
    app = _app(tmp_path)
    filters = normalize_watch_filters(
        app,
        platforms=["GitHub", "reddit", "github"],
        categories=["Development", "social"],
        exclude_platforms=["GitHub"],
        exclude_categories=["gaming"],
    )
    assert filters["platforms"] == ["github", "reddit"]
    assert filters["categories"] == ["development", "social"]
    assert filters["exclude_platforms"] == ["github"]
    assert filters["exclude_categories"] == ["gaming"]

    with pytest.raises(ValidationError):
        normalize_watch_filters(app, platforms=["does-not-exist"])
    with pytest.raises(ValidationError):
        normalize_watch_filters(app, categories=["not-a-category"])
