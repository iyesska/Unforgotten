from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from unforgotten.core.graph import Edge, Entity, EntityType, Evidence


@dataclass(slots=True)
class TransformContext:
    """Execution context passed to transforms."""

    case_id: str | None = None
    run_id: str | None = None
    source: str = "transform"
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TransformResult:
    """Normalized output of a transform run."""

    source_entity_id: str
    entities: list[Entity] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_entity_id": self.source_entity_id,
            "entities": [e.to_dict() for e in self.entities],
            "edges": [e.to_dict() for e in self.edges],
            "evidence": [e.to_dict() for e in self.evidence],
            "messages": list(self.messages),
        }


@runtime_checkable
class Transform(Protocol):
    """A pivot/transform that expands one entity into related graph data."""

    id: str
    name: str
    input_types: set[EntityType]
    output_types: set[EntityType]

    def supports(self, entity: Entity) -> bool:
        """Return True when this transform can run on the entity."""
        ...

    async def run(self, entity: Entity, ctx: TransformContext) -> TransformResult:
        """Execute the transform and return graph additions."""
        ...
