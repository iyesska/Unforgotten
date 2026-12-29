from __future__ import annotations

import json
import os
import time

from unforgotten.core.lockfile import acquire_lock, release_lock


def test_acquire_lock_creates_exclusive_file_and_releases(tmp_path):
    lock_path = tmp_path / "nested" / "watch-run.lock"
    first = acquire_lock(lock_path)
    assert first.acquired is True
    assert first.pid == os.getpid()
    assert first.started_at
    assert first.stale_recovered is False
    payload = json.loads(lock_path.read_text(encoding="utf-8"))
    assert payload["pid"] == os.getpid()

    second = acquire_lock(lock_path)
    assert second.acquired is False
    assert second.pid == os.getpid()
    assert second.started_at == first.started_at
    assert lock_path.exists()

    assert release_lock(lock_path) is True
    assert not lock_path.exists()
    assert release_lock(lock_path) is False

    third = acquire_lock(lock_path)
    assert third.acquired is True
    assert release_lock(lock_path) is True


def test_acquire_lock_recovers_stale_lock_once(tmp_path):
    lock_path = tmp_path / "watch-run.lock"
    lock_path.write_text(json.dumps({"pid": 999999, "started_at": "old"}), encoding="utf-8")
    old = time.time() - 7200
    os.utime(lock_path, (old, old))

    recovered = acquire_lock(lock_path, stale_seconds=60)
    assert recovered.acquired is True
    assert recovered.stale_recovered is True
    assert recovered.pid == os.getpid()
    assert json.loads(lock_path.read_text(encoding="utf-8"))["pid"] == os.getpid()
    assert release_lock(lock_path) is True


def test_acquire_lock_handles_corrupt_file_by_age(tmp_path):
    lock_path = tmp_path / "watch-run.lock"
    lock_path.write_text("not json", encoding="utf-8")

    fresh = acquire_lock(lock_path, stale_seconds=600)
    assert fresh.acquired is False
    assert fresh.pid is None
    assert fresh.started_at is None

    old = time.time() - 1200
    os.utime(lock_path, (old, old))
    recovered = acquire_lock(lock_path, stale_seconds=600)
    assert recovered.acquired is True
    assert recovered.stale_recovered is True
    assert release_lock(lock_path) is True
