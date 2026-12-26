from __future__ import annotations

from unforgotten.core.graph import (
    Confidence,
    Edge,
    EdgeType,
    Entity,
    EntityType,
    Evidence,
)
from unforgotten.core.local_transforms import DomainFromUrlTransform
from unforgotten.core.models import Investigation, MatchStatus, ScanResult
from unforgotten.core.transform import TransformContext
from unforgotten.core.transforms import ProviderTransform
from unforgotten.providers.registry import ProviderRegistry
from unforgotten.storage.graph import GraphStore


class GraphProjection:
    """Projects scan investigations into the graph store."""

    def __init__(self, store: GraphStore | None = None) -> None:
        self.store = store or GraphStore()
        self.registry = ProviderRegistry()

    def project_investigation(self, investigation: Investigation) -> dict[str, int]:
        counts = {"entities": 0, "edges": 0, "evidence": 0}
        case_id = str(investigation.options.get("case_id") or "").strip() or None
        case_entity: Entity | None = None
        if case_id:
            case_entity = self.store.get_case(case_id)
            if case_entity is not None:
                self.store.upsert_entity(case_entity)
                counts["entities"] += 1

        for scan in investigation.scans:
            source = Entity.create(
                EntityType.USERNAME,
                scan.username,
                label=scan.username,
                properties={"investigation_id": investigation.id},
                observed_at=investigation.started_at,
            )
            self.store.upsert_entity(source)
            counts["entities"] += 1
            if case_entity is not None:
                self.store.upsert_edge(
                    Edge.create(
                        source.id,
                        case_entity.id,
                        EdgeType.PART_OF_CASE,
                        label="part of case",
                        confidence=Confidence.HIGH,
                        observed_at=investigation.started_at,
                        run_id=investigation.id,
                        properties={"case_id": case_entity.id},
                    )
                )
                counts["edges"] += 1
            for result in scan.results:
                projected = self._project_result(source, result, run_id=investigation.id)
                for key in counts:
                    counts[key] += projected[key]
        return counts

    def _project_result(self, source: Entity, result: ScanResult, *, run_id: str) -> dict[str, int]:
        provider = self._provider_for(result.provider_id)
        transform = ProviderTransform(provider)
        out = transform.result_to_graph(source, result, ctx=TransformContext(run_id=run_id))

        # Ensure provider entities always have stable shape even when adapter gives none.
        if not out.entities:
            out.entities.append(
                Entity.create(
                    EntityType.PROVIDER,
                    result.provider_id,
                    label=result.provider_name,
                    observed_at=result.checked_at,
                )
            )

        for entity in out.entities:
            self.store.upsert_entity(entity)
        for edge in out.edges:
            self.store.upsert_edge(edge)
        for ev in out.evidence:
            self.store.add_evidence(ev)

        extra_entities = 0
        extra_edges = 0
        extra_evidence = 0

        # Automatic local enrichment pivot: Profile/URL -> Domain.
        if result.status == MatchStatus.FOUND and result.profile_url:
            profile = Entity.create(
                EntityType.PROFILE,
                result.profile_url,
                label=f"{result.provider_name}/{source.value}",
                observed_at=result.checked_at,
            )
            domain_out = DomainFromUrlTransform().run_local(
                profile, TransformContext(run_id=run_id)
            )
            for entity in domain_out.entities:
                self.store.upsert_entity(entity)
            for edge in domain_out.edges:
                self.store.upsert_edge(edge)
            for ev in domain_out.evidence:
                self.store.add_evidence(ev)
            extra_entities += len(domain_out.entities)
            extra_edges += len(domain_out.edges)
            extra_evidence += len(domain_out.evidence)

            self.store.add_evidence(
                Evidence.create(
                    source.id,
                    kind="username_observation",
                    summary=f"Observed username on {result.provider_name}",
                    source=f"investigation:{run_id}",
                    observed_at=result.checked_at,
                    confidence=Confidence.HIGH,
                    raw_ref=result.profile_url,
                    data={"provider_id": result.provider_id, "profile_url": result.profile_url},
                )
            )
            extra_evidence += 1

        return {
            "entities": len(out.entities) + extra_entities,
            "edges": len(out.edges) + extra_edges,
            "evidence": len(out.evidence) + extra_evidence,
        }

    def _provider_for(self, provider_id: str):
        try:
            return self.registry.get(provider_id)
        except Exception:
            # Fallback shim keeps projection working for historical/unknown providers.
            from unforgotten.core.models import ProviderMetadata, QueryMethod
            from unforgotten.providers.base import StatusCodeProvider

            class _ShimProvider(StatusCodeProvider):
                @property
                def metadata(self) -> ProviderMetadata:
                    return ProviderMetadata(
                        id=provider_id,
                        name=provider_id,
                        category="unknown",
                        site_url="https://example.invalid",
                        profile_url_template="https://example.invalid/{username}",
                        method=QueryMethod.STATUS_CODE,
                    )

            return _ShimProvider()
