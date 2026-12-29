from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from unforgotten.config.paths import get_paths
from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import utc_now_iso

_SCHEMA = """
CREATE TABLE IF NOT EXISTS watches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    platforms_json TEXT NOT NULL DEFAULT '[]',
    categories_json TEXT NOT NULL DEFAULT '[]',
    exclude_platforms_json TEXT NOT NULL DEFAULT '[]',
    exclude_categories_json TEXT NOT NULL DEFAULT '[]',
    interval_seconds INTEGER NOT NULL DEFAULT 21600,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_run_at TEXT,
    last_investigation_id TEXT,
    last_found_count INTEGER NOT NULL DEFAULT 0,
    baseline_json TEXT,
    last_change_json TEXT,
    last_error TEXT
);
CREATE TABLE IF NOT EXISTS watch_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watch_id INTEGER,
    username TEXT NOT NULL COLLATE NOCASE,
    run_at TEXT NOT NULL,
    investigation_id TEXT,
    found_count INTEGER NOT NULL DEFAULT 0,
    added_count INTEGER NOT NULL DEFAULT 0,
    removed_count INTEGER NOT NULL DEFAULT 0,
    changed_count INTEGER NOT NULL DEFAULT 0,
    unchanged_count INTEGER NOT NULL DEFAULT 0,
    first_run INTEGER NOT NULL DEFAULT 0,
    has_changes INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    change_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_watch_runs_username_id
    ON watch_runs(username COLLATE NOCASE, id DESC);
"""


def _clean_list(values: list[str] | tuple[str, ...] | None) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        text = str(value).strip()
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        cleaned.append(text)
    return cleaned


