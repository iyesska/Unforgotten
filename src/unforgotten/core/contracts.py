from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from unforgotten.core.models import ProbeOutcome, ProbeRequest, ProviderMetadata


class Provider(ABC):
    """Contract that every platform provider must satisfy."""

    @property
    @abstractmethod
    def metadata(self) -> ProviderMetadata:
        """Static metadata for this provider."""

    def normalize_username(self, username: str) -> str:
        """Normalize username before building requests."""
        return username.strip()

    def is_valid_username(self, username: str) -> bool:
        """Return True when this provider can reasonably check the username."""
        normalized = self.normalize_username(username)
        return bool(normalized) and len(normalized) <= 128

    @abstractmethod
    def build_request(self, username: str) -> ProbeRequest:
        """Build the HTTP request used to probe the username."""

    def build_fallback_requests(self, username: str) -> list[ProbeRequest]:
        """Optional alternate endpoints tried when the primary is blocked.

        Return an empty list when the provider only has one endpoint.
        """
        return []

    @abstractmethod
    def evaluate(
        self,
        *,
        username: str,
        status_code: int,
        headers: dict[str, str],
        body: str,
        url: str,
        json_body: Any | None = None,
    ) -> ProbeOutcome:
        """Translate an HTTP response into a normalized outcome."""
