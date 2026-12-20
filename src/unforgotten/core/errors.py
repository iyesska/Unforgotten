from __future__ import annotations


class UnforgottenError(Exception):
    """Base exception for Unforgotten."""


class ProviderError(UnforgottenError):
    """A provider failed to build or evaluate a request."""


class ConfigurationError(UnforgottenError):
    """Configuration is invalid or cannot be loaded."""


class StorageError(UnforgottenError):
    """Persistence or cache operation failed."""


class ExportError(UnforgottenError):
    """Report export failed."""


class ValidationError(UnforgottenError):
    """Input validation failed."""
