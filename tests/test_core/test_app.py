from __future__ import annotations

import unforgotten.core.app as app_module
from unforgotten.config.settings import AppConfig, ScanDefaults
from unforgotten.core.app import UnforgottenApp


class _DummyStore:
    def save(self, *args, **kwargs):
        pass

    def set(self, *args, **kwargs):
        pass

    def get(self, *args, **kwargs):
        return None


def test_app_scan_projects_to_graph(monkeypatch):
    monkeypatch.setattr(app_module, "HistoryStore", _DummyStore)
    monkeypatch.setattr(app_module, "CacheStore", _DummyStore)
    monkeypatch.setattr(app_module, "GraphStore", _DummyStore)
    projected = {}

    class FakeProjection:
        def __init__(self, store=None):
            pass

        def project_investigation(self, investigation):
            projected["id"] = investigation.id
            projected["usernames"] = list(investigation.usernames)
            return {"entities": 1}

    monkeypatch.setattr(app_module, "GraphProjection", FakeProjection)

    class FakeEngine:
        def __init__(self, *, options, cache):
            pass

        async def scan(self, usernames, providers, progress_callback=None):
            return []

    monkeypatch.setattr(app_module, "SearchEngine", FakeEngine)
    app = UnforgottenApp(config=AppConfig())
    inv, _summary = app.scan(["alice"], platforms=["github"], save_history=False)
    assert projected["id"] == inv.id
    assert projected["usernames"] == ["alice"]


def test_app_scan_uses_include_nsfw_from_config(monkeypatch):
    monkeypatch.setattr(app_module, "HistoryStore", _DummyStore)
    monkeypatch.setattr(app_module, "CacheStore", _DummyStore)
    monkeypatch.setattr(app_module, "GraphStore", _DummyStore)
    monkeypatch.setattr(
        app_module,
        "GraphProjection",
        lambda store=None: type("P", (), {"project_investigation": lambda self, inv: {}})(),
    )

    captured: dict[str, object] = {}

    class FakeEngine:
        def __init__(self, *, options, cache):
            captured["options"] = options

        async def scan(self, usernames, providers, progress_callback=None):
            captured["providers"] = list(providers)
            return []

    monkeypatch.setattr(app_module, "SearchEngine", FakeEngine)

    config = AppConfig(scan=ScanDefaults(include_nsfw=True))
    app = UnforgottenApp(config=config)
    app.scan(["alice"], platforms=["github"], save_history=False)
    assert captured["options"].include_nsfw is True

    app.scan(["alice"], platforms=["github"], save_history=False, include_nsfw=False)
    assert captured["options"].include_nsfw is False
