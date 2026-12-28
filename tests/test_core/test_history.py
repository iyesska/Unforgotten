from __future__ import annotations

import sqlite3

import pytest

from unforgotten.core.models import (
    Confidence,
    Investigation,
    MatchStatus,
    QueryMethod,
    ScanResult,
    UsernameScan,
)
from unforgotten.storage.history import HistoryStore


def _investigation() -> Investigation:
    investigation = Investigation(
        id="inv1",
        usernames=["alice"],
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
        duration_ms=1000,
    )
    investigation.scans.append(
        UsernameScan(
            username="alice",
            results=[
                ScanResult(
                    username="alice",
                    provider_id="github",
                    provider_name="GitHub",
                    category="development",
                    site_url="https://github.com",
                    profile_url="https://github.com/alice",
                    status=MatchStatus.FOUND,
                    confidence=Confidence.HIGH,
                    reason="HTTP 200 response.",
                    evidence="",
                    method=QueryMethod.STATUS_CODE,
                    http_status=200,
                    elapsed_ms=10,
                )
            ],
        )
    )
    return investigation


def test_history_roundtrip_and_connections_closed(tmp_path, monkeypatch):
    opened: list[sqlite3.Connection] = []
    real_connect = sqlite3.connect

    def tracking_connect(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracking_connect)

    store = HistoryStore(tmp_path / "history.db")
    store.save(_investigation())
    record = store.get("inv1")
    assert record is not None
    assert record["id"] == "inv1"
    assert len(store.list()) == 1
    assert store.latest()["id"] == "inv1"
    assert store.clear() == 1

    assert opened
    for conn in opened:
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")


def test_history_all_investigations_returns_full_records(tmp_path):
    store = HistoryStore(tmp_path / "history.db")
    store.save(_investigation())
    inv2 = _investigation()
    inv2.id = "inv2"
    inv2.usernames = ["bob"]
    inv2.scans[0].username = "bob"
    inv2.scans[0].results[0].username = "bob"
    inv2.scans[0].results[0].profile_url = "https://github.com/bob"
    store.save(inv2)

    items = store.all_investigations()
    assert [item["id"] for item in items] == ["inv1", "inv2"]
    assert items[0]["scans"][0]["results"][0]["provider_id"] == "github"


def _investigation_with_statuses(inv_id: str, statuses: dict[str, MatchStatus]) -> Investigation:
    results = []
    for provider_id, status in statuses.items():
        results.append(
            ScanResult(
                username="alice",
                provider_id=provider_id,
                provider_name=provider_id.capitalize(),
                category="development",
                site_url=f"https://{provider_id}.example",
                profile_url=f"https://{provider_id}.example/alice",
                status=status,
                confidence=Confidence.HIGH if status == MatchStatus.FOUND else Confidence.NONE,
                reason="test",
                evidence="",
                method=QueryMethod.STATUS_CODE,
                http_status=200 if status == MatchStatus.FOUND else 404,
                elapsed_ms=5,
                checked_at="2026-01-01T00:00:00+00:00",
            )
        )
    investigation = Investigation(
        id=inv_id,
        usernames=["alice"],
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:02+00:00",
        duration_ms=2000,
    )
    investigation.scans.append(UsernameScan(username="alice", results=results))
    return investigation


def test_history_diff_tracks_added_removed_and_changed(tmp_path):
    store = HistoryStore(tmp_path / "history.db")
    store.save(
        _investigation_with_statuses(
            "old",
            {
                "github": MatchStatus.FOUND,
                "gitlab": MatchStatus.NOT_FOUND,
                "reddit": MatchStatus.NOT_FOUND,
            },
        )
    )
    store.save(
        _investigation_with_statuses(
            "new",
            {
                "github": MatchStatus.NOT_FOUND,
                "gitlab": MatchStatus.NOT_FOUND,
                "mastodon": MatchStatus.FOUND,
            },
        )
    )

    diff = store.diff("old", "new")
    assert diff is not None
    assert diff["old_id"] == "old"
    assert diff["new_id"] == "new"
    assert [(c["provider_id"], c["old_status"], c["new_status"]) for c in diff["changed"]] == [
        ("github", "found", "not_found")
    ]
    assert [(c["provider_id"], c["new_status"]) for c in diff["added"]] == [("mastodon", "found")]
    assert [(c["provider_id"], c["old_status"]) for c in diff["removed"]] == [
        ("reddit", "not_found")
    ]
    assert diff["unchanged"] == 1
    assert store.diff("old", "missing") is None
