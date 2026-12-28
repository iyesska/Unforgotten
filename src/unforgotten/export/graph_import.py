from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import (
    Confidence,
    Edge,
    EdgeType,
    Entity,
    EntityType,
    Evidence,
    entity_id,
    normalize_entity_value,
    utc_now_iso,
)
from unforgotten.storage.graph import GraphStore


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _parse_entity(raw: Any) -> Entity | None:
    if not isinstance(raw, dict):
        return None
    raw_type = str(raw.get("type") or "").strip().lower()
    try:
        entity_type = EntityType(raw_type)
    except ValueError:
        return None
    value = str(raw.get("value") or raw.get("label") or "").strip()
    if not value:
        return None
    normalized = normalize_entity_value(entity_type, value)
    raw_id = str(raw.get("id") or "").strip()
    node_id = raw_id or entity_id(entity_type, normalized)
    now = utc_now_iso()
    first_seen = str(raw.get("first_seen") or now)
    last_seen = str(raw.get("last_seen") or first_seen)
    return Entity(
        id=node_id,
        type=entity_type,
        label=str(raw.get("label") or normalized),
        value=normalized,
        properties=_as_dict(raw.get("properties")),
        first_seen=first_seen,
        last_seen=last_seen,
    )


def _parse_edge(raw: Any) -> Edge | None:
    if not isinstance(raw, dict):
        return None
    source_id = str(raw.get("source_id") or raw.get("source") or raw.get("from") or "").strip()
    target_id = str(raw.get("target_id") or raw.get("target") or raw.get("to") or "").strip()
    if not source_id or not target_id:
        return None
    raw_type = str(raw.get("type") or raw.get("etype") or raw.get("edge_type") or "").strip()
    try:
        edge_type = EdgeType(raw_type.lower())
        confidence = Confidence(str(raw.get("confidence") or "medium").strip().lower())
    except ValueError:
        return None
    now = utc_now_iso()
    observed_at = str(raw.get("observed_at") or now)
    run_id = raw.get("run_id")
    run_value = str(run_id) if run_id not in (None, "") else None
    label = str(raw.get("label") or raw.get("elabel") or edge_type.value)
    properties = _as_dict(raw.get("properties"))
    raw_id = str(raw.get("id") or "").strip()
    if raw_id:
        return Edge(
            id=raw_id,
            source_id=source_id,
            target_id=target_id,
            type=edge_type,
            label=label,
            confidence=confidence,
            properties=properties,
            observed_at=observed_at,
            run_id=run_value,
        )
    return Edge.create(
        source_id,
        target_id,
        edge_type,
        label=label,
        confidence=confidence,
        properties=properties,
        observed_at=observed_at,
        run_id=run_value,
    )


def _parse_evidence(raw: Any) -> Evidence | None:
    if not isinstance(raw, dict):
        return None
    subject_id = str(raw.get("subject_id") or raw.get("subject") or "").strip()
    kind = str(raw.get("kind") or "").strip()
    summary = str(raw.get("summary") or "").strip()
    source = str(raw.get("source") or "").strip()
    if not subject_id or not kind or not summary or not source:
        return None
    try:
        confidence = Confidence(str(raw.get("confidence") or "medium").strip().lower())
    except ValueError:
        return None
    now = utc_now_iso()
    observed_at = str(raw.get("observed_at") or now)
    raw_ref = raw.get("raw_ref")
    ref_value = str(raw_ref) if raw_ref not in (None, "") else None
    data = _as_dict(raw.get("data"))
    raw_id = str(raw.get("id") or "").strip()
    if raw_id:
        return Evidence(
            id=raw_id,
            subject_id=subject_id,
            kind=kind,
            summary=summary,
            source=source,
            observed_at=observed_at,
            confidence=confidence,
            raw_ref=ref_value,
            data=data,
        )
    return Evidence.create(
        subject_id,
        kind=kind,
        summary=summary,
        source=source,
        observed_at=observed_at,
        confidence=confidence,
        raw_ref=ref_value,
        data=data,
    )


def _apply_bundle(
    store: GraphStore | None,
    *,
    nodes: list[Any],
    edges: list[Any],
    evidence: list[Any],
    dry_run: bool = False,
) -> dict[str, int]:
    counts = {"nodes": 0, "edges": 0, "evidence": 0, "skipped": 0}
    known_ids: set[str] = set()

    def _exists(identifier: str) -> bool:
        if identifier in known_ids:
            return True
        if store is None:
            return False
        try:
            return store.get_entity(identifier) is not None
        except Exception:  # noqa: BLE001
            return False

    for raw in nodes:
        entity = _parse_entity(raw)
        if entity is None:
            counts["skipped"] += 1
            continue
        if not dry_run and store is not None:
            store.upsert_entity(entity)
        known_ids.add(entity.id)
        counts["nodes"] += 1

    for raw in edges:
        edge = _parse_edge(raw)
        if edge is None or not _exists(edge.source_id) or not _exists(edge.target_id):
            counts["skipped"] += 1
            continue
        if not dry_run and store is not None:
            store.upsert_edge(edge)
        counts["edges"] += 1

    for raw in evidence:
        item = _parse_evidence(raw)
        if item is None or not _exists(item.subject_id):
            counts["skipped"] += 1
            continue
        if not dry_run and store is not None:
            store.add_evidence(item)
        counts["evidence"] += 1

    return counts


