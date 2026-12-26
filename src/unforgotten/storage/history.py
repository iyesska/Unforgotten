from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from unforgotten.config.paths import get_paths
from unforgotten.core.models import Investigation
from unforgotten.utils.logging import get_logger

logger = get_logger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS investigations (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    usernames TEXT NOT NULL,
    options_json TEXT NOT NULL,
    summary_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scan_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    investigation_id TEXT NOT NULL,
    username TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    provider_name TEXT NOT NULL,
    category TEXT NOT NULL,
    site_url TEXT NOT NULL,
    profile_url TEXT,
    status TEXT NOT NULL,
    confidence TEXT NOT NULL,
    reason TEXT NOT NULL,
    evidence TEXT NOT NULL,
    method TEXT NOT NULL,
    http_status INTEGER,
    elapsed_ms INTEGER,
    checked_at TEXT NOT NULL,
    from_cache INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    final_url TEXT,
    FOREIGN KEY (investigation_id) REFERENCES investigations(id)
);

CREATE INDEX IF NOT EXISTS idx_scan_results_inv ON scan_results(investigation_id);
CREATE INDEX IF NOT EXISTS idx_scan_results_username ON scan_results(username);
CREATE INDEX IF NOT EXISTS idx_scan_results_status ON scan_results(status);
"""


class HistoryStore:
    """SQLite persistence for investigations and results."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or get_paths().history_db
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
            conn.executescript(_SCHEMA)
            self._migrate(conn)

    def _migrate(self, conn: sqlite3.Connection) -> None:
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(scan_results)").fetchall()
        }
        if "final_url" not in columns:
            conn.execute("ALTER TABLE scan_results ADD COLUMN final_url TEXT")

    def save(self, investigation: Investigation) -> None:
        summary = {
            "usernames": investigation.usernames,
            "total_results": investigation.total_results,
            "found": len(investigation.found_results),
            "requested_platforms": investigation.requested_platforms,
            "requested_categories": investigation.requested_categories,
        }
        with self._connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO investigations(
                    id, started_at, finished_at, duration_ms, usernames, options_json, summary_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    investigation.id,
                    investigation.started_at,
                    investigation.finished_at,
                    investigation.duration_ms,
                    json.dumps(investigation.usernames, ensure_ascii=False),
                    json.dumps(investigation.options, ensure_ascii=False),
                    json.dumps(summary, ensure_ascii=False),
                ),
            )
            conn.execute("DELETE FROM scan_results WHERE investigation_id = ?", (investigation.id,))
            for scan in investigation.scans:
                for result in scan.results:
                    conn.execute(
                        """
                        INSERT INTO scan_results(
                            investigation_id, username, provider_id, provider_name, category, site_url,
                            profile_url, status, confidence, reason, evidence, method, http_status,
                            elapsed_ms, checked_at, from_cache, error, final_url
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            investigation.id,
                            result.username,
                            result.provider_id,
                            result.provider_name,
                            result.category,
                            result.site_url,
                            result.profile_url,
                            result.status.value,
                            result.confidence.value,
                            result.reason,
                            result.evidence,
                            result.method.value,
                            result.http_status,
                            result.elapsed_ms,
                            result.checked_at,
                            1 if result.from_cache else 0,
                            result.error,
                            result.final_url,
                        ),
                    )

    def list(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT id, started_at, finished_at, duration_ms, usernames, summary_json
                FROM investigations
                ORDER BY started_at DESC
                LIMIT ?
                """,
                (max(1, limit),),
            ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            items.append(
                {
                    "id": row["id"],
                    "started_at": row["started_at"],
                    "finished_at": row["finished_at"],
                    "duration_ms": row["duration_ms"],
                    "usernames": json.loads(row["usernames"]),
                    "summary": json.loads(row["summary_json"]),
                }
            )
        return items

    def get(self, investigation_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM investigations WHERE id = ?",
                (investigation_id,),
            ).fetchone()
            if row is None:
                return None
            results = conn.execute(
                "SELECT * FROM scan_results WHERE investigation_id = ? ORDER BY id ASC",
                (investigation_id,),
            ).fetchall()

        scans: dict[str, list[dict[str, Any]]] = {}
        for result in results:
            scans.setdefault(result["username"], []).append(
                {
                    "username": result["username"],
                    "provider_id": result["provider_id"],
                    "provider_name": result["provider_name"],
                    "category": result["category"],
                    "site_url": result["site_url"],
                    "profile_url": result["profile_url"],
                    "status": result["status"],
                    "confidence": result["confidence"],
                    "reason": result["reason"],
                    "evidence": result["evidence"],
                    "method": result["method"],
                    "http_status": result["http_status"],
                    "elapsed_ms": result["elapsed_ms"],
                    "checked_at": result["checked_at"],
                    "from_cache": bool(result["from_cache"]),
                    "error": result["error"],
                    "final_url": result["final_url"] if "final_url" in result.keys() else None,
                }
            )

        return {
            "id": row["id"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "duration_ms": row["duration_ms"],
            "usernames": json.loads(row["usernames"]),
            "options": json.loads(row["options_json"]),
            "summary": json.loads(row["summary_json"]),
            "scans": [
                {"username": username, "results": scan_results}
                for username, scan_results in scans.items()
            ],
        }

    def latest(self) -> dict[str, Any] | None:
        items = self.list(limit=1)
        if not items:
            return None
        return self.get(items[0]["id"])

    def clear(self) -> int:
        with self._connection() as conn:
            cur = conn.execute("SELECT COUNT(*) AS n FROM investigations")
            row = cur.fetchone()
            count = int(row["n"] if row else 0)
            conn.execute("DELETE FROM scan_results")
            conn.execute("DELETE FROM investigations")
            return count

    def all_investigations(self) -> list[dict[str, Any]]:
        """Return all saved investigations with full scan rows (oldest->newest)."""
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT id, started_at, finished_at, duration_ms, usernames, options_json, summary_json
                   FROM investigations ORDER BY started_at ASC"""
            ).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                inv = {
                    "id": row["id"],
                    "started_at": row["started_at"],
                    "finished_at": row["finished_at"],
                    "duration_ms": row["duration_ms"],
                    "usernames": json.loads(row["usernames"] or "[]"),
                    "options": json.loads(row["options_json"] or "{}"),
                    "summary": json.loads(row["summary_json"] or "{}"),
                }
                scans_rows = conn.execute(
                    """SELECT * FROM scan_results WHERE investigation_id = ? ORDER BY id ASC""",
                    (inv["id"],),
                ).fetchall()
                scans: dict[str, list[dict[str, Any]]] = {}
                for scan in scans_rows:
                    uname = scan["username"]
                    scans.setdefault(uname, []).append(
                        {
                            "username": scan["username"],
                            "provider_id": scan["provider_id"],
                            "provider_name": scan["provider_name"],
                            "category": scan["category"],
                            "site_url": scan["site_url"],
                            "profile_url": scan["profile_url"],
                            "status": scan["status"],
                            "confidence": scan["confidence"],
                            "reason": scan["reason"],
                            "evidence": scan["evidence"],
                            "method": scan["method"],
                            "http_status": scan["http_status"],
                            "elapsed_ms": scan["elapsed_ms"],
                            "checked_at": scan["checked_at"],
                            "from_cache": bool(scan["from_cache"]),
                            "error": scan["error"],
                            "final_url": scan["final_url"],
                        }
                    )
                inv["scans"] = [
                    {"username": username, "results": results}
                    for username, results in scans.items()
                ]
                out.append(inv)
            return out
