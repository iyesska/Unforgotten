from __future__ import annotations

import re

from unforgotten.core.errors import ValidationError

# Conservative username pattern: common across platforms; platform-specific
# providers may apply stricter rules.
_USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9])?$")


def normalize_username(value: str) -> str:
    normalized = value.strip()
    if normalized.startswith("@"):
        normalized = normalized[1:]
    return normalized


def validate_username(value: str) -> str:
    username = normalize_username(value)
    if not username:
        raise ValidationError("Username cannot be empty.")
    if len(username) < 2:
        raise ValidationError(f"Username '{value}' is too short (minimum 2 characters).")
    if len(username) > 64:
        raise ValidationError(f"Username '{value}' is too long (maximum 64 characters).")
    if not _USERNAME_RE.match(username):
        raise ValidationError(
            f"Username '{value}' contains unsupported characters. "
            "Use letters, numbers, dots, underscores, or hyphens."
        )
    return username


def validate_usernames(values: list[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in values:
        username = validate_username(raw)
        key = username.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(username)
    return cleaned


def read_usernames_file(path: str) -> list[str]:
    from pathlib import Path

    file_path = Path(path)
    if not file_path.exists():
        raise ValidationError(f"Username file not found: {path}")
    try:
        text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"Could not read username file '{path}': {exc}") from exc

    names: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        names.append(stripped)
    return validate_usernames(names)
