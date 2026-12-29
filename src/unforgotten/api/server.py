from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from unforgotten.api.ui import GRAPH_UI_HTML
from unforgotten.config.paths import get_paths
from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import Confidence, Entity, EntityType, Evidence, entity_id
from unforgotten.core.transform_registry import TransformRegistry
from unforgotten.export.case_pack import build_case_pack_bytes, case_pack_filename
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.watchlist import WatchStore

MAX_REQUEST_BODY_BYTES = 1_048_576


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return str(value)


def _string_list_field(body: dict[str, Any], key: str) -> list[str] | None:
    """Read an optional list-of-strings field, rejecting non-list values."""
    raw = body.get(key)
    if raw is None:
        return None
    if isinstance(raw, str) or not isinstance(raw, (list, tuple)):
        raise ValueError(f"{key} must be a JSON array of strings")
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, (str, int, float)) or isinstance(item, bool):
            raise ValueError(f"{key} must be a JSON array of strings")
        text = str(item).strip()
        if text:
            cleaned.append(text)
    return cleaned


class GraphApi:
    """Local graph API facade: read queries plus edit actions."""

    def __init__(
        self, store: GraphStore | None = None, watchlist: WatchStore | None = None
    ) -> None:
        self.store = store or GraphStore()
        self.watchlist = watchlist or WatchStore()

    def stats(self) -> dict[str, Any]:
        entities = self.store.list_entities(limit=100000)
        edges = self.store.list_edges(limit=100000)
        evidence = self.store.list_evidence(limit=100000)
        by_type: dict[str, int] = {}
        for entity in entities:
            key = entity.type.value
            by_type[key] = by_type.get(key, 0) + 1
        return {
            "path": str(get_paths().graph_db),
            "nodes": len(entities),
            "edges": len(edges),
            "evidence": len(evidence),
            "by_type": dict(sorted(by_type.items())),
        }

    def entities(
        self,
        *,
        entity_type: str | None = None,
        search: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        etype = EntityType(entity_type) if entity_type else None
        return [
            e.to_dict()
            for e in self.store.list_entities(entity_type=etype, search=search, limit=limit)
        ]

    def entity(self, entity_id_value: str) -> dict[str, Any] | None:
        item = self.store.get_entity(entity_id_value)
        return item.to_dict() if item else None

    def subgraph(
        self,
        *,
        root_id: str | None = None,
        username: str | None = None,
        case_id: str | None = None,
        depth: int = 2,
        limit: int = 500,
    ) -> dict[str, Any]:
        resolved = root_id
        if username:
            resolved = entity_id(EntityType.USERNAME, username)
        if case_id:
            resolved = case_id
        if not resolved:
            raise ValueError("root_id, username, or case_id is required")
        entity = self.store.get_entity(resolved)
        if entity is None:
            raise KeyError(resolved)
        return self.store.subgraph(resolved, depth=depth, limit=limit)

    def evidence(
        self,
        *,
        subject_id: str | None = None,
        username: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        resolved = subject_id
        if username:
            resolved = entity_id(EntityType.USERNAME, username)
        return [e.to_dict() for e in self.store.list_evidence(subject_id=resolved, limit=limit)]

    def cases(self, *, limit: int = 200) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for case in self.store.list_cases(limit=limit):
            item = case.to_dict()
            item["member_count"] = self.store.case_member_count(case.id)
            out.append(item)
        return out

    def case_members(self, *, case_id: str, limit: int = 200) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self.store.case_members(case_id, limit=limit)]

    def detach_case_member(self, *, case_id: str, entity_id: str) -> int:
        return self.store.remove_entity_from_case(case_id, entity_id)

    def correlate(
        self, *, username: str | None = None, limit: int = 50, min_score: int = 0
    ) -> list[dict[str, Any]]:
        from unforgotten.intelligence.correlation import correlate_graph

        rows = correlate_graph(self.store, username=username, limit=max(1, limit))
        return [row for row in rows if int(row["score"]) >= min_score]

    def path(
        self,
        *,
        source_id: str | None = None,
        target_id: str | None = None,
        source_username: str | None = None,
        target_username: str | None = None,
        max_depth: int = 5,
        directed: bool = False,
    ) -> dict[str, Any] | None:
        def _resolve(value: str | None, username: str | None) -> str | None:
            if username:
                return entity_id(EntityType.USERNAME, username)
            if not value:
                return None
            entity = self.store.find_entity(value)
            return entity.id if entity is not None else value

        source = _resolve(source_id, source_username)
        target = _resolve(target_id, target_username)
        if not source or not target:
            raise ValueError("from/from_username and to/to_username are required")
        return self.store.shortest_path(source, target, max_depth=max_depth, directed=directed)

    def create_entity(
        self,
        *,
        entity_type: str,
        value: str,
        label: str | None = None,
        properties: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        text = str(value or "").strip()
        if not text:
            raise ValueError("value is required")
        clean_label = str(label).strip() if isinstance(label, str) else ""
        entity = Entity.create(
            EntityType(entity_type),
            text,
            label=clean_label or None,
            properties=dict(properties or {}),
        )
        if not entity.value:
            raise ValueError("value is required")
        self.store.upsert_entity(entity)
        return self.entity(entity.id) or entity.to_dict()

    def create_case(self, *, name: str, description: str = "") -> dict[str, Any]:
        case = self.store.create_case(name, description=description)
        item = case.to_dict()
        item["member_count"] = 0
        return item

    def attach_case_member(self, *, case_id: str, entity_id: str) -> dict[str, Any]:
        found = self.store.find_entity(entity_id)
        resolved = found.id if found is not None else entity_id
        edge = self.store.add_entity_to_case(case_id, resolved)
        return {"case_id": case_id, "entity_id": resolved, "edge": edge.to_dict()}

    def merge_entities(self, *, primary_id: str, duplicate_id: str) -> dict[str, Any]:
        def _resolve(value: str) -> str:
            found = self.store.find_entity(value)
            return found.id if found is not None else value

        return self.store.merge_entities(_resolve(primary_id), _resolve(duplicate_id))

    def timeline(
        self,
        *,
        username: str | None = None,
        case_id: str | None = None,
        kind: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        subject_id = None
        if username:
            subject = self.store.find_entity(username)
            if subject is None:
                raise KeyError(username)
            subject_id = subject.id
        if case_id and self.store.get_case(case_id) is None:
            raise KeyError(case_id)
        result = self.store.timeline(
            subject_id=subject_id,
            case_id=case_id,
            kind=kind,
            since=since,
            until=until,
            limit=limit,
        )
        result["username"] = username
        return result

    def search(
        self,
        *,
        query: str | None = None,
        entity_type: str | None = None,
        case_id: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        text = str(query or "").strip()
        if not text:
            raise ValueError("q is required")
        etype = EntityType(entity_type) if entity_type else None
        resolved_case = None
        if case_id:
            case = self.store.get_case(case_id)
            if case is None:
                found = self.store.find_entity(case_id)
                if found is not None and found.type == EntityType.CASE:
                    case = found
            if case is None:
                raise KeyError(case_id)
            resolved_case = case.id
        return self.store.search(
            text,
            entity_type=etype,
            case_id=resolved_case,
            limit=limit,
        )

    def add_evidence(
        self,
        *,
        subject_id: str,
        kind: str = "note",
        summary: str = "",
        source: str = "analyst",
        observed_at: str | None = None,
        confidence: str | None = None,
        raw_ref: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        target = str(subject_id or "").strip()
        if not target:
            raise ValueError("subject_id is required")
        subject = self.store.find_entity(target) or self.store.get_entity(target)
        if subject is None:
            raise KeyError(target)
        text = " ".join(str(summary or "").split())
        if not text:
            raise ValueError("summary is required")
        if data is not None and not isinstance(data, dict):
            raise ValueError("data must be a JSON object")
        kind_clean = str(kind or "").strip() or "note"
        source_clean = str(source or "").strip() or "analyst"
        conf = Confidence(str(confidence).strip().lower()) if confidence else Confidence.MEDIUM
        evidence = Evidence.create(
            subject.id,
            kind=kind_clean,
            summary=text,
            source=source_clean,
            observed_at=observed_at or None,
            confidence=conf,
            raw_ref=raw_ref or None,
            data=data,
        )
        return self.store.add_evidence(evidence).to_dict()

    def update_evidence(
        self,
        *,
        evidence_id: str,
        kind: str | None = None,
        summary: str | None = None,
        source: str | None = None,
        observed_at: str | None = None,
        confidence: str | None = None,
        raw_ref: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        target = str(evidence_id or "").strip()
        if not target:
            raise ValueError("id is required")
        if self.store.get_evidence(target) is None:
            raise KeyError(target)
        if data is not None and not isinstance(data, dict):
            raise ValueError("data must be a JSON object")
        conf = Confidence(str(confidence).strip().lower()) if confidence is not None else None
        updated = self.store.update_evidence(
            target,
            kind=kind,
            summary=summary,
            source=source,
            observed_at=observed_at,
            confidence=conf,
            raw_ref=raw_ref,
            data=data,
        )
        return updated.to_dict()

    def delete_evidence(self, *, evidence_id: str) -> bool:
        target = str(evidence_id or "").strip()
        if not target:
            raise ValueError("id is required")
        if self.store.get_evidence(target) is None:
            raise KeyError(target)
        return self.store.delete_evidence(target)

    def case_summary(self, *, case_id: str | None = None) -> dict[str, Any]:
        target = str(case_id or "").strip()
        if not target:
            raise ValueError("case is required")
        case = self.store.get_case(target)
        if case is None:
            found = self.store.find_entity(target)
            if found is not None and found.type == EntityType.CASE:
                case = found
        if case is None:
            raise KeyError(target)
        return self.store.case_metrics(case.id)

    def case_pack(
        self,
        *,
        case_id: str,
        formats: str | None = None,
        depth: int = 4,
        limit: int = 5000,
    ) -> tuple[str, bytes]:
        case = self.store.get_case(case_id)
        if case is None:
            found = self.store.find_entity(case_id)
            if found is not None and found.type == EntityType.CASE:
                case = found
        if case is None:
            raise KeyError(case_id)
        payload, _manifest = build_case_pack_bytes(
            self.store, case.id, formats=formats, depth=depth, limit=limit
        )
        return case_pack_filename(case), payload

    def layouts(self, *, root_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        return self.store.list_layouts(root_id=root_id or None, limit=limit)

    def layout(self, *, name: str | None) -> dict[str, Any] | None:
        return self.store.get_layout(str(name or ""))

    def save_layout(self, *, name: str | None, layout: dict[str, Any]) -> dict[str, Any]:
        return self.store.save_layout(str(name or ""), layout)

    def delete_layout(self, *, name: str | None) -> bool:
        target = str(name or "")
        if self.store.get_layout(target) is None:
            return False
        return self.store.delete_layout(target)

    def watches(self, *, limit: int = 200) -> list[dict[str, Any]]:
        return self.watchlist.list(limit=max(1, limit))

    def watch_history(
        self, *, username: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        return self.watchlist.history(username, limit=max(1, min(limit, 1000)))

    def add_watch(
        self,
        *,
        username: str,
        platforms: list[Any] | None = None,
        categories: list[Any] | None = None,
        exclude_platforms: list[Any] | None = None,
        exclude_categories: list[Any] | None = None,
        interval_seconds: int = 21600,
    ) -> dict[str, Any]:
        return self.watchlist.add(
            username,
            platforms=platforms,
            categories=categories,
            exclude_platforms=exclude_platforms,
            exclude_categories=exclude_categories,
            interval_seconds=interval_seconds,
        )

    def remove_watch(self, *, username: str) -> bool:
        return self.watchlist.remove(username)

    def transforms(self, *, search: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        specs = TransformRegistry().specs()
        needle = (search or "").strip().lower()
        if needle:
            specs = [
                s
                for s in specs
                if needle in s.id.lower()
                or needle in s.name.lower()
                or needle in s.provider_id.lower()
                or needle in s.category.lower()
            ]
        specs = specs[: max(1, limit)]
        return [asdict(s) for s in specs]


def make_handler(api: GraphApi):
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False, default=_json_default).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(
            self, status: int, body: bytes, content_type: str, filename: str | None = None
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _q(self, key: str, default: str | None = None) -> str | None:
            qs = parse_qs(urlparse(self.path).query)
            vals = qs.get(key)
            return vals[0] if vals else default

        def _read_json(self) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError as exc:
                raise ValueError("invalid Content-Length") from exc
            if length <= 0:
                raise ValueError("request body is required")
            if length > MAX_REQUEST_BODY_BYTES:
                raise ValueError("request body too large")
            # Drain the body before validating: an early error response with unread
            # request bytes can reset the socket on Windows and hide the JSON error.
            raw = self.rfile.read(length)
            # Requiring application/json forces a CORS preflight cross-origin, which
            # this local server does not answer, so other sites cannot mutate the graph.
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                raise ValueError("Content-Type must be application/json")
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("request body must be valid JSON") from exc
            if not isinstance(payload, dict):
                raise ValueError("JSON object expected")
            return payload

        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
            return

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            try:
                if path == "/api/health":
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
                if path == "/api/graph/stats":
                    self._send_json(HTTPStatus.OK, api.stats())
                    return
                if path == "/api/entities":
                    etype = self._q("type")
                    search = self._q("search") or self._q("q")
                    limit = int(self._q("limit", "200") or "200")
                    self._send_json(
                        HTTPStatus.OK,
                        {"items": api.entities(entity_type=etype, search=search, limit=limit)},
                    )
                    return
                if path == "/api/entity":
                    item = api.entity(self._q("id", "") or "")
                    if item is None:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                        return
                    self._send_json(HTTPStatus.OK, item)
                    return
                if path == "/api/subgraph":
                    data = api.subgraph(
                        root_id=self._q("root_id") or self._q("id"),
                        username=self._q("username"),
                        case_id=self._q("case") or self._q("case_id"),
                        depth=int(self._q("depth", "2") or "2"),
                        limit=int(self._q("limit", "500") or "500"),
                    )
                    self._send_json(HTTPStatus.OK, data)
                    return
                if path == "/api/evidence":
                    items = api.evidence(
                        subject_id=self._q("subject_id") or self._q("subject"),
                        username=self._q("username"),
                        limit=int(self._q("limit", "200") or "200"),
                    )
                    self._send_json(HTTPStatus.OK, {"items": items})
                    return
                if path == "/api/cases":
                    self._send_json(
                        HTTPStatus.OK,
                        {"items": api.cases(limit=int(self._q("limit", "200") or "200"))},
                    )
                    return
                if path == "/api/case-members":
                    case_id = self._q("case") or self._q("case_id") or self._q("id")
                    if not case_id:
                        raise ValueError("case is required")
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "case_id": case_id,
                            "items": api.case_members(
                                case_id=case_id,
                                limit=int(self._q("limit", "200") or "200"),
                            ),
                        },
                    )
                    return
                if path == "/api/case-members/remove":
                    case_id = self._q("case") or self._q("case_id")
                    entity_id = self._q("entity") or self._q("entity_id")
                    if not case_id or not entity_id:
                        raise ValueError("case and entity are required")
                    removed = api.detach_case_member(case_id=case_id, entity_id=entity_id)
                    if removed <= 0:
                        self._send_json(
                            HTTPStatus.NOT_FOUND,
                            {"error": "not_found", "detail": "No case membership edge found"},
                        )
                        return
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "ok": True,
                            "case_id": case_id,
                            "entity_id": entity_id,
                            "removed": removed,
                        },
                    )
                    return
                if path == "/api/correlate":
                    items = api.correlate(
                        username=self._q("username"),
                        limit=int(self._q("limit", "50") or "50"),
                        min_score=int(self._q("min_score", "0") or "0"),
                    )
                    self._send_json(HTTPStatus.OK, {"items": items})
                    return
                if path == "/api/path":
                    directed_raw = (self._q("directed", "0") or "0").strip().lower()
                    result = api.path(
                        source_id=self._q("from") or self._q("from_id"),
                        target_id=self._q("to") or self._q("to_id"),
                        source_username=self._q("from_username"),
                        target_username=self._q("to_username"),
                        max_depth=int(self._q("max_depth", "5") or "5"),
                        directed=directed_raw in {"1", "true", "yes", "on"},
                    )
                    if result is None:
                        self._send_json(
                            HTTPStatus.NOT_FOUND,
                            {"error": "not_found", "detail": "source or target entity not found"},
                        )
                        return
                    self._send_json(HTTPStatus.OK, result)
                    return
                if path == "/api/timeline":
                    self._send_json(
                        HTTPStatus.OK,
                        api.timeline(
                            username=self._q("username"),
                            case_id=self._q("case") or self._q("case_id"),
                            kind=self._q("kind"),
                            since=self._q("since"),
                            until=self._q("until"),
                            limit=int(self._q("limit", "100") or "100"),
                        ),
                    )
                    return
                if path == "/api/case-summary":
                    self._send_json(
                        HTTPStatus.OK,
                        api.case_summary(case_id=self._q("case") or self._q("case_id")),
                    )
                    return
                if path == "/api/search":
                    self._send_json(
                        HTTPStatus.OK,
                        api.search(
                            query=self._q("q") or self._q("query"),
                            entity_type=self._q("type"),
                            case_id=self._q("case") or self._q("case_id"),
                            limit=int(self._q("limit", "50") or "50"),
                        ),
                    )
                    return
                if path == "/api/case-pack":
                    case_id = self._q("case") or self._q("case_id") or self._q("id")
                    if not case_id:
                        raise ValueError("case is required")
                    filename, payload = api.case_pack(
                        case_id=case_id,
                        formats=self._q("formats"),
                        depth=int(self._q("depth", "4") or "4"),
                        limit=int(self._q("limit", "5000") or "5000"),
                    )
                    self._send_bytes(HTTPStatus.OK, payload, "application/zip", filename)
                    return
                if path == "/api/transforms":
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "items": api.transforms(
                                search=self._q("search"),
                                limit=int(self._q("limit", "500") or "500"),
                            )
                        },
                    )
                    return
                if path == "/api/layouts":
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "items": api.layouts(
                                root_id=self._q("root_id") or self._q("root"),
                                limit=int(self._q("limit", "200") or "200"),
                            )
                        },
                    )
                    return
                if path == "/api/layout":
                    item = api.layout(name=self._q("name"))
                    if item is None:
                        self._send_json(
                            HTTPStatus.NOT_FOUND, {"error": "not_found", "name": self._q("name")}
                        )
                        return
                    self._send_json(HTTPStatus.OK, item)
                    return
                if path == "/api/watchlist":
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "items": api.watches(
                                limit=int(self._q("limit", "200") or "200"),
                            )
                        },
                    )
                    return
                if path == "/api/watch-history":
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "items": api.watch_history(
                                username=self._q("username"),
                                limit=int(self._q("limit", "50") or "50"),
                            )
                        },
                    )
                    return
                if path == "/ui":
                    body = GRAPH_UI_HTML.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if path == "/":
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "name": "unforgotten-graph-api",
                            "ok": True,
                            "endpoints": [
                                "/ui",
                                "/api/health",
                                "/api/graph/stats",
                                "/api/entities?type=username&search=alice&limit=200",
                                "/api/entity?id=<id>",
                                "/api/subgraph?username=alice&depth=2",
                                "/api/evidence?username=alice",
                                "/api/cases",
                                "/api/case-members?case=<case_id>",
                                "/api/case-members/remove?case=<case_id>&entity=<entity_id>",
                                "/api/correlate?limit=50&min_score=0",
                                "/api/transforms?search=github",
                                "/api/path?from=<id>&to=<id>&max_depth=5&directed=0",
                                "/api/timeline?username=alice&limit=100",
                                "/api/search?q=github&type=&case=&limit=50",
                                "/api/case-summary?case=<case_id>",
                                "/api/case-pack?case=<case_id>&formats=html,md",
                                "/api/layouts?root=<root_id>&limit=200",
                                "/api/layout?name=<layout_name>",
                                "/api/watchlist?limit=200",
                                "/api/watch-history?username=alice&limit=50",
                            ],
                            "mutations": [
                                "POST /api/entities {type, value, label?, properties?}",
                                "POST /api/cases {name, description?}",
                                "POST /api/case-members {case_id, entity_id}",
                                "POST /api/evidence {subject_id, kind?, summary, source?, observed_at?, confidence?, data?}",
                                "POST /api/evidence/update {id, kind?, summary?, source?, ...}",
                                "POST /api/evidence/delete {id}",
                                "POST /api/merge {primary_id, duplicate_id}",
                                "POST /api/layouts {name, layout}",
                                "POST /api/layout/delete {name}",
                                "POST /api/watch/add {username, platforms?, categories?, exclude_platforms?, exclude_categories?, interval_seconds?}",
                                "POST /api/watch/remove {username}",
                            ],
                        },
                    )
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found", "path": path})
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found", "id": str(exc)})
            except (ValueError, ValidationError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"error": "bad_request", "detail": str(exc)}
                )
            except Exception as exc:  # noqa: BLE001
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "internal_error", "detail": str(exc)},
                )

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            try:
                body = self._read_json()
                if path == "/api/entities":
                    entity_type = body.get("type") or body.get("entity_type")
                    value = body.get("value")
                    if not entity_type or not value:
                        raise ValueError("type and value are required")
                    properties = body.get("properties") or {}
                    if not isinstance(properties, dict):
                        raise ValueError("properties must be a JSON object")
                    item = api.create_entity(
                        entity_type=str(entity_type),
                        value=str(value),
                        label=body.get("label"),
                        properties=properties,
                    )
                    self._send_json(HTTPStatus.CREATED, {"ok": True, "entity": item})
                    return
                if path == "/api/cases":
                    name = body.get("name")
                    if not name:
                        raise ValueError("name is required")
                    item = api.create_case(
                        name=str(name),
                        description=str(body.get("description") or ""),
                    )
                    self._send_json(HTTPStatus.CREATED, {"ok": True, "case": item})
                    return
                if path == "/api/case-members":
                    case_id = body.get("case_id") or body.get("case")
                    member = body.get("entity_id") or body.get("entity")
                    if not case_id or not member:
                        raise ValueError("case_id and entity_id are required")
                    result = api.attach_case_member(case_id=str(case_id), entity_id=str(member))
                    self._send_json(HTTPStatus.CREATED, {"ok": True, **result})
                    return
                if path == "/api/evidence":
                    subject = body.get("subject_id") or body.get("subject")
                    if not subject:
                        raise ValueError("subject_id is required")
                    item = api.add_evidence(
                        subject_id=str(subject),
                        kind=str(body.get("kind") or "note"),
                        summary=str(body.get("summary") or ""),
                        source=str(body.get("source") or "analyst"),
                        observed_at=body.get("observed_at"),
                        confidence=body.get("confidence"),
                        raw_ref=body.get("raw_ref"),
                        data=body.get("data"),
                    )
                    self._send_json(HTTPStatus.CREATED, {"ok": True, "evidence": item})
                    return
                if path == "/api/evidence/update":
                    evidence_id = body.get("id") or body.get("evidence_id")
                    if not evidence_id:
                        raise ValueError("id is required")
                    item = api.update_evidence(
                        evidence_id=str(evidence_id),
                        kind=body.get("kind"),
                        summary=body.get("summary"),
                        source=body.get("source"),
                        observed_at=body.get("observed_at"),
                        confidence=body.get("confidence"),
                        raw_ref=body.get("raw_ref"),
                        data=body.get("data"),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, "evidence": item})
                    return
                if path == "/api/evidence/delete":
                    evidence_id = body.get("id") or body.get("evidence_id")
                    if not evidence_id:
                        raise ValueError("id is required")
                    deleted = api.delete_evidence(evidence_id=str(evidence_id))
                    self._send_json(
                        HTTPStatus.OK, {"ok": True, "id": str(evidence_id), "deleted": deleted}
                    )
                    return
                if path == "/api/merge":
                    primary = body.get("primary_id") or body.get("primary")
                    duplicate = body.get("duplicate_id") or body.get("duplicate")
                    if not primary or not duplicate:
                        raise ValueError("primary_id and duplicate_id are required")
                    result = api.merge_entities(
                        primary_id=str(primary),
                        duplicate_id=str(duplicate),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, **result})
                    return
                if path == "/api/layouts":
                    name = body.get("name")
                    layout = body.get("layout")
                    if layout is None:
                        layout = {
                            key: body[key]
                            for key in ("schema", "root_id", "positions", "view")
                            if key in body
                        }
                    if not isinstance(layout, dict):
                        raise ValueError("layout must be a JSON object")
                    item = api.save_layout(
                        name=str(name) if name is not None else None, layout=layout
                    )
                    self._send_json(HTTPStatus.CREATED, {"ok": True, "layout": item})
                    return
                if path == "/api/layout/delete":
                    name = body.get("name")
                    if not name:
                        raise ValueError("name is required")
                    if not api.delete_layout(name=str(name)):
                        raise KeyError(str(name))
                    self._send_json(HTTPStatus.OK, {"ok": True, "name": str(name), "deleted": True})
                    return
                if path == "/api/watch/add":
                    username = body.get("username")
                    if not username or not str(username).strip():
                        raise ValueError("username is required")
                    interval = body.get("interval_seconds", 21600)
                    if isinstance(interval, bool) or not isinstance(interval, int):
                        raise ValueError("interval_seconds must be an integer")
                    item = api.add_watch(
                        username=str(username),
                        platforms=_string_list_field(body, "platforms"),
                        categories=_string_list_field(body, "categories"),
                        exclude_platforms=_string_list_field(body, "exclude_platforms"),
                        exclude_categories=_string_list_field(body, "exclude_categories"),
                        interval_seconds=interval,
                    )
                    self._send_json(HTTPStatus.CREATED, {"ok": True, "watch": item})
                    return
                if path == "/api/watch/remove":
                    username = body.get("username")
                    if not username or not str(username).strip():
                        raise ValueError("username is required")
                    if not api.remove_watch(username=str(username)):
                        raise KeyError(str(username))
                    self._send_json(
                        HTTPStatus.OK, {"ok": True, "username": str(username), "deleted": True}
                    )
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found", "path": path})
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found", "id": str(exc)})
            except (ValueError, ValidationError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"error": "bad_request", "detail": str(exc)}
                )
            except Exception as exc:  # noqa: BLE001
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": "internal_error", "detail": str(exc)},
                )

    return Handler


def serve_graph_api(
    *,
    host: str = "127.0.0.1",
    port: int = 8787,
    store: GraphStore | None = None,
    watchlist: WatchStore | None = None,
) -> ThreadingHTTPServer:
    api = GraphApi(store=store, watchlist=watchlist)
    server = ThreadingHTTPServer((host, port), make_handler(api))
    return server
