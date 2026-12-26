from __future__ import annotations

from dataclasses import dataclass

from unforgotten.core.local_transforms import DomainFromUrlTransform
from unforgotten.core.transforms import ProviderTransform
from unforgotten.providers.registry import ProviderRegistry


@dataclass(frozen=True, slots=True)
class TransformSpec:
    id: str
    name: str
    input_types: tuple[str, ...]
    output_types: tuple[str, ...]
    provider_id: str
    category: str


class TransformRegistry:
    """Registry of available graph transforms.

    Initial source is the existing provider catalog, exposed as
    `Username -> Profile` transforms (Maltego-style pivots).
    """

    def __init__(self, provider_registry: ProviderRegistry | None = None) -> None:
        self.provider_registry = provider_registry or ProviderRegistry()

    def provider_transforms(self) -> list[ProviderTransform]:
        return [
            ProviderTransform(provider)
            for provider in self.provider_registry.list(include_nsfw=True)
        ]

    def local_transforms(self) -> list[DomainFromUrlTransform]:
        return [DomainFromUrlTransform()]

    def specs(self) -> list[TransformSpec]:
        specs: list[TransformSpec] = []
        for transform in self.provider_transforms():
            meta = transform.provider.metadata
            specs.append(
                TransformSpec(
                    id=transform.id,
                    name=transform.name,
                    input_types=tuple(sorted(t.value for t in transform.input_types)),
                    output_types=tuple(sorted(t.value for t in transform.output_types)),
                    provider_id=meta.id,
                    category=meta.category,
                )
            )
        for transform in self.local_transforms():
            specs.append(
                TransformSpec(
                    id=transform.id,
                    name=transform.name,
                    input_types=tuple(sorted(t.value for t in transform.input_types)),
                    output_types=tuple(sorted(t.value for t in transform.output_types)),
                    provider_id="builtin",
                    category="builtin",
                )
            )
        return specs

    def get(self, transform_id: str):
        needle = transform_id.strip().lower()
        for transform in self.provider_transforms():
            if transform.id.lower() == needle or transform.provider.metadata.id.lower() == needle:
                return transform
        for transform in self.local_transforms():
            if transform.id.lower() == needle:
                return transform
        raise KeyError(transform_id)
