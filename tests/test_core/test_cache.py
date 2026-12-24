from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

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
