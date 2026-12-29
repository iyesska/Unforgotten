from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from unforgotten.core.models import Confidence, MatchStatus, QueryMethod, ScanResult
from unforgotten.storage.cache import CacheStore


def _result(username: str = "alice") -> ScanResult:
    return ScanResult(
        username=username,
        provider_id="github",
        provider_name="GitHub",
        category="development",
        site_url="https://github.com",
        profile_url=f"https://github.com/{username}",
        status=MatchStatus.FOUND,
        confidence=Confidence.HIGH,
        reason="HTTP 200 response.",
        evidence="",
        method=QueryMethod.JSON_MARKERS,
        http_status=200,
        elapsed_ms=10,
    )


def test_cache_ignores_and_drops_unreadable_payloads(tmp_path):
    store = CacheStore(tmp_path / "cache.db")
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat()
    with sqlite3.connect(store.path) as conn:
        for key, payload in (
            ("legacy:alice", '{"username": "alice"}'),
            ("broken:alice", "not-json"),
            ("list:alice", "[1, 2]"),
        ):
            conn.execute(
                "INSERT INTO scan_cache(cache_key, payload, expires_at) VALUES (?, ?, ?)",
                (key, payload, expires_at),
            )

    for key in ("legacy:alice", "broken:alice", "list:alice"):
        assert store.get(key) is None
    assert store.stats()["total"] == 0


def test_cache_connections_are_closed(tmp_path, monkeypatch):
    opened: list[sqlite3.Connection] = []
    real_connect = sqlite3.connect

    def tracking_connect(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracking_connect)

    store = CacheStore(tmp_path / "cache.db")
    store.set("k", _result(), ttl_seconds=60)
    assert store.get("k") is not None
    store.stats()
    store.clear()

    assert opened
    for conn in opened:
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")


def test_cache_enrichment_roundtrip_and_stats(tmp_path):
    store = CacheStore(tmp_path / "cache.db")
    payload = {"domain": "example.com", "records": [{"type": "A", "value": "1.2.3.4"}]}
    assert store.get_enrichment("example.com") is None
    store.set_enrichment("Example.COM", payload, ttl_seconds=60)
    assert store.get_enrichment("example.com") == payload
    assert store.stats() == {"total": 1, "valid": 1, "expired": 0}

    store.set("github:alice", _result(), ttl_seconds=60)
    assert store.stats() == {"total": 2, "valid": 2, "expired": 0}
    store.set_enrichment("example.com", {"domain": "example.com", "records": []}, ttl_seconds=60)
    assert store.get_enrichment("example.com")["records"] == []
    assert store.stats()["total"] == 2

    expired_at = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    with sqlite3.connect(store.path) as conn:
        conn.execute(
            "UPDATE enrichment_cache SET expires_at = ? WHERE domain = ?",
            (expired_at, "example.com"),
        )
    assert store.get_enrichment("example.com") is None
    assert store.stats() == {"total": 1, "valid": 1, "expired": 0}

    assert store.clear() == 1
    assert store.stats() == {"total": 0, "valid": 0, "expired": 0}


def test_cache_stats_counts_valid_and_expired_entries(tmp_path):
    store = CacheStore(tmp_path / "cache.db")
    store.set("github:alice", _result(), ttl_seconds=60)
    assert store.stats() == {"total": 1, "valid": 1, "expired": 0}

    expired_at = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    with sqlite3.connect(store.path) as conn:
        conn.execute(
            "INSERT INTO scan_cache(cache_key, payload, expires_at) VALUES (?, ?, ?)",
            ("old:alice", "{}", expired_at),
        )
    assert store.stats() == {"total": 2, "valid": 1, "expired": 1}

    cached = store.get("github:alice")
    assert cached is not None
    assert cached.username == "alice"
    # Expired rows are dropped lazily on read and by the next stats call.
    assert store.get("old:alice") is None
    assert store.stats() == {"total": 1, "valid": 1, "expired": 0}