def _loads(text: str | None, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return fallback


class WatchStore:
    """SQLite-backed watchlist: usernames checked on an interval with baselines."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or get_paths().watchlist_db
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

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        baseline = _loads(row["baseline_json"], None)
        return {
            "id": int(row["id"]),
            "username": row["username"],
            "platforms": _loads(row["platforms_json"], []),
            "categories": _loads(row["categories_json"], []),
            "exclude_platforms": _loads(row["exclude_platforms_json"], []),
            "exclude_categories": _loads(row["exclude_categories_json"], []),
            "interval_seconds": int(row["interval_seconds"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_run_at": row["last_run_at"],
            "last_investigation_id": row["last_investigation_id"],
            "last_found_count": int(row["last_found_count"]),
            "baseline": baseline if isinstance(baseline, dict) else None,
            "last_change": _loads(row["last_change_json"], None),
            "last_error": row["last_error"],
        }

    def add(
        self,
        username: str,
        *,
        platforms: list[str] | tuple[str, ...] | None = None,
        categories: list[str] | tuple[str, ...] | None = None,
        exclude_platforms: list[str] | tuple[str, ...] | None = None,
        exclude_categories: list[str] | tuple[str, ...] | None = None,
        interval_seconds: int = 21600,
    ) -> dict[str, Any]:
        """Create or update a watch. Existing baselines and run history are preserved."""
        name = (username or "").strip()
        if not name:
            raise ValidationError("Watch username cannot be empty.")
        if interval_seconds < 60:
            raise ValidationError("Watch interval must be at least 60 seconds.")
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO watches(
                    username, platforms_json, categories_json, exclude_platforms_json,
                    exclude_categories_json, interval_seconds, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(username) DO UPDATE SET
                    platforms_json = excluded.platforms_json,
                    categories_json = excluded.categories_json,
                    exclude_platforms_json = excluded.exclude_platforms_json,
                    exclude_categories_json = excluded.exclude_categories_json,
                    interval_seconds = excluded.interval_seconds,
                    updated_at = excluded.updated_at
                """,
                (
                    name,
                    json.dumps(_clean_list(platforms), ensure_ascii=False),
                    json.dumps(_clean_list(categories), ensure_ascii=False),
                    json.dumps(_clean_list(exclude_platforms), ensure_ascii=False),
                    json.dumps(_clean_list(exclude_categories), ensure_ascii=False),
                    int(interval_seconds),
                    now,
                    now,
                ),
            )
        watch = self.get(name)
        assert watch is not None
        return watch

    def get(self, username: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM watches WHERE username = ?",
                ((username or "").strip(),),
            ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM watches ORDER BY username COLLATE NOCASE ASC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def remove(self, username: str) -> bool:
        with self._connection() as conn:
            cur = conn.execute(
                "DELETE FROM watches WHERE username = ?",
                ((username or "").strip(),),
            )
            return cur.rowcount > 0

    def _watch_username(self, conn: sqlite3.Connection, watch_id: int) -> str | None:
        row = conn.execute("SELECT username FROM watches WHERE id = ?", (int(watch_id),)).fetchone()
        return str(row["username"]) if row is not None else None

    def record_run(
        self,
        watch_id: int,
        *,
        investigation_id: str,
        found_count: int,
        baseline: dict[str, Any],
        change: dict[str, Any] | None,
        run_at: str | None = None,
    ) -> None:
        timestamp = run_at or utc_now_iso()
        counts = {
            key: len((change or {}).get(key) or []) for key in ("added", "removed", "changed")
        }
        unchanged = int((change or {}).get("unchanged", 0) or 0)
        first_run = change is None
        has_changes = bool(counts["added"] or counts["removed"] or counts["changed"])
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE watches SET
                    last_run_at = ?,
                    last_investigation_id = ?,
                    last_found_count = ?,
                    baseline_json = ?,
                    last_change_json = ?,
                    last_error = NULL
                WHERE id = ?
                """,
                (
                    timestamp,
                    investigation_id,
                    int(found_count),
                    json.dumps(baseline, ensure_ascii=False, sort_keys=True),
                    json.dumps(change, ensure_ascii=False) if change is not None else None,
                    int(watch_id),
                ),
            )
            username = self._watch_username(conn, watch_id)
            if username is not None:
                conn.execute(
                    """
                    INSERT INTO watch_runs(
                        watch_id, username, run_at, investigation_id, found_count,
                        added_count, removed_count, changed_count, unchanged_count,
                        first_run, has_changes, error, change_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                    """,
                    (
                        int(watch_id),
                        username,
                        timestamp,
                        investigation_id,
                        int(found_count),
                        counts["added"],
                        counts["removed"],
                        counts["changed"],
                        unchanged,
                        int(first_run),
                        int(has_changes),
                        json.dumps(change, ensure_ascii=False) if change is not None else None,
                    ),
                )

    def record_error(self, watch_id: int, error: str) -> None:
        message = str(error)
        with self._connection() as conn:
            conn.execute(
                "UPDATE watches SET last_error = ? WHERE id = ?",
                (message, int(watch_id)),
            )
            username = self._watch_username(conn, watch_id)
            if username is not None:
                conn.execute(
                    """
                    INSERT INTO watch_runs(
                        watch_id, username, run_at, investigation_id, found_count,
                        added_count, removed_count, changed_count, unchanged_count,
                        first_run, has_changes, error, change_json
                    ) VALUES (?, ?, ?, NULL, 0, 0, 0, 0, 0, 0, 0, ?, NULL)
                    """,
                    (int(watch_id), username, utc_now_iso(), message),
                )

    def history(self, username: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent watch runs, newest first, optionally filtered by username."""
        capped = max(1, min(int(limit), 1000))
        with self._connection() as conn:
            if username:
                rows = conn.execute(
                    "SELECT * FROM watch_runs WHERE username = ? ORDER BY id DESC LIMIT ?",
                    ((username or "").strip(), capped),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM watch_runs ORDER BY id DESC LIMIT ?",
                    (capped,),
                ).fetchall()
        return [self._row_to_history(row) for row in rows]

    def _row_to_history(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "watch_id": int(row["watch_id"]) if row["watch_id"] is not None else None,
            "username": row["username"],
            "run_at": row["run_at"],
            "investigation_id": row["investigation_id"],
            "found": int(row["found_count"]),
            "added": int(row["added_count"]),
            "removed": int(row["removed_count"]),
            "changed": int(row["changed_count"]),
            "unchanged": int(row["unchanged_count"]),
            "first_run": bool(row["first_run"]),
            "has_changes": bool(row["has_changes"]),
            "error": row["error"],
            "change": _loads(row["change_json"], None),
        }

    def clear(self) -> int:
        with self._connection() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM watches").fetchone()
            count = int(row["n"] if row else 0)
            conn.execute("DELETE FROM watches")
            conn.execute("DELETE FROM watch_runs")
            return count
