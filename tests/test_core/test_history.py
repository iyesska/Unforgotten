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
