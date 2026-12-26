from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_text(value: str) -> str:
    return " ".join(value.strip().split())


def normalize_entity_value(entity_type: EntityType | str, value: str) -> str:
    kind = EntityType(entity_type)
    raw = _normalize_text(value)
    if kind in {
        EntityType.USERNAME,
        EntityType.DOMAIN,
        EntityType.EMAIL,
        EntityType.PROVIDER,
    }:
        return raw.lower()
    if kind == EntityType.URL:
        return raw.rstrip("/")
    return raw


def entity_id(entity_type: EntityType | str, value: str) -> str:
    kind = EntityType(entity_type)
    normalized = normalize_entity_value(kind, value)
    digest = sha256(f"{kind.value}:{normalized}".encode()).hexdigest()[:24]
    return f"{kind.value}:{digest}"


class EntityType(str, Enum):
    CASE = "case"
    PERSON = "person"
    USERNAME = "username"
    PROFILE = "profile"
    DOMAIN = "domain"
    URL = "url"
    EMAIL = "email"
    IP = "ip"
    IMAGE = "image"
    PROVIDER = "provider"
    SOURCE = "source"


class EdgeType(str, Enum):
    HAS_USERNAME = "has_username"
    HAS_PROFILE = "has_profile"
    FOUND_ON = "found_on"
    LINKS_TO = "links_to"
    RESOLVES_TO = "resolves_to"
    DERIVED_FROM = "derived_from"
    MENTIONS = "mentions"
    SAME_HANDLE_AS = "same_handle_as"
    PART_OF_CASE = "part_of_case"


class Confidence(str, Enum):
    """Confidence for graph assertions (separate from probe confidence)."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


@dataclass(slots=True)
class Entity:
    id: str
    type: EntityType
    label: str
    value: str
    properties: dict[str, Any] = field(default_factory=dict)
    first_seen: str = field(default_factory=utc_now_iso)
    last_seen: str = field(default_factory=utc_now_iso)

    @classmethod
    def create(
        cls,
        entity_type: EntityType | str,
        value: str,
        *,
        label: str | None = None,
        properties: dict[str, Any] | None = None,
        observed_at: str | None = None,
    ) -> Entity:
        kind = EntityType(entity_type)
        normalized = normalize_entity_value(kind, value)
        now = observed_at or utc_now_iso()
        return cls(
            id=entity_id(kind, normalized),
            type=kind,
            label=label or normalized,
            value=normalized,
            properties=dict(properties or {}),
            first_seen=now,
            last_seen=now,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type.value,
            "label": self.label,
            "value": self.value,
            "properties": dict(self.properties),
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
        }


@dataclass(slots=True)
class Edge:
    id: str
    source_id: str
    target_id: str
    type: EdgeType
    label: str = ""
    confidence: Confidence = Confidence.MEDIUM
    properties: dict[str, Any] = field(default_factory=dict)
    observed_at: str = field(default_factory=utc_now_iso)
    run_id: str | None = None

    @classmethod
    def create(
        cls,
        source_id: str,
        target_id: str,
        edge_type: EdgeType | str,
        *,
        label: str | None = None,
        confidence: Confidence = Confidence.MEDIUM,
        properties: dict[str, Any] | None = None,
        observed_at: str | None = None,
        run_id: str | None = None,
    ) -> Edge:
        kind = EdgeType(edge_type)
        now = observed_at or utc_now_iso()
        payload = {
            "source": source_id,
            "target": target_id,
            "type": kind.value,
            "label": label or kind.value,
            "run": run_id or "",
        }
        digest = sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()[:24]
        return cls(
            id=f"edge:{digest}",
            source_id=source_id,
            target_id=target_id,
            type=kind,
            label=label or kind.value,
            confidence=confidence,
            properties=dict(properties or {}),
            observed_at=now,
            run_id=run_id,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source_id": self.source_id,
            "target_id": self.target_id,
            "type": self.type.value,
            "label": self.label,
            "confidence": self.confidence.value,
            "properties": dict(self.properties),
            "observed_at": self.observed_at,
            "run_id": self.run_id,
        }


@dataclass(slots=True)
class Evidence:
    id: str
    subject_id: str
    kind: str
    summary: str
    source: str
    observed_at: str = field(default_factory=utc_now_iso)
    confidence: Confidence = Confidence.MEDIUM
    raw_ref: str | None = None
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        subject_id: str,
        *,
        kind: str,
        summary: str,
        source: str,
        observed_at: str | None = None,
        confidence: Confidence = Confidence.MEDIUM,
        raw_ref: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> Evidence:
        now = observed_at or utc_now_iso()
        payload = {
            "subject": subject_id,
            "kind": kind,
            "summary": summary,
            "source": source,
            "raw_ref": raw_ref or "",
            "observed_at": now,
        }
        digest = sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()[:24]
        return cls(
            id=f"ev:{digest}",
            subject_id=subject_id,
            kind=kind,
            summary=summary,
            source=source,
            observed_at=now,
            confidence=confidence,
            raw_ref=raw_ref,
            data=dict(data or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "subject_id": self.subject_id,
            "kind": self.kind,
            "summary": self.summary,
            "source": self.source,
            "observed_at": self.observed_at,
            "confidence": self.confidence.value,
            "raw_ref": self.raw_ref,
            "data": dict(self.data),
        }
