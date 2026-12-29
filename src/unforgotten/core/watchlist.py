from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import Confidence, Entity, EntityType, Evidence, entity_id
from unforgotten.core.models import Investigation, MatchStatus

if TYPE_CHECKING:
    from unforgotten.core.app import UnforgottenApp
    from unforgotten.storage.graph import GraphStore

DEFAULT_INTERVAL_SECONDS = 6 * 3600
MIN_INTERVAL_SECONDS = 60
_INTERVAL_RE = re.compile(r"^\s*(\d+)\s*([smhd]?)\s*$", re.IGNORECASE)
_UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_interval(value: str | int | None) -> int:
    """Parse intervals like 30m, 6h, 1d, or plain seconds into seconds."""
    if value is None:
        return DEFAULT_INTERVAL_SECONDS
    if isinstance(value, int):
        seconds = value
    else:
        match = _INTERVAL_RE.match(str(value))
        if not match:
            raise ValidationError(
                f"Invalid interval '{value}'. Use e.g. 30m, 6h, 1d, or plain seconds."
            )
        seconds = int(match.group(1)) * _UNITS[match.group(2).lower() or ""]
    if seconds < MIN_INTERVAL_SECONDS:
        raise ValidationError(f"Interval must be at least {MIN_INTERVAL_SECONDS} seconds.")
    return seconds


def format_interval(seconds: int) -> str:
    total = int(seconds)
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if total >= size and total % size == 0:
            return f"{total // size}{unit}"
    return f"{total}s"


