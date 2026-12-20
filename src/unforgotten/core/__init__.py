from __future__ import annotations

__all__ = ["UnforgottenApp", "Investigation"]


def __getattr__(name: str):
    if name == "UnforgottenApp":
        from unforgotten.core.app import UnforgottenApp

        return UnforgottenApp
    if name == "Investigation":
        from unforgotten.core.models import Investigation

        return Investigation
    raise AttributeError(name)
