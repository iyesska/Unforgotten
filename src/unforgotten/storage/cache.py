from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from unforgotten.config.paths import get_paths
from unforgotten.core.models import Confidence, MatchStatus, QueryMethod, ScanResult
from unforgotten.utils.logging import get_logger

logger = get_logger(__name__)


class CacheStore:
    """SQLite-backed cache for scan results."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or get_paths().cache_db
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _ensure(self) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scan_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_scan_cache_expires ON scan_cache(expires_at)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS enrichment_cache (
                    domain TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_enrichment_cache_expires "
                "ON enrichment_cache(expires_at)"
            )

    def get(self, key: str) -> ScanResult | None:
        now = datetime.now(timezone.utc)
        with self._connection() as conn:
            row = conn.execute(
                "SELECT payload, expires_at FROM scan_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            try:
                expires_at = datetime.fromisoformat(row["expires_at"])
            except (TypeError, ValueError):
                conn.execute("DELETE FROM scan_cache WHERE cache_key = ?", (key,))
                return None
            if expires_at <= now:
                conn.execute("DELETE FROM scan_cache WHERE cache_key = ?", (key,))
                return None
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                conn.execute("DELETE FROM scan_cache WHERE cache_key = ?", (key,))
                return None
            if not isinstance(payload, dict):
                conn.execute("DELETE FROM scan_cache WHERE cache_key = ?", (key,))
                return None
            try:
                return self._decode(payload)
            except (KeyError, TypeError, ValueError):
                conn.execute("DELETE FROM scan_cache WHERE cache_key = ?", (key,))
                return None

    def set(self, key: str, result: ScanResult, *, ttl_seconds: int) -> None:
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(1, ttl_seconds))
        payload = json.dumps(result.to_dict(), ensure_ascii=False)
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO scan_cache(cache_key, payload, expires_at)
                VALUES(?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET payload=excluded.payload, expires_at=excluded.expires_at
                """,
                (key, payload, expires_at.isoformat()),
            )

    def get_enrichment(self, domain: str) -> dict | None:
        """Return a cached domain enrichment report, dropping stale/broken rows."""
        now = datetime.now(timezone.utc)
        with self._connection() as conn:
            row = conn.execute(
                "SELECT payload, expires_at FROM enrichment_cache WHERE domain = ?",
                (domain.strip().lower(),),
            ).fetchone()
            if row is None:
                return None
            try:
                expires_at = datetime.fromisoformat(row["expires_at"])
            except (TypeError, ValueError):
                conn.execute(
                    "DELETE FROM enrichment_cache WHERE domain = ?", (domain.strip().lower(),)
                )
                return None
            if expires_at <= now:
                conn.execute(
                    "DELETE FROM enrichment_cache WHERE domain = ?", (domain.strip().lower(),)
                )
                return None
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                conn.execute(
                    "DELETE FROM enrichment_cache WHERE domain = ?", (domain.strip().lower(),)
                )
                return None
            return payload if isinstance(payload, dict) else None

    def set_enrichment(self, domain: str, payload: dict, *, ttl_seconds: int) -> None:
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(1, ttl_seconds))
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO enrichment_cache(domain, payload, expires_at)
                VALUES(?, ?, ?)
                ON CONFLICT(domain) DO UPDATE SET
                    payload=excluded.payload, expires_at=excluded.expires_at
                """,
                (
                    domain.strip().lower(),
                    json.dumps(payload, ensure_ascii=False),
                    expires_at.isoformat(),
                ),
            )

    def clear(self) -> int:
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM scan_cache")
            removed = int(cur.rowcount or 0)
            cur = conn.execute("DELETE FROM enrichment_cache")
            return removed + int(cur.rowcount or 0)

    def stats(self) -> dict[str, int]:
        """Return cache entry counts without mutating the store."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            total = 0
            expired = 0
            for table in ("scan_cache", "enrichment_cache"):
                total += int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                expired += int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE expires_at <= ?", (now_iso,)
                    ).fetchone()[0]
                )
        return {"total": total, "valid": max(0, total - expired), "expired": expired}

    @staticmethod
    def _decode(payload: dict) -> ScanResult:
        return ScanResult(
            username=payload["username"],
            provider_id=payload["provider_id"],
            provider_name=payload["provider_name"],
            category=payload["category"],
            site_url=payload["site_url"],
            profile_url=payload.get("profile_url"),
            status=MatchStatus(payload["status"]),
            confidence=Confidence(payload["confidence"]),
            reason=payload.get("reason", ""),
            evidence=payload.get("evidence", ""),
            method=QueryMethod(payload["method"]),
            http_status=payload.get("http_status"),
            elapsed_ms=payload.get("elapsed_ms"),
            checked_at=payload.get("checked_at", datetime.now(timezone.utc).isoformat()),
            from_cache=False,
            error=payload.get("error"),
            final_url=payload.get("final_url"),
        )
