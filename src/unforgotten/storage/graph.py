from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from unforgotten.config.paths import get_paths
from unforgotten.core.graph import (
    Confidence,
    Edge,
    EdgeType,
    Entity,
    EntityType,
    Evidence,
    utc_now_iso,
)

LAYOUT_SCHEMA = "unforgotten.layout/1"
MAX_LAYOUT_NAME_LENGTH = 80
MAX_LAYOUT_POSITIONS = 5000
LAYOUT_COORD_LIMIT = 100000.0


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _normalize_layout_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("layout must be a JSON object")
    schema = payload.get("schema")
    if schema not in (None, "", LAYOUT_SCHEMA):
        raise ValueError("unsupported layout schema")
    root_id = payload.get("root_id")
    if not isinstance(root_id, str) or not root_id.strip():
        raise ValueError("layout root_id is required")
    root_id = root_id.strip()
    raw_positions = payload.get("positions")
    if not isinstance(raw_positions, dict) or not raw_positions:
        raise ValueError("layout positions must be a non-empty object")
    if len(raw_positions) > MAX_LAYOUT_POSITIONS:
        raise ValueError(f"layout has more than {MAX_LAYOUT_POSITIONS} positions")
    positions: dict[str, dict[str, float]] = {}
    for node_id, coords in raw_positions.items():
        if not isinstance(node_id, str) or not node_id or not isinstance(coords, dict):
            continue
        x = _finite_number(coords.get("x"))
        y = _finite_number(coords.get("y"))
        if x is None or y is None:
            continue
        positions[node_id] = {
            "x": round(max(-LAYOUT_COORD_LIMIT, min(LAYOUT_COORD_LIMIT, x)), 1),
            "y": round(max(-LAYOUT_COORD_LIMIT, min(LAYOUT_COORD_LIMIT, y)), 1),
        }
    if not positions:
        raise ValueError("layout positions must contain at least one finite point")
    raw_view = payload.get("view")
    view: dict[str, float] = {}
    if raw_view is not None:
        if not isinstance(raw_view, dict):
            raise ValueError("layout view must be a JSON object")
        for key, limit in (("x", LAYOUT_COORD_LIMIT), ("y", LAYOUT_COORD_LIMIT), ("k", 100.0)):
            number = _finite_number(raw_view.get(key))
            if number is not None:
                view[key] = round(max(-limit, min(limit, number)), 4 if key == "k" else 1)
    return {
        "schema": LAYOUT_SCHEMA,
        "root_id": root_id,
        "positions": positions,
        "view": view,
        "savedAt": utc_now_iso(),
    }