def _load_json_payload(
    payload: dict[str, Any] | str | Path,
) -> tuple[list[Any], list[Any], list[Any]]:
    if isinstance(payload, Path):
        try:
            text = payload.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValidationError(f"Could not read graph file '{payload}': {exc}") from exc
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Invalid graph JSON: {exc}") from exc
    elif isinstance(payload, str):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Invalid graph JSON: {exc}") from exc
    else:
        data = payload
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        raise ValidationError("Graph JSON must be an object with a 'nodes' list.")
    edges = data.get("edges") or []
    evidence = data.get("evidence") or []
    if not isinstance(edges, list) or not isinstance(evidence, list):
        raise ValidationError("Graph JSON 'edges' and 'evidence' must be lists.")
    return data["nodes"], edges, evidence


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _json_object(text: str | None) -> dict[str, Any]:
    if not text:
        return {}
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _parse_graphml(xml_text: str) -> tuple[list[Any], list[Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValidationError(f"Invalid GraphML: {exc}") from exc
    if _local_name(root.tag) != "graphml":
        raise ValidationError("Invalid GraphML: root element must be <graphml>.")
    domain_keys: dict[tuple[str, str], str] = {}
    plain_keys: dict[str, str] = {}
    for child in root:
        if _local_name(child.tag) != "key":
            continue
        key_id = child.attrib.get("id")
        if not key_id:
            continue
        name = child.attrib.get("attr.name") or key_id
        domain = child.attrib.get("for", "all")
        domain_keys[(domain, key_id)] = name
        plain_keys[key_id] = name
    graph = next((c for c in root if _local_name(c.tag) == "graph"), None)
    if graph is None:
        raise ValidationError("Invalid GraphML: missing <graph> element.")

    nodes: list[Any] = []
    edges: list[Any] = []
    for elem in graph:
        kind = _local_name(elem.tag)
        if kind not in {"node", "edge"}:
            continue
        domain = "node" if kind == "node" else "edge"
        data: dict[str, str] = {}
        for child in elem:
            if _local_name(child.tag) != "data":
                continue
            key = child.attrib.get("key", "")
            name = domain_keys.get((domain, key)) or domain_keys.get(("all", key))
            name = name or plain_keys.get(key) or key
            data[name] = (child.text or "").strip()
        if kind == "node":
            node_id = (elem.attrib.get("id") or "").strip()
            if not node_id:
                continue
            value = data.get("value") or data.get("label") or node_id
            raw: dict[str, Any] = {
                "id": node_id,
                "type": data.get("type"),
                "value": value,
                "label": data.get("label") or value,
                "properties": _json_object(data.get("properties")),
            }
            if data.get("first_seen"):
                raw["first_seen"] = data["first_seen"]
            if data.get("last_seen"):
                raw["last_seen"] = data["last_seen"]
            nodes.append(raw)
        else:
            raw = {
                "id": (elem.attrib.get("id") or "").strip() or None,
                "source_id": (elem.attrib.get("source") or "").strip(),
                "target_id": (elem.attrib.get("target") or "").strip(),
                "type": data.get("type") or data.get("etype"),
                "label": data.get("label") or data.get("elabel") or "",
                "confidence": data.get("confidence") or "medium",
                "properties": _json_object(data.get("properties")),
            }
            if data.get("observed_at"):
                raw["observed_at"] = data["observed_at"]
            if data.get("run_id"):
                raw["run_id"] = data["run_id"]
            edges.append(raw)
    return nodes, edges


def import_graph_json(
    store: GraphStore | None,
    payload: dict[str, Any] | str | Path,
    *,
    dry_run: bool = False,
) -> dict[str, int]:
    """Import a JSON graph bundle into the graph store (merge/upsert semantics)."""
    nodes, edges, evidence = _load_json_payload(payload)
    return _apply_bundle(store, nodes=nodes, edges=edges, evidence=evidence, dry_run=dry_run)


def import_graph_graphml(
    store: GraphStore | None,
    xml_text: str,
    *,
    dry_run: bool = False,
) -> dict[str, int]:
    """Import a GraphML document into the graph store (nodes and edges)."""
    nodes, edges = _parse_graphml(xml_text)
    return _apply_bundle(store, nodes=nodes, edges=edges, evidence=[], dry_run=dry_run)


def import_graph_file(
    path: str | Path,
    *,
    fmt: str | None = None,
    store: GraphStore | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Import a graph bundle file (JSON or GraphML) into the graph store."""
    source = Path(path)
    if not source.exists():
        raise ValidationError(f"Graph file not found: {source}")
    chosen = (fmt or source.suffix.lstrip(".") or "json").strip().lower()
    if chosen not in {"json", "xml", "graphml"}:
        raise ValidationError("Graph import format must be json or graphml.")
    if chosen in {"xml", "graphml"}:
        try:
            xml_text = source.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValidationError(f"Could not read graph file '{source}': {exc}") from exc
        return import_graph_graphml(store, xml_text, dry_run=dry_run)
    return import_graph_json(store, source, dry_run=dry_run)
