from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from unforgotten.api.ui import GRAPH_UI_HTML
from unforgotten.config.paths import get_paths
from unforgotten.core.graph import EntityType, entity_id
from unforgotten.core.transform_registry import TransformRegistry
from unforgotten.storage.graph import GraphStore


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return str(value)


class GraphApi:
    """Read-only API facade over the local graph store."""

    def __init__(self, store: GraphStore | None = None) -> None:
        self.store = store or GraphStore()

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

        def _q(self, key: str, default: str | None = None) -> str | None:
            qs = parse_qs(urlparse(self.path).query)
            vals = qs.get(key)
            return vals[0] if vals else default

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
                            ],
                        },
                    )
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found", "path": path})
            except KeyError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found", "id": str(exc)})
            except ValueError as exc:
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
    *, host: str = "127.0.0.1", port: int = 8787, store: GraphStore | None = None
) -> ThreadingHTTPServer:
    api = GraphApi(store=store)
    server = ThreadingHTTPServer((host, port), make_handler(api))
    return server
