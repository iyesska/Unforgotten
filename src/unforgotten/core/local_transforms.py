from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from unforgotten.core.graph import Confidence, Edge, EdgeType, Entity, EntityType
from unforgotten.core.transform import TransformContext, TransformResult


def _host(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    # Accept bare domains and full URLs.
    if "://" not in raw:
        raw = f"https://{raw}"
    try:
        host = (urlsplit(raw).hostname or "").strip().lower()
    except Exception:
        return ""
    return host


@dataclass(slots=True)
class DomainFromUrlTransform:
    """Local pivot: URL/Profile -> Domain (host)."""

    id: str = "builtin:domain-from-url"
    name: str = "Extract domain from URL"
    input_types: set[EntityType] = None  # type: ignore[assignment]
    output_types: set[EntityType] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.input_types is None:
            self.input_types = {EntityType.PROFILE, EntityType.URL}
        if self.output_types is None:
            self.output_types = {EntityType.DOMAIN}

    def supports(self, entity: Entity) -> bool:
        return entity.type in self.input_types and bool(_host(entity.value))

    def run_local(self, entity: Entity, ctx: TransformContext | None = None) -> TransformResult:
        out = TransformResult(source_entity_id=entity.id)
        host = _host(entity.value)
        if not host:
            return out
        domain = Entity.create(
            EntityType.DOMAIN,
            host,
            label=host,
            properties={"host": host},
            observed_at=entity.last_seen,
        )
        out.entities.append(domain)
        out.edges.append(
            Edge.create(
                entity.id,
                domain.id,
                EdgeType.LINKS_TO,
                label="hosted on domain",
                confidence=Confidence.HIGH,
                properties={"host": host},
                observed_at=entity.last_seen,
                run_id=ctx.run_id if ctx else None,
            )
        )
        return out

    async def run(self, entity: Entity, ctx: TransformContext) -> TransformResult:
        return self.run_local(entity, ctx)
