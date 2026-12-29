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


def test_app_scan_ghost_preset_sets_evasion_knobs(monkeypatch):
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
            return []

    monkeypatch.setattr(app_module, "SearchEngine", FakeEngine)
    app = UnforgottenApp(config=AppConfig())

    inv, _summary = app.scan(["alice"], platforms=["github"], save_history=False, ghost=True)
    options = captured["options"]
    assert options.stealth is True
    assert options.human_pacing is True
    assert options.host_concurrency == 1
    assert options.host_block_limit == 3
    assert options.bypass_challenges is True
    assert options.jitter_ms == 400
    assert inv.options["ghost"] is True
    assert inv.options["human_pacing"] is True
    assert inv.options["bypass_challenges"] is True

    app.scan(
        ["alice"],
        platforms=["github"],
        save_history=False,
        ghost=True,
        human_pacing=False,
        host_concurrency=2,
        host_block_limit=0,
        bypass_challenges=False,
        jitter_ms=50,
    )
    options = captured["options"]
    assert options.human_pacing is False
    assert options.host_concurrency == 2
    assert options.host_block_limit == 0
    assert options.bypass_challenges is False
    assert options.jitter_ms == 50


def test_scan_options_default_concurrency_and_clamp(monkeypatch):
    from unforgotten.engine.scanner import ScanOptions

    options = ScanOptions.from_defaults(ScanDefaults())
    assert options.concurrency == 64
    assert ScanOptions.from_defaults(ScanDefaults(concurrency=0)).concurrency == 1
    assert ScanOptions.from_defaults(ScanDefaults(concurrency=-5)).concurrency == 1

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
            return []

    monkeypatch.setattr(app_module, "SearchEngine", FakeEngine)
    app = UnforgottenApp(config=AppConfig())
    app.scan(["alice"], platforms=["github"], save_history=False, concurrency=0)
    assert captured["options"].concurrency == 1
    app.scan(["alice"], platforms=["github"], save_history=False, concurrency=128)
    assert captured["options"].concurrency == 128


def test_scan_options_from_defaults_reads_new_stealth_fields():
    from unforgotten.engine.scanner import ScanOptions

    defaults = ScanDefaults(human_pacing=True, host_concurrency=1, host_block_limit=5, stealth=True)
    options = ScanOptions.from_defaults(defaults)
    assert options.human_pacing is True
    assert options.host_concurrency == 1
    assert options.host_block_limit == 5
    assert options.stealth is True


def test_scan_options_from_defaults_reads_challenge_bypass_fields():
    from unforgotten.engine.scanner import ScanOptions

    defaults = ScanDefaults(
        bypass_challenges=True,
        challenge_solver="flaresolverr",
        challenge_solver_url="http://127.0.0.1:8191/v1",
        challenge_timeout=15.0,
    )
    options = ScanOptions.from_defaults(defaults)
    assert options.bypass_challenges is True
    assert options.challenge_solver == "flaresolverr"
    assert options.challenge_solver_url == "http://127.0.0.1:8191/v1"
    assert options.challenge_timeout == 15.0
