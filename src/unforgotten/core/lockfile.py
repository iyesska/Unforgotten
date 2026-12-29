from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from unforgotten.core.graph import utc_now_iso

DEFAULT_LOCK_STALE_SECONDS = 3600.0


@dataclass(frozen=True, slots=True)
class LockInfo:
    """Result of trying to take an exclusive run lock."""

    path: Path
    acquired: bool
    pid: int | None = None
    started_at: str | None = None
    stale_recovered: bool = False


def _read_lock(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _age_seconds(path: Path) -> float:
    try:
        return max(0.0, time.time() - path.stat().st_mtime)
    except OSError:
        return 0.0


def _current_info(path: Path) -> tuple[int | None, str | None]:
    data = _read_lock(path)
    pid = data.get("pid")
    started_at = data.get("started_at")
    return (
        pid if isinstance(pid, int) else None,
        started_at if isinstance(started_at, str) else None,
    )


def acquire_lock(
    path: Path,
    *,
    stale_seconds: float = DEFAULT_LOCK_STALE_SECONDS,
) -> LockInfo:
    """Try to create an exclusive lock file.

    A lock older than ``stale_seconds`` is considered abandoned (for example
    after a crash) and is replaced once. The caller must call ``release_lock``
    when ``acquired`` is True.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stale_after = max(1.0, float(stale_seconds))
    stale_recovered = False
    for _attempt in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            pid, started_at = _current_info(path)
            if _age_seconds(path) <= stale_after:
                return LockInfo(path=path, acquired=False, pid=pid, started_at=started_at)
            try:
                path.unlink()
            except OSError:
                return LockInfo(path=path, acquired=False, pid=pid, started_at=started_at)
            stale_recovered = True
            continue
        try:
            payload = json.dumps({"pid": os.getpid(), "started_at": utc_now_iso()})
            os.write(fd, payload.encode("utf-8"))
        finally:
            os.close(fd)
        pid, started_at = _current_info(path)
        return LockInfo(
            path=path,
            acquired=True,
            pid=pid,
            started_at=started_at,
            stale_recovered=stale_recovered,
        )
    pid, started_at = _current_info(path)
    return LockInfo(path=path, acquired=False, pid=pid, started_at=started_at)


def release_lock(path: Path) -> bool:
    """Remove a lock file; return True when it existed."""
    try:
        Path(path).unlink()
        return True
    except OSError:
        return False
