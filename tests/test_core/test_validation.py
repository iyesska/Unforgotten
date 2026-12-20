from __future__ import annotations

from unforgotten.core.validation import normalize_username, validate_usernames


def test_normalize_username_strips_at():
    assert normalize_username("@alice") == "alice"


def test_validate_usernames_dedupes_case_insensitively():
    assert validate_usernames(["Alice", "alice", "bob"]) == ["Alice", "bob"]
