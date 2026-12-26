from __future__ import annotations

from dataclasses import dataclass

from unforgotten.core.contracts import Provider
from unforgotten.core.graph import (
    Confidence,
    Edge,
    EdgeType,
    Entity,
    EntityType,
    Evidence,
)
from unforgotten.core.models import MatchStatus, ScanResult
from unforgotten.core.transform import TransformContext, TransformResult


@dataclass(slots=True)
class ProviderTransform:
    """Adapts an existing username provider into the graph transform contract."""

    provider: Provider

    @property
    def id(self) -> str:
        return f"provider:{self.provider.metadata.id}"

    @property
    def name(self) -> str:
        return f"{self.provider.metadata.name} username lookup"

    @property
    def input_types(self) -> set[EntityType]:
        return {EntityType.USERNAME}

    @property
    def output_types(self) -> set[EntityType]:
        return {EntityType.PROFILE, EntityType.URL, EntityType.PROVIDER}

    def supports(self, entity: Entity) -> bool:
        return entity.type == EntityType.USERNAME

    def result_to_graph(
        self, source: Entity, result: ScanResult, *, ctx: TransformContext | None = None
    ) -> TransformResult:
        out = TransformResult(source_entity_id=source.id)
        provider_entity = Entity.create(
            EntityType.PROVIDER,
            result.provider_id,
            label=result.provider_name,
            properties={"category": result.category, "site_url": result.site_url},
            observed_at=result.checked_at,
        )
        out.entities.append(provider_entity)
        out.edges.append(
            Edge.create(
                source.id,
                provider_entity.id,
                EdgeType.FOUND_ON,
                label=f"checked on {result.provider_name}",
                confidence=_map_confidence(result),
                observed_at=result.checked_at,
                run_id=ctx.run_id if ctx else None,
            )
        )

        evidence = Evidence.create(
            source.id,
            kind="username_probe",
            summary=f"{result.provider_name}: {result.status.value} ({result.reason})",
            source=f"provider:{result.provider_id}",
            observed_at=result.checked_at,
            confidence=_map_confidence(result),
            raw_ref=result.final_url or result.profile_url,
            data={
                "status": result.status.value,
                "http_status": result.http_status,
                "profile_url": result.profile_url,
                "final_url": result.final_url,
                "reason": result.reason,
                "error": result.error,
                "method": result.method.value,
            },
        )
        out.evidence.append(evidence)

        if result.status == MatchStatus.FOUND and result.profile_url:
            profile = Entity.create(
                EntityType.PROFILE,
                result.profile_url,
                label=f"{result.provider_name}/{source.value}",
                properties={
                    "provider_id": result.provider_id,
                    "provider_name": result.provider_name,
                    "username": source.value,
                    "category": result.category,
                    "profile_url": result.profile_url,
                    "final_url": result.final_url,
                    "http_status": result.http_status,
                },
                observed_at=result.checked_at,
            )
            out.entities.append(profile)
            out.edges.extend(
                [
                    Edge.create(
                        source.id,
                        profile.id,
                        EdgeType.HAS_PROFILE,
                        label=f"found on {result.provider_name}",
                        confidence=_map_confidence(result),
                        observed_at=result.checked_at,
                        run_id=ctx.run_id if ctx else None,
                    ),
                    Edge.create(
                        profile.id,
                        provider_entity.id,
                        EdgeType.DERIVED_FROM,
                        label="provider",
                        confidence=_map_confidence(result),
                        observed_at=result.checked_at,
                        run_id=ctx.run_id if ctx else None,
                    ),
                ]
            )
            if result.final_url and result.final_url != result.profile_url:
                final = Entity.create(
                    EntityType.URL,
                    result.final_url,
                    label=result.final_url,
                    observed_at=result.checked_at,
                )
                out.entities.append(final)
                out.edges.append(
                    Edge.create(
                        profile.id,
                        final.id,
                        EdgeType.RESOLVES_TO,
                        label="final url",
                        confidence=_map_confidence(result),
                        observed_at=result.checked_at,
                        run_id=ctx.run_id if ctx else None,
                    )
                )
        return out

    async def run(self, entity: Entity, ctx: TransformContext) -> TransformResult:
        # Actual network execution is handled by SearchEngine for now; this adapter
        # normalizes ScanResult objects into graph entities/edges/evidence.
        raise NotImplementedError(
            "ProviderTransform.run() is executed via SearchEngine integration; "
            "use result_to_graph() with a ScanResult."
        )


def _map_confidence(result: ScanResult) -> Confidence:
    if result.status == MatchStatus.FOUND:
        return Confidence[result.confidence.name]
    if result.status == MatchStatus.NOT_FOUND:
        return Confidence.HIGH
    if result.status in {MatchStatus.UNKNOWN, MatchStatus.ERROR, MatchStatus.INVALID}:
        return Confidence.LOW
    return Confidence.NONE