def _normalize_layout_name(name: Any) -> str:
    if not isinstance(name, str):
        raise ValueError("layout name is required")
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("layout name is required")
    if len(cleaned) > MAX_LAYOUT_NAME_LENGTH:
        raise ValueError(f"layout name exceeds {MAX_LAYOUT_NAME_LENGTH} characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError("layout name contains control characters")
    return cleaned


class GraphStore:
    """SQLite-backed graph store for cases, entities, edges, and evidence."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or get_paths().graph_db
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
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
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS nodes (
                    id TEXT PRIMARY KEY,
                    type TEXT NOT NULL,
                    label TEXT NOT NULL,
                    value TEXT NOT NULL,
                    properties_json TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS edges (
                    id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    type TEXT NOT NULL,
                    label TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    properties_json TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    run_id TEXT,
                    FOREIGN KEY(source_id) REFERENCES nodes(id) ON DELETE CASCADE,
                    FOREIGN KEY(target_id) REFERENCES nodes(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS evidence (
                    id TEXT PRIMARY KEY,
                    subject_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    source TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    raw_ref TEXT,
                    data_json TEXT NOT NULL,
                    FOREIGN KEY(subject_id) REFERENCES nodes(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_nodes_type ON nodes(type);
                CREATE INDEX IF NOT EXISTS idx_nodes_value ON nodes(value);
                CREATE INDEX IF NOT EXISTS idx_edges_source ON edges(source_id);
                CREATE INDEX IF NOT EXISTS idx_edges_target ON edges(target_id);
                CREATE INDEX IF NOT EXISTS idx_edges_type ON edges(type);
                CREATE TABLE IF NOT EXISTS layouts (
                    name TEXT PRIMARY KEY,
                    root_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    saved_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_evidence_subject ON evidence(subject_id);
                CREATE INDEX IF NOT EXISTS idx_layouts_root ON layouts(root_id);
                """
            )

    def upsert_entity(self, entity: Entity) -> Entity:
        with self._connection() as conn:
            existing = conn.execute(
                "SELECT properties_json, first_seen, label FROM nodes WHERE id = ?",
                (entity.id,),
            ).fetchone()
            props = dict(entity.properties)
            first_seen = entity.first_seen
            label = entity.label
            if existing:
                old_props = json.loads(existing["properties_json"] or "{}")
                old_props.update(props)
                props = old_props
                if existing["first_seen"] and existing["first_seen"] < first_seen:
                    first_seen = existing["first_seen"]
                # Keep a richer label over a raw-value fallback.
                if (
                    label == entity.value
                    and existing["label"]
                    and existing["label"] != entity.value
                ):
                    label = existing["label"]
            conn.execute(
                """
                INSERT INTO nodes(id, type, label, value, properties_json, first_seen, last_seen)
                VALUES(?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    label=excluded.label,
                    value=excluded.value,
                    properties_json=excluded.properties_json,
                    first_seen=excluded.first_seen,
                    last_seen=excluded.last_seen
                """,
                (
                    entity.id,
                    entity.type.value,
                    label,
                    entity.value,
                    json.dumps(props, ensure_ascii=False),
                    first_seen,
                    entity.last_seen,
                ),
            )
        return entity

    def upsert_edge(self, edge: Edge) -> Edge:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO edges(
                    id, source_id, target_id, type, label, confidence,
                    properties_json, observed_at, run_id
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    label=excluded.label,
                    confidence=excluded.confidence,
                    properties_json=excluded.properties_json,
                    observed_at=excluded.observed_at,
                    run_id=excluded.run_id
                """,
                (
                    edge.id,
                    edge.source_id,
                    edge.target_id,
                    edge.type.value,
                    edge.label,
                    edge.confidence.value,
                    json.dumps(edge.properties, ensure_ascii=False),
                    edge.observed_at,
                    edge.run_id,
                ),
            )
        return edge

    def add_evidence(self, evidence: Evidence) -> Evidence:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO evidence(
                    id, subject_id, kind, summary, source, observed_at, confidence, raw_ref, data_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evidence.id,
                    evidence.subject_id,
                    evidence.kind,
                    evidence.summary,
                    evidence.source,
                    evidence.observed_at,
                    evidence.confidence.value,
                    evidence.raw_ref,
                    json.dumps(evidence.data, ensure_ascii=False),
                ),
            )
        return evidence

    def get_evidence(self, evidence_id: str) -> Evidence | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        return self._row_to_evidence(row) if row is not None else None

    def delete_evidence(self, evidence_id: str) -> bool:
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM evidence WHERE id = ?", (evidence_id,))
        return bool(cur.rowcount)

    def update_evidence(
        self,
        evidence_id: str,
        *,
        kind: str | None = None,
        summary: str | None = None,
        source: str | None = None,
        observed_at: str | None = None,
        confidence: Confidence | None = None,
        raw_ref: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> Evidence:
        """Edit an evidence record in place, preserving unspecified fields.

        Evidence ids are content hashes, so changed kind/summary/source/raw_ref/time
        moves the row to its new deterministic id and removes the old one.
        """
        existing = self.get_evidence(evidence_id)
        if existing is None:
            raise ValueError(f"Evidence not found: {evidence_id}")
        kind_value = existing.kind if kind is None else str(kind).strip()
        if not kind_value:
            raise ValueError("kind cannot be empty")
        summary_value = existing.summary if summary is None else " ".join(str(summary).split())
        if not summary_value:
            raise ValueError("summary is required")
        source_value = existing.source if source is None else str(source).strip()
        if not source_value:
            raise ValueError("source cannot be empty")
        updated = Evidence.create(
            existing.subject_id,
            kind=kind_value,
            summary=summary_value,
            source=source_value,
            observed_at=observed_at or existing.observed_at,
            confidence=confidence if confidence is not None else existing.confidence,
            raw_ref=raw_ref if raw_ref is not None else existing.raw_ref,
            data=data if data is not None else existing.data,
        )
        if updated.id != existing.id:
            self.delete_evidence(existing.id)
        return self.add_evidence(updated)

    def get_entity(self, entity_id: str) -> Entity | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM nodes WHERE id = ?", (entity_id,)).fetchone()
        if row is None:
            return None
        return self._row_to_entity(row)

    def list_entities(
        self,
        *,
        entity_type: EntityType | str | None = None,
        search: str | None = None,
        limit: int = 200,
    ) -> list[Entity]:
        clauses: list[str] = []
        params: list[Any] = []
        if entity_type is not None:
            clauses.append("type = ?")
            params.append(EntityType(entity_type).value)
        needle = (search or "").strip().lower()
        if needle:
            like = f"%{needle}%"
            clauses.append("(lower(id) LIKE ? OR lower(label) LIKE ? OR lower(value) LIKE ?)")
            params.extend([like, like, like])
        query = "SELECT * FROM nodes"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY last_seen DESC LIMIT ?"
        params.append(max(1, limit))
        with self._connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_entity(row) for row in rows]

    def list_edges(
        self, *, source_id: str | None = None, target_id: str | None = None, limit: int = 500
    ) -> list[Edge]:
        clauses: list[str] = []
        params: list[Any] = []
        if source_id:
            clauses.append("source_id = ?")
            params.append(source_id)
        if target_id:
            clauses.append("target_id = ?")
            params.append(target_id)
        query = "SELECT * FROM edges"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY observed_at DESC LIMIT ?"
        params.append(max(1, limit))
        with self._connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_edge(row) for row in rows]

    def list_evidence(self, *, subject_id: str | None = None, limit: int = 500) -> list[Evidence]:
        query = "SELECT * FROM evidence"
        params: list[Any] = []
        if subject_id:
            query += " WHERE subject_id = ?"
            params.append(subject_id)
        query += " ORDER BY observed_at DESC LIMIT ?"
        params.append(max(1, limit))
        with self._connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_evidence(row) for row in rows]

    def clear(self) -> dict[str, int]:
        """Delete all graph data. Returns deleted row counts by table."""
        with self._connection() as conn:
            counts = {}
            for table in ("evidence", "edges", "layouts", "nodes"):
                cur = conn.execute(f"SELECT COUNT(*) AS n FROM {table}")
                row = cur.fetchone()
                counts[table] = int(row["n"] if row else 0)
                conn.execute(f"DELETE FROM {table}")
        return counts

    def create_case(self, name: str, *, description: str = "") -> Entity:
        """Create a case/workspace entity."""
        from uuid import uuid4

        from unforgotten.core.graph import Entity as _Entity
        from unforgotten.core.graph import EntityType as _EntityType
        from unforgotten.core.graph import utc_now_iso

        clean = " ".join(name.strip().split())
        if not clean:
            raise ValueError("case name cannot be empty")
        now = utc_now_iso()
        case = _Entity(
            id=f"case:{uuid4().hex[:16]}",
            type=_EntityType.CASE,
            label=clean,
            value=clean,
            properties={"description": description.strip()} if description.strip() else {},
            first_seen=now,
            last_seen=now,
        )
        return self.upsert_entity(case)

    def list_cases(self, limit: int = 200) -> list[Entity]:
        return self.list_entities(entity_type=EntityType.CASE, limit=limit)

    def get_case(self, case_id: str) -> Entity | None:
        entity = self.get_entity(case_id)
        if entity is None or entity.type != EntityType.CASE:
            return None
        return entity

    def add_entity_to_case(
        self,
        case_id: str,
        entity_id: str,
        *,
        confidence: Confidence = Confidence.HIGH,
        run_id: str | None = None,
        observed_at: str | None = None,
    ) -> Edge:
        case = self.get_case(case_id)
        if case is None:
            raise ValueError(f"Case not found: {case_id}")
        entity = self.get_entity(entity_id)
        if entity is None:
            raise ValueError(f"Entity not found: {entity_id}")
        if entity.id == case.id:
            raise ValueError("Cannot attach a case to itself")
        edge = Edge.create(
            entity.id,
            case.id,
            EdgeType.PART_OF_CASE,
            label="part of case",
            confidence=confidence,
            properties={"case_id": case.id},
            observed_at=observed_at,
            run_id=run_id,
        )
        return self.upsert_edge(edge)

    def case_members(self, case_id: str, *, limit: int = 200) -> list[Entity]:
        case = self.get_case(case_id)
        if case is None:
            raise ValueError(f"Case not found: {case_id}")
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT n.*
                FROM edges e
                JOIN nodes n ON n.id = e.source_id
                WHERE e.target_id = ? AND e.type = ?
                ORDER BY e.observed_at DESC
                LIMIT ?
                """,
                (case_id, EdgeType.PART_OF_CASE.value, max(1, limit)),
            ).fetchall()
        seen: set[str] = set()
        out: list[Entity] = []
        for row in rows:
            entity = self._row_to_entity(row)
            if entity.id in seen:
                continue
            seen.add(entity.id)
            out.append(entity)
        return out

    def case_member_count(self, case_id: str) -> int:
        case = self.get_case(case_id)
        if case is None:
            raise ValueError(f"Case not found: {case_id}")
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT COUNT(DISTINCT source_id) AS n
                FROM edges
                WHERE target_id = ? AND type = ?
                """,
                (case_id, EdgeType.PART_OF_CASE.value),
            ).fetchone()
        return int(row["n"] if row else 0)

    def remove_entity_from_case(self, case_id: str, entity_id: str) -> int:
        case = self.get_case(case_id)
        if case is None:
            raise ValueError(f"Case not found: {case_id}")
        entity = self.get_entity(entity_id)
        if entity is None:
            raise ValueError(f"Entity not found: {entity_id}")
        with self._connection() as conn:
            cur = conn.execute(
                """
                DELETE FROM edges
                WHERE source_id = ? AND target_id = ? AND type = ?
                """,
                (entity.id, case.id, EdgeType.PART_OF_CASE.value),
            )
        return int(cur.rowcount or 0)

    def subgraph(self, root_id: str, *, depth: int = 1, limit: int = 500) -> dict[str, Any]:
        """Return nodes/edges/evidence within N hops of root_id (BFS)."""
        depth = max(0, min(depth, 4))
        limit = max(1, limit)
        visited_nodes: set[str] = set()
        frontier: set[str] = {root_id}
        edges: list[Edge] = []
        seen_edges: set[str] = set()

        for _ in range(depth + 1):
            if not frontier or len(visited_nodes) >= limit:
                break
            next_frontier: set[str] = set()
            for node_id in list(frontier):
                if node_id in visited_nodes or len(visited_nodes) >= limit:
                    continue
                visited_nodes.add(node_id)
                with self._connection() as conn:
                    rows = conn.execute(
                        """
                        SELECT * FROM edges
                        WHERE source_id = ? OR target_id = ?
                        ORDER BY observed_at DESC
                        LIMIT ?
                        """,
                        (node_id, node_id, limit),
                    ).fetchall()
                for row in rows:
                    edge = self._row_to_edge(row)
                    if edge.id in seen_edges:
                        continue
                    seen_edges.add(edge.id)
                    edges.append(edge)
                    if edge.source_id not in visited_nodes:
                        next_frontier.add(edge.source_id)
                    if edge.target_id not in visited_nodes:
                        next_frontier.add(edge.target_id)
            frontier = next_frontier

        nodes = [self.get_entity(node_id) for node_id in visited_nodes]
        node_dicts = [node.to_dict() for node in nodes if node is not None]
        evidence: list[dict[str, Any]] = []
        if visited_nodes:
            placeholders = ",".join("?" for _ in visited_nodes)
            params: list[Any] = [*visited_nodes, max(1, limit)]
            with self._connection() as conn:
                rows = conn.execute(
                    f"""
                    SELECT * FROM evidence
                    WHERE subject_id IN ({placeholders})
                    ORDER BY observed_at DESC
                    LIMIT ?
                    """,
                    params,
                ).fetchall()
            evidence = [self._row_to_evidence(row).to_dict() for row in rows]
        return {
            "root_id": root_id,
            "depth": depth,
            "nodes": node_dicts,
            "edges": [edge.to_dict() for edge in edges],
            "evidence": evidence,
        }

    def find_entity(self, value: str) -> Entity | None:
        """Resolve an entity by exact id, then by value (case-insensitive, username first)."""
        text = str(value or "").strip()
        if not text:
            return None
        direct = self.get_entity(text)
        if direct is not None:
            return direct
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM nodes
                WHERE value = ? COLLATE NOCASE
                ORDER BY CASE WHEN type = 'username' THEN 0 ELSE 1 END, id
                LIMIT 1
                """,
                (text,),
            ).fetchone()
        return self._row_to_entity(row) if row is not None else None

    def shortest_path(
        self,
        source_id: str,
        target_id: str,
        *,
        max_depth: int = 5,
        max_nodes: int = 5000,
        directed: bool = False,
    ) -> dict[str, Any] | None:
        """Return the shortest edge chain between two entities (BFS).

        Traversal is undirected by default; ``directed=True`` follows edges from
        source to target only. Returns None when either endpoint does not exist.
        """
        max_depth = max(0, min(int(max_depth), 8))
        max_nodes = max(1, min(int(max_nodes), 20000))
        source = self.get_entity(source_id)
        target = self.get_entity(target_id)
        if source is None or target is None:
            return None
        base: dict[str, Any] = {
            "source": source.to_dict(),
            "target": target.to_dict(),
            "max_depth": max_depth,
            "directed": bool(directed),
        }
        if source_id == target_id:
            return {**base, "found": True, "hops": 0, "nodes": [source.to_dict()], "edges": []}

        parent: dict[str, tuple[str | None, Edge | None]] = {source_id: (None, None)}
        frontier: list[str] = [source_id]
        depth = 0
        found = False
        with self._connection() as conn:
            while frontier and depth < max_depth and not found and len(parent) < max_nodes:
                next_frontier: list[str] = []
                for node_id in frontier:
                    rows = conn.execute(
                        "SELECT * FROM edges WHERE source_id = ? OR target_id = ?",
                        (node_id, node_id),
                    ).fetchall()
                    for row in rows:
                        edge = self._row_to_edge(row)
                        if edge.source_id == node_id:
                            neighbor = edge.target_id
                        elif not directed and edge.target_id == node_id:
                            neighbor = edge.source_id
                        else:
                            continue
                        if neighbor == node_id or neighbor in parent:
                            continue
                        parent[neighbor] = (node_id, edge)
                        next_frontier.append(neighbor)
                        if neighbor == target_id:
                            found = True
                            break
                        if len(parent) >= max_nodes:
                            break
                    if found or len(parent) >= max_nodes:
                        break
                frontier = next_frontier
                depth += 1

        if target_id not in parent:
            return {
                **base,
                "found": False,
                "hops": None,
                "nodes": [],
                "edges": [],
                "explored": len(parent),
            }

        chain_ids: list[str] = []
        chain_edges: list[Edge] = []
        cursor: str | None = target_id
        while cursor is not None:
            chain_ids.append(cursor)
            previous, edge = parent[cursor]
            if edge is not None:
                chain_edges.append(edge)
            cursor = previous
        chain_ids.reverse()
        chain_edges.reverse()
        nodes = []
        for node_id in chain_ids:
            entity = self.get_entity(node_id)
            if entity is not None:
                nodes.append(entity.to_dict())
        return {
            **base,
            "found": True,
            "hops": len(chain_edges),
            "nodes": nodes,
            "edges": [edge.to_dict() for edge in chain_edges],
            "explored": len(parent),
        }

    def timeline(
        self,
        *,
        subject_id: str | None = None,
        case_id: str | None = None,
        kind: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        """Return evidence in reverse chronological order with subject labels.

        ``case_id`` scopes to evidence on the case itself and on any entity attached
        to it through a ``part_of_case`` edge (single join, no subject-list cap).
        """
        limit = max(1, min(int(limit), 1000))
        join = ""
        clauses: list[str] = []
        params: list[Any] = []
        if case_id:
            join = (
                " LEFT JOIN edges ce ON ce.source_id = ev.subject_id"
                " AND ce.target_id = ? AND ce.type = 'part_of_case'"
            )
            clauses.append("(ev.subject_id = ? OR ce.source_id IS NOT NULL)")
            params.extend([case_id, case_id])
        if subject_id:
            clauses.append("ev.subject_id = ?")
            params.append(subject_id)
        if kind:
            clauses.append("ev.kind = ?")
            params.append(kind)
        if since:
            clauses.append("ev.observed_at >= ?")
            params.append(since)
        if until:
            clauses.append("ev.observed_at <= ?")
            params.append(until)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connection() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(DISTINCT ev.id) AS n FROM evidence ev{join}{where}",
                params,
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT DISTINCT ev.* FROM evidence ev{join}{where}
                ORDER BY ev.observed_at DESC, ev.id ASC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
            subjects: dict[str, sqlite3.Row] = {}
            subject_ids = {row["subject_id"] for row in rows}
            if subject_ids:
                placeholders = ",".join("?" for _ in subject_ids)
                for srow in conn.execute(
                    f"SELECT id, type, label, value FROM nodes WHERE id IN ({placeholders})",
                    list(subject_ids),
                ).fetchall():
                    subjects[srow["id"]] = srow

        items: list[dict[str, Any]] = []
        kinds: dict[str, int] = {}
        for row in rows:
            evidence = self._row_to_evidence(row)
            item = evidence.to_dict()
            subject = subjects.get(evidence.subject_id)
            item["subject_type"] = str(subject["type"]) if subject is not None else ""
            item["subject_label"] = (
                str(subject["label"] or subject["value"]) if subject is not None else ""
            )
            items.append(item)
            kinds[evidence.kind] = kinds.get(evidence.kind, 0) + 1
        return {
            "items": items,
            "total": int(total_row["n"] if total_row else 0),
            "returned": len(items),
            "limit": limit,
            "kinds": dict(sorted(kinds.items())),
            "subject_id": subject_id,
            "case_id": case_id,
            "kind": kind,
            "since": since,
            "until": until,
        }

    def search(
        self,
        query: str,
        *,
        entity_type: EntityType | str | None = None,
        case_id: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Case-insensitive substring search across entities, evidence, and edges.

        ``entity_type`` narrows entity matches to that type and evidence/edge matches
        to subjects/endpoints of that type. ``case_id`` scopes to the case itself,
        its ``part_of_case`` members, and edges touching them.
        """
        text = " ".join(str(query or "").split())
        if not text:
            raise ValueError("query is required")
        limit = max(1, min(int(limit), 200))
        like = f"%{text.lower()}%"
        kind = EntityType(entity_type) if entity_type is not None else None

        def _nodes(conn: sqlite3.Connection, ids: set[str]) -> dict[str, sqlite3.Row]:
            if not ids:
                return {}
            placeholders = ",".join("?" for _ in ids)
            rows = conn.execute(
                f"SELECT id, type, label, value FROM nodes WHERE id IN ({placeholders})",
                list(ids),
            ).fetchall()
            return {row["id"]: row for row in rows}

        entity_clauses = [
            "(lower(id) LIKE ? OR lower(label) LIKE ? OR lower(value) LIKE ?"
            " OR lower(properties_json) LIKE ?)"
        ]
        entity_params: list[Any] = [like, like, like, like]
        if kind is not None:
            entity_clauses.append("type = ?")
            entity_params.append(kind.value)
        if case_id is not None:
            entity_clauses.append(
                "(id = ? OR id IN (SELECT source_id FROM edges WHERE target_id = ? AND type = ?))"
            )
            entity_params.extend([case_id, case_id, EdgeType.PART_OF_CASE.value])

        ev_join = ""
        ev_clauses = [
            "(lower(ev.summary) LIKE ? OR lower(ev.source) LIKE ? OR lower(ev.kind) LIKE ?"
            " OR lower(ev.data_json) LIKE ? OR lower(COALESCE(ev.raw_ref, '')) LIKE ?)"
        ]
        ev_params: list[Any] = []
        if case_id is not None:
            ev_join += (
                " LEFT JOIN edges ce ON ce.source_id = ev.subject_id"
                " AND ce.target_id = ? AND ce.type = ?"
            )
            ev_params.extend([case_id, EdgeType.PART_OF_CASE.value])
            ev_clauses.append("(ev.subject_id = ? OR ce.source_id IS NOT NULL)")
        ev_params.extend([like, like, like, like, like])
        if case_id is not None:
            ev_params.append(case_id)
        if kind is not None:
            ev_join += " JOIN nodes sn ON sn.id = ev.subject_id"
            ev_clauses.append("sn.type = ?")
            ev_params.append(kind.value)

        edge_clauses = ["(lower(e.label) LIKE ? OR lower(e.type) LIKE ?)"]
        edge_params: list[Any] = [like, like]
        if case_id is not None:
            edge_clauses.append(
                "(e.source_id = ? OR e.target_id = ?"
                " OR e.source_id IN (SELECT source_id FROM edges WHERE target_id = ? AND type = ?)"
                " OR e.target_id IN (SELECT source_id FROM edges WHERE target_id = ? AND type = ?))"
            )
            edge_params.extend(
                [
                    case_id,
                    case_id,
                    case_id,
                    EdgeType.PART_OF_CASE.value,
                    case_id,
                    EdgeType.PART_OF_CASE.value,
                ]
            )
        if kind is not None:
            edge_clauses.append(
                "(e.source_id IN (SELECT id FROM nodes WHERE type = ?)"
                " OR e.target_id IN (SELECT id FROM nodes WHERE type = ?))"
            )
            edge_params.extend([kind.value, kind.value])

        with self._connection() as conn:
            entity_rows = conn.execute(
                "SELECT * FROM nodes WHERE "
                + " AND ".join(entity_clauses)
                + " ORDER BY last_seen DESC, id LIMIT ?",
                [*entity_params, limit],
            ).fetchall()
            ev_rows = conn.execute(
                "SELECT DISTINCT ev.* FROM evidence ev"
                + ev_join
                + " WHERE "
                + " AND ".join(ev_clauses)
                + " ORDER BY ev.observed_at DESC, ev.id ASC LIMIT ?",
                [*ev_params, limit],
            ).fetchall()
            edge_rows = conn.execute(
                "SELECT DISTINCT e.* FROM edges e WHERE "
                + " AND ".join(edge_clauses)
                + " ORDER BY e.observed_at DESC, e.id LIMIT ?",
                [*edge_params, limit],
            ).fetchall()
            node_ids = {row["subject_id"] for row in ev_rows}
            node_ids.update(row["source_id"] for row in edge_rows)
            node_ids.update(row["target_id"] for row in edge_rows)
            index = _nodes(conn, node_ids)

        entities = [self._row_to_entity(row).to_dict() for row in entity_rows]
        evidence: list[dict[str, Any]] = []
        for row in ev_rows:
            item = self._row_to_evidence(row).to_dict()
            subject = index.get(item["subject_id"])
            item["subject_type"] = str(subject["type"]) if subject is not None else ""
            item["subject_label"] = (
                str(subject["label"] or subject["value"]) if subject is not None else ""
            )
            evidence.append(item)
        edges: list[dict[str, Any]] = []
        for row in edge_rows:
            item = self._row_to_edge(row).to_dict()
            for side in ("source", "target"):
                node = index.get(item[f"{side}_id"])
                item[f"{side}_label"] = (
                    str(node["label"] or node["value"]) if node is not None else ""
                )
                item[f"{side}_type"] = str(node["type"]) if node is not None else ""
            edges.append(item)
        return {
            "query": text,
            "type": kind.value if kind is not None else None,
            "case_id": case_id,
            "limit": limit,
            "entities": entities,
            "evidence": evidence,
            "edges": edges,
            "counts": {
                "entities": len(entities),
                "evidence": len(evidence),
                "edges": len(edges),
            },
        }

    def case_metrics(self, case_id: str) -> dict[str, Any]:
        """Aggregate dashboard metrics for one case and its ``part_of_case`` members.

        Covers the case entity itself plus every direct member: counts by member type,
        edge type, and evidence kind, the observed evidence window, and the five most
        connected members (edge degree within the scope, then evidence count).
        """
        case = self.get_case(case_id)
        if case is None:
            raise ValueError(f"Case not found: {case_id}")
        with self._connection() as conn:
            member_rows = conn.execute(
                """
                SELECT n.*
                FROM edges e
                JOIN nodes n ON n.id = e.source_id
                WHERE e.target_id = ? AND e.type = ?
                ORDER BY e.observed_at DESC
                """,
                (case_id, EdgeType.PART_OF_CASE.value),
            ).fetchall()
            members: list[Entity] = []
            seen: set[str] = set()
            for row in member_rows:
                entity = self._row_to_entity(row)
                if entity.id not in seen:
                    seen.add(entity.id)
                    members.append(entity)
            scope_ids = sorted({case_id, *(member.id for member in members)})
            placeholders = ",".join("?" for _ in scope_ids)
            edge_rows = conn.execute(
                f"SELECT * FROM edges WHERE source_id IN ({placeholders})"
                f" OR target_id IN ({placeholders})",
                [*scope_ids, *scope_ids],
            ).fetchall()
            evidence_rows = conn.execute(
                f"SELECT * FROM evidence WHERE subject_id IN ({placeholders})"
                " ORDER BY observed_at DESC, id",
                scope_ids,
            ).fetchall()

        member_types: dict[str, int] = {}
        for member in members:
            key = member.type.value
            member_types[key] = member_types.get(key, 0) + 1
        edge_types: dict[str, int] = {}
        degree: dict[str, int] = {}
        for row in edge_rows:
            edge_type = str(row["type"])
            edge_types[edge_type] = edge_types.get(edge_type, 0) + 1
            for side in ("source_id", "target_id"):
                node_id = str(row[side])
                degree[node_id] = degree.get(node_id, 0) + 1
        evidence_kinds: dict[str, int] = {}
        evidence_by_subject: dict[str, int] = {}
        for row in evidence_rows:
            kind = str(row["kind"])
            evidence_kinds[kind] = evidence_kinds.get(kind, 0) + 1
            subject_id = str(row["subject_id"])
            evidence_by_subject[subject_id] = evidence_by_subject.get(subject_id, 0) + 1
        observed = [str(row["observed_at"]) for row in evidence_rows if row["observed_at"]]
        top_members = sorted(
            (
                {
                    "id": member.id,
                    "type": member.type.value,
                    "label": member.label,
                    "value": member.value,
                    "edges": degree.get(member.id, 0),
                    "evidence": evidence_by_subject.get(member.id, 0),
                }
                for member in members
            ),
            key=lambda item: (-item["edges"], -item["evidence"], item["label"] or item["value"]),
        )[:5]
        return {
            "case_id": case.id,
            "label": case.label,
            "description": str(case.properties.get("description", "")),
            "member_count": len(members),
            "member_types": dict(sorted(member_types.items())),
            "edge_count": len(edge_rows),
            "edge_types": dict(sorted(edge_types.items())),
            "evidence_count": len(evidence_rows),
            "evidence_kinds": dict(sorted(evidence_kinds.items())),
            "first_observed": min(observed) if observed else None,
            "last_observed": max(observed) if observed else None,
            "top_members": top_members,
        }

    def merge_entities(self, primary_id: str, duplicate_id: str) -> dict[str, Any]:
        """Fold ``duplicate_id`` into ``primary_id`` and delete the duplicate.

        Edges touching the duplicate are rewritten to the primary (self-loops and
        colliding edge ids are dropped), evidence is re-pointed, missing primary
        properties are filled from the duplicate, and ``merged_from`` records the
        merged duplicate ids for provenance.
        """
        if primary_id == duplicate_id:
            raise ValueError("Cannot merge an entity into itself")
        primary = self.get_entity(primary_id)
        if primary is None:
            raise ValueError(f"Entity not found: {primary_id}")
        duplicate = self.get_entity(duplicate_id)
        if duplicate is None:
            raise ValueError(f"Entity not found: {duplicate_id}")

        edges_moved = 0
        edges_dropped = 0
        added_properties: list[str] = []
        label = primary.label
        if label == primary.value and duplicate.label and duplicate.label != duplicate.value:
            label = duplicate.label
        last_seen = max(primary.last_seen, duplicate.last_seen)

        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM edges WHERE source_id = ? OR target_id = ?",
                (duplicate.id, duplicate.id),
            ).fetchall()
            conn.execute(
                "DELETE FROM edges WHERE source_id = ? OR target_id = ?",
                (duplicate.id, duplicate.id),
            )
            seen_ids: set[str] = set()
            for row in rows:
                edge = self._row_to_edge(row)
                source = primary.id if edge.source_id == duplicate.id else edge.source_id
                target = primary.id if edge.target_id == duplicate.id else edge.target_id
                if source == target:
                    edges_dropped += 1
                    continue
                rewritten = Edge.create(
                    source,
                    target,
                    edge.type,
                    label=edge.label or None,
                    confidence=edge.confidence,
                    properties=edge.properties,
                    observed_at=edge.observed_at,
                    run_id=edge.run_id,
                )
                if rewritten.id in seen_ids:
                    edges_dropped += 1
                    continue
                seen_ids.add(rewritten.id)
                conn.execute(
                    """
                    INSERT INTO edges(
                        id, source_id, target_id, type, label, confidence,
                        properties_json, observed_at, run_id
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        label=excluded.label,
                        confidence=excluded.confidence,
                        properties_json=excluded.properties_json,
                        observed_at=excluded.observed_at,
                        run_id=excluded.run_id
                    """,
                    (
                        rewritten.id,
                        rewritten.source_id,
                        rewritten.target_id,
                        rewritten.type.value,
                        rewritten.label,
                        rewritten.confidence.value,
                        json.dumps(rewritten.properties, ensure_ascii=False),
                        rewritten.observed_at,
                        rewritten.run_id,
                    ),
                )
                edges_moved += 1

            cur = conn.execute(
                "UPDATE evidence SET subject_id = ? WHERE subject_id = ?",
                (primary.id, duplicate.id),
            )
            evidence_moved = int(cur.rowcount or 0)

            properties = dict(primary.properties)
            for key, value in duplicate.properties.items():
                if key not in properties:
                    properties[key] = value
                    added_properties.append(key)
            merged_from = list(properties.get("merged_from") or [])
            if duplicate.id not in merged_from:
                merged_from.append(duplicate.id)
            properties["merged_from"] = merged_from
            conn.execute(
                "UPDATE nodes SET label = ?, properties_json = ?, last_seen = ? WHERE id = ?",
                (
                    label,
                    json.dumps(properties, ensure_ascii=False),
                    last_seen,
                    primary.id,
                ),
            )
            conn.execute("DELETE FROM nodes WHERE id = ?", (duplicate.id,))

        refreshed = self.get_entity(primary.id) or primary
        return {
            "primary": refreshed.to_dict(),
            "merged_id": duplicate.id,
            "edges_moved": edges_moved,
            "edges_dropped": edges_dropped,
            "evidence_moved": evidence_moved,
            "properties_added": added_properties,
            "merged_at": utc_now_iso(),
        }

    def save_layout(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and upsert a named node layout for an existing root entity."""
        layout_name = _normalize_layout_name(name)
        normalized = _normalize_layout_payload(payload)
        if self.get_entity(normalized["root_id"]) is None:
            raise KeyError(normalized["root_id"])
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO layouts(name, root_id, payload_json, saved_at)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    root_id = excluded.root_id,
                    payload_json = excluded.payload_json,
                    saved_at = excluded.saved_at
                """,
                (
                    layout_name,
                    normalized["root_id"],
                    json.dumps(normalized, ensure_ascii=False),
                    normalized["savedAt"],
                ),
            )
        return {"name": layout_name, **normalized}

    def get_layout(self, name: str) -> dict[str, Any] | None:
        layout_name = _normalize_layout_name(name)
        with self._connection() as conn:
            row = conn.execute(
                "SELECT name, payload_json FROM layouts WHERE name = ?", (layout_name,)
            ).fetchone()
        if row is None:
            return None
        payload = json.loads(row["payload_json"] or "{}")
        return {"name": row["name"], **payload}

    def list_layouts(self, *, root_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 1000))
        query = "SELECT name, root_id, payload_json, saved_at FROM layouts"
        params: list[Any] = []
        if root_id:
            query += " WHERE root_id = ?"
            params.append(root_id)
        query += " ORDER BY saved_at DESC, name ASC LIMIT ?"
        params.append(bounded)
        with self._connection() as conn:
            rows = conn.execute(query, params).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            payload = json.loads(row["payload_json"] or "{}")
            items.append(
                {
                    "name": row["name"],
                    "root_id": row["root_id"],
                    "schema": payload.get("schema", LAYOUT_SCHEMA),
                    "savedAt": row["saved_at"],
                    "node_count": len(payload.get("positions") or {}),
                }
            )
        return items

    def delete_layout(self, name: str) -> bool:
        layout_name = _normalize_layout_name(name)
        with self._connection() as conn:
            cur = conn.execute("DELETE FROM layouts WHERE name = ?", (layout_name,))
            return int(cur.rowcount or 0) > 0

    @staticmethod
    def _row_to_entity(row: sqlite3.Row) -> Entity:
        return Entity(
            id=row["id"],
            type=EntityType(row["type"]),
            label=row["label"],
            value=row["value"],
            properties=json.loads(row["properties_json"] or "{}"),
            first_seen=row["first_seen"],
            last_seen=row["last_seen"],
        )

    @staticmethod
    def _row_to_edge(row: sqlite3.Row) -> Edge:
        return Edge(
            id=row["id"],
            source_id=row["source_id"],
            target_id=row["target_id"],
            type=row["type"] if isinstance(row["type"], EdgeType) else EdgeType(row["type"]),
            label=row["label"],
            confidence=Confidence(row["confidence"]),
            properties=json.loads(row["properties_json"] or "{}"),
            observed_at=row["observed_at"],
            run_id=row["run_id"],
        )

    @staticmethod
    def _row_to_evidence(row: sqlite3.Row) -> Evidence:
        return Evidence(
            id=row["id"],
            subject_id=row["subject_id"],
            kind=row["kind"],
            summary=row["summary"],
            source=row["source"],
            observed_at=row["observed_at"],
            confidence=Confidence(row["confidence"]),
            raw_ref=row["raw_ref"],
            data=json.loads(row["data_json"] or "{}"),
        )