def _parse_ts(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def watch_next_run_at(watch: dict[str, Any]) -> str | None:
    last = watch.get("last_run_at")
    if not last:
        return None
    try:
        due = _parse_ts(str(last)) + timedelta(seconds=int(watch.get("interval_seconds", 0)))
    except (TypeError, ValueError):
        return None
    return due.isoformat()


def is_watch_due(watch: dict[str, Any], now: datetime | None = None) -> bool:
    last = watch.get("last_run_at")
    if not last:
        return True
    try:
        due = _parse_ts(str(last)) + timedelta(seconds=int(watch.get("interval_seconds", 0)))
    except (TypeError, ValueError):
        return True
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current >= due


def found_snapshot(investigation: Investigation, username: str) -> dict[str, dict[str, Any]]:
    """Build a provider -> profile snapshot of found matches for one username."""
    target = username.lower()
    snapshot: dict[str, dict[str, Any]] = {}
    for scan in investigation.scans:
        if scan.username.lower() != target:
            continue
        for result in scan.results:
            if result.username.lower() != target or result.status != MatchStatus.FOUND:
                continue
            snapshot[result.provider_id] = {
                "provider_name": result.provider_name,
                "profile_url": result.profile_url,
                "confidence": result.confidence.value,
                "category": result.category,
            }
    return snapshot


def _profile_view(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "provider_name": str(item.get("provider_name", "")),
        "profile_url": item.get("profile_url"),
        "confidence": str(item.get("confidence", "")),
        "category": str(item.get("category", "")),
    }


def diff_snapshots(
    baseline: dict[str, dict[str, Any]] | None,
    current: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compare two found-profile snapshots by provider id."""
    old = baseline or {}
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    unchanged = 0

    for provider_id in sorted(set(old) | set(current)):
        previous = old.get(provider_id)
        present = current.get(provider_id)
        if previous is None and present is not None:
            added.append({"provider_id": provider_id, **_profile_view(present)})
        elif present is None and previous is not None:
            removed.append({"provider_id": provider_id, **_profile_view(previous)})
        elif previous is not None and present is not None:
            old_view = _profile_view(previous)
            new_view = _profile_view(present)
            if old_view != new_view:
                changed.append(
                    {
                        "provider_id": provider_id,
                        "provider_name": new_view["provider_name"]
                        or old_view["provider_name"]
                        or provider_id,
                        "old": old_view,
                        "new": new_view,
                    }
                )
            else:
                unchanged += 1

    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchanged": unchanged,
    }


def change_counts(change: dict[str, Any] | None) -> dict[str, int]:
    change = change or {}
    return {
        "added": len(change.get("added") or []),
        "removed": len(change.get("removed") or []),
        "changed": len(change.get("changed") or []),
    }


def normalize_watch_filters(
    app: UnforgottenApp,
    *,
    platforms: list[str] | None = None,
    categories: list[str] | None = None,
    exclude_platforms: list[str] | None = None,
    exclude_categories: list[str] | None = None,
) -> dict[str, list[str]]:
    """Resolve platform names/ids to canonical ids and validate categories."""

    def resolve_platforms(values: list[str] | None) -> list[str]:
        resolved: list[str] = []
        for raw in values or []:
            needle = str(raw).strip().lower()
            if not needle:
                continue
            match = None
            for provider in app.registry.list(include_nsfw=True):
                meta = provider.metadata
                if meta.id.lower() == needle or meta.name.lower() == needle:
                    match = meta.id
                    break
            if match is None:
                raise ValidationError(f"Unknown platform: {raw}")
            if match not in resolved:
                resolved.append(match)
        return resolved

    known_categories = {str(c).strip().lower() for c in app.registry.categories()}

    def resolve_categories(values: list[str] | None) -> list[str]:
        resolved: list[str] = []
        for raw in values or []:
            needle = str(raw).strip().lower()
            if not needle:
                continue
            if needle not in known_categories:
                valid = ", ".join(sorted(known_categories))
                raise ValidationError(f"Unknown category '{raw}'. Valid: {valid}")
            if needle not in resolved:
                resolved.append(needle)
        return resolved

    return {
        "platforms": resolve_platforms(platforms),
        "categories": resolve_categories(categories),
        "exclude_platforms": resolve_platforms(exclude_platforms),
        "exclude_categories": resolve_categories(exclude_categories),
    }


def run_watch(
    app: UnforgottenApp,
    watch: dict[str, Any],
    *,
    no_cache: bool = False,
) -> dict[str, Any]:
    """Scan one watched username, diff against its baseline, and persist the new run."""
    username = str(watch["username"])
    baseline = watch.get("baseline")
    if not isinstance(baseline, dict):
        baseline = None

    try:
        investigation, _summary = app.scan(
            [username],
            platforms=list(watch.get("platforms") or []) or None,
            categories=list(watch.get("categories") or []) or None,
            exclude_platforms=list(watch.get("exclude_platforms") or []) or None,
            exclude_categories=list(watch.get("exclude_categories") or []) or None,
            no_cache=bool(no_cache),
            save_history=True,
        )
    except Exception as exc:  # noqa: BLE001 - one failing watch must not abort the batch
        message = str(exc) or exc.__class__.__name__
        app.watchlist.record_error(int(watch["id"]), message)
        return {
            "watch_id": int(watch["id"]),
            "username": username,
            "investigation_id": None,
            "first_run": False,
            "found": 0,
            "previous_found": len(baseline or {}),
            "added": [],
            "removed": [],
            "changed": [],
            "unchanged": 0,
            "has_changes": False,
            "error": message,
        }

    snapshot = found_snapshot(investigation, username)
    first_run = baseline is None
    if first_run:
        change = None
    else:
        change = diff_snapshots(baseline, snapshot)

    app.watchlist.record_run(
        int(watch["id"]),
        investigation_id=investigation.id,
        found_count=len(snapshot),
        baseline=snapshot,
        change=change,
    )

    counts = change_counts(change)
    return {
        "watch_id": int(watch["id"]),
        "username": username,
        "investigation_id": investigation.id,
        "first_run": first_run,
        "found": len(snapshot),
        "previous_found": len(baseline or {}),
        "added": (change or {}).get("added", []),
        "removed": (change or {}).get("removed", []),
        "changed": (change or {}).get("changed", []),
        "unchanged": int((change or {}).get("unchanged", 0)),
        "has_changes": bool(counts["added"] or counts["removed"] or counts["changed"]),
        "error": None,
    }


def run_watches(
    app: UnforgottenApp,
    watches: list[dict[str, Any]],
    *,
    no_cache: bool = False,
) -> list[dict[str, Any]]:
    return [run_watch(app, watch, no_cache=no_cache) for watch in watches]


def _ensure_watch_username(graph: GraphStore, username: str) -> Entity:
    existing = graph.get_entity(entity_id(EntityType.USERNAME, username))
    if existing is not None:
        return existing
    return graph.upsert_entity(Entity.create(EntityType.USERNAME, username))


def _change_evidence(
    subject_id: str,
    kind: str,
    summary: str,
    *,
    confidence: Confidence,
    raw_ref: str | None,
    data: dict[str, Any],
) -> Evidence:
    return Evidence.create(
        subject_id,
        kind=kind,
        summary=summary,
        source="watchlist",
        confidence=confidence,
        raw_ref=raw_ref,
        data=data,
    )


def record_watch_result(
    graph: GraphStore,
    case_id: str,
    result: dict[str, Any],
) -> dict[str, Any]:
    """Link one watch run into a case: username membership plus one evidence row per change."""
    case = graph.get_case(case_id)
    if case is None:
        raise ValueError(f"Case not found: {case_id}")
    username = str(result.get("username") or "").strip()
    if not username:
        raise ValueError("watch result has no username")
    user = _ensure_watch_username(graph, username)
    graph.add_entity_to_case(case.id, user.id)

    added = [item for item in result.get("added") or [] if isinstance(item, dict)]
    removed = [item for item in result.get("removed") or [] if isinstance(item, dict)]
    changed = [item for item in result.get("changed") or [] if isinstance(item, dict)]
    evidence_ids: list[str] = []
    watch_id = result.get("watch_id")

    for entry in added:
        provider_id = str(entry.get("provider_id") or "")
        provider_name = str(entry.get("provider_name") or provider_id or "unknown provider")
        record = _change_evidence(
            user.id,
            "watch_found",
            f"Watch: {username} found on {provider_name} ({provider_id})",
            confidence=Confidence.HIGH,
            raw_ref=entry.get("profile_url"),
            data={
                "watch_id": watch_id,
                "username": username,
                "change": "added",
                "provider_id": provider_id,
                "provider": _profile_view(entry),
            },
        )
        evidence_ids.append(graph.add_evidence(record).id)

    for entry in removed:
        provider_id = str(entry.get("provider_id") or "")
        provider_name = str(entry.get("provider_name") or provider_id or "unknown provider")
        record = _change_evidence(
            user.id,
            "watch_lost",
            f"Watch: {username} no longer found on {provider_name} ({provider_id})",
            confidence=Confidence.HIGH,
            raw_ref=entry.get("profile_url"),
            data={
                "watch_id": watch_id,
                "username": username,
                "change": "removed",
                "provider_id": provider_id,
                "provider": _profile_view(entry),
            },
        )
        evidence_ids.append(graph.add_evidence(record).id)

    for entry in changed:
        provider_id = str(entry.get("provider_id") or "")
        old = entry.get("old") if isinstance(entry.get("old"), dict) else {}
        new = entry.get("new") if isinstance(entry.get("new"), dict) else {}
        provider_name = str(
            entry.get("provider_name") or new.get("provider_name") or provider_id or "unknown"
        )
        fields = [
            key
            for key in ("provider_name", "profile_url", "confidence", "category")
            if str(old.get(key) or "") != str(new.get(key) or "")
        ]
        suffix = f": {', '.join(fields)}" if fields else ""
        record = _change_evidence(
            user.id,
            "watch_changed",
            f"Watch: {username} profile changed on {provider_name} ({provider_id}){suffix}",
            confidence=Confidence.MEDIUM,
            raw_ref=new.get("profile_url") or old.get("profile_url"),
            data={
                "watch_id": watch_id,
                "username": username,
                "change": "changed",
                "provider_id": provider_id,
                "fields": fields,
                "old": _profile_view(old),
                "new": _profile_view(new),
            },
        )
        evidence_ids.append(graph.add_evidence(record).id)

    return {
        "username": username,
        "entity_id": user.id,
        "evidence_ids": evidence_ids,
        "added": len(added),
        "removed": len(removed),
        "changed": len(changed),
    }


def record_watch_results(
    graph: GraphStore,
    case_id: str,
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Record every non-error watch result from one run into a case."""
    case = graph.get_case(case_id)
    if case is None:
        raise ValueError(f"Case not found: {case_id}")
    runs: list[dict[str, Any]] = []
    for result in results:
        if result.get("error"):
            continue
        runs.append(record_watch_result(graph, case.id, result))
    evidence_ids = [evidence_id for run in runs for evidence_id in run["evidence_ids"]]
    return {
        "case_id": case.id,
        "case_label": case.label,
        "runs": runs,
        "usernames": [run["username"] for run in runs],
        "evidence_added": len(evidence_ids),
        "evidence_ids": evidence_ids,
    }
