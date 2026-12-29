from __future__ import annotations

import json

import httpx

import unforgotten.core.app as app_module
from unforgotten.cli.app import main
from unforgotten.core.graph import EntityType, entity_id
from unforgotten.intelligence import enrichment as enrichment_module
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.history import HistoryStore
from unforgotten.storage.watchlist import WatchStore


def _setup_stores(monkeypatch, tmp_path):
    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    watchlist = WatchStore(tmp_path / "watchlist.db")
    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "GraphStore", lambda: graph)
    monkeypatch.setattr(app_module, "CacheStore", lambda: cache)
    monkeypatch.setattr(app_module, "WatchStore", lambda: watchlist)
    return graph


def _fake_enrich(monkeypatch, report: dict | None = None):
    calls: list[dict] = []

    def fake(
        domain,
        *,
        connectors=None,
        client=None,
        timeout=8.0,
        whois_server="whois.iana.org",
        **_kwargs,
    ):
        enrichment_module.normalize_domain(domain)
        calls.append(
            {
                "domain": domain,
                "connectors": connectors,
                "timeout": timeout,
                "whois_server": whois_server,
            }
        )
        return report or {
            "domain": "example.com",
            "connectors": list(connectors or ["dns", "rdap", "whois"]),
            "observed_at": "2026-01-01T00:00:00+00:00",
            "dns": {
                "a": ["93.184.216.34"],
                "aaaa": [],
                "cname": [],
                "ns": ["a.iana-servers.net"],
                "mx": [],
                "txt": [],
            },
            "rdap": {
                "registrar": "Example Registrar",
                "registrant": "",
                "created": "1995-08-14T04:00:00Z",
                "updated": "",
                "expires": "2025-08-13T04:00:00Z",
                "nameservers": ["a.iana-servers.net"],
                "status": [],
            },
            "whois": {},
            "errors": {},
            "records": [
                {"type": "A", "value": "93.184.216.34", "source": "dns"},
                {"type": "NS", "value": "a.iana-servers.net", "source": "dns"},
                {"type": "REGISTRAR", "value": "Example Registrar", "source": "rdap"},
            ],
        }

    monkeypatch.setattr(enrichment_module, "enrich_domain", fake)
    return calls


def test_cli_graph_enrich_writes_graph_and_json(monkeypatch, tmp_path, capsys):
    graph = _setup_stores(monkeypatch, tmp_path)
    calls = _fake_enrich(monkeypatch)

    code = main(["--no-color", "graph", "enrich", "example.com", "--case", "case-missing"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Domain enrichment: example.com" in out
    assert "93.184.216.34" in out
    assert "Example Registrar" in out
    assert "graph updated (entities=4, edges=3, evidence=2)" in " ".join(out.split())
    assert calls[0]["domain"] == "example.com"
    assert calls[0]["connectors"] is None
    assert calls[0]["timeout"] == 8.0
    assert graph.get_entity(entity_id(EntityType.DOMAIN, "example.com")) is not None
    assert graph.get_entity(entity_id(EntityType.IP, "93.184.216.34")) is not None

    code = main(
        [
            "--no-color",
            "graph",
            "enrich",
            "example.com",
            "--connector",
            "dns",
            "--connector",
            "rdap",
            "--no-graph",
            "--json",
            "--timeout",
            "2.5",
            "--whois-server",
            "whois.test",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["domain"] == "example.com"
    assert payload["graph"] is None
    assert payload["records"][0] == {"type": "A", "value": "93.184.216.34", "source": "dns"}
    assert calls[1]["connectors"] == ["dns", "rdap"]
    assert calls[1]["timeout"] == 2.5
    assert calls[1]["whois_server"] == "whois.test"

    code = main(["--no-color", "graph", "enrich", "example.com", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["graph"] == {"entities": 4, "edges": 3, "evidence": 2}

    code = main(["--no-color", "graph", "enrich", "bad domain"])
    assert code == 2
    capsys.readouterr()


def test_cli_graph_enrich_reports_connector_errors(monkeypatch, tmp_path, capsys):
    _setup_stores(monkeypatch, tmp_path)
    _fake_enrich(
        monkeypatch,
        {
            "domain": "example.com",
            "connectors": ["dns", "rdap", "whois"],
            "observed_at": "2026-01-01T00:00:00+00:00",
            "dns": {"a": [], "aaaa": [], "cname": [], "ns": [], "mx": [], "txt": []},
            "rdap": {},
            "whois": {},
            "errors": {"rdap": "503 Service Unavailable", "whois": "timed out"},
            "records": [],
        },
    )
    code = main(["--no-color", "graph", "enrich", "example.com", "--no-graph"])
    assert code == 1
    out = capsys.readouterr().out
    assert "! rdap: 503 Service Unavailable" in out
    assert "! whois: timed out" in out
    assert "Enriched example.com: 0 record(s)" in out


def test_cli_scan_enrich_flag(monkeypatch, tmp_path, capsys):
    graph = _setup_stores(monkeypatch, tmp_path)
    from unforgotten.core.models import Confidence, MatchStatus, QueryMethod, ScanResult

    class FakeEngine:
        def __init__(self, *, options, cache):
            pass

        async def scan(self, usernames, providers, progress_callback=None):
            return [
                ScanResult(
                    username=usernames[0],
                    provider_id="github",
                    provider_name="GitHub",
                    category="development",
                    site_url="https://github.com",
                    profile_url=f"https://github.com/{usernames[0]}",
                    status=MatchStatus.FOUND,
                    confidence=Confidence.HIGH,
                    reason="mock",
                    evidence="",
                    method=QueryMethod.JSON_MARKERS,
                    http_status=200,
                    elapsed_ms=1,
                    checked_at="2026-01-01T00:00:00+00:00",
                )
            ]

    monkeypatch.setattr(app_module, "SearchEngine", FakeEngine)

    calls = _fake_enrich(
        monkeypatch,
        {
            "domain": "github.com",
            "connectors": ["dns"],
            "observed_at": "2026-01-01T00:00:00+00:00",
            "dns": {"a": ["140.82.112.3"], "aaaa": [], "cname": [], "ns": [], "mx": [], "txt": []},
            "rdap": {},
            "whois": {},
            "errors": {},
            "records": [{"type": "A", "value": "140.82.112.3", "source": "dns"}],
        },
    )

    code = main(
        [
            "--no-color",
            "scan",
            "alice",
            "-p",
            "github",
            "--no-banner",
            "--no-progress",
            "--no-history",
            "--enrich",
            "--enrich-connector",
            "dns",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Enriched github.com: 1 record(s)" in out
    assert calls[0]["domain"] == "github.com"
    assert graph.get_entity(entity_id(EntityType.IP, "140.82.112.3")) is not None

    code = main(
        [
            "--no-color",
            "scan",
            "alice",
            "-p",
            "github",
            "--no-banner",
            "--no-progress",
            "--no-history",
            "--enrich",
            "--enrich-connector",
            "dns",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "Enriched github.com: 1 record(s) (cached)" in out
    assert len(calls) == 1

    code = main(
        [
            "--no-color",
            "scan",
            "alice",
            "-p",
            "github",
            "--no-banner",
            "--no-progress",
            "--no-history",
            "--enrich",
            "--enrich-limit",
            "0",
        ]
    )
    assert code == 0
    assert len(calls) == 1


def test_cli_graph_enrich_real_enrichment_pipeline(monkeypatch, tmp_path, capsys):
    graph = _setup_stores(monkeypatch, tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "dns.google" in url:
            rtype = request.url.params["type"]
            if rtype == "A":
                return httpx.Response(200, json={"Answer": [{"type": 1, "data": "93.184.216.34"}]})
            if rtype == "MX":
                return httpx.Response(
                    200, json={"Answer": [{"type": 15, "data": "10 mail.example.com."}]}
                )
            return httpx.Response(200, json={"Answer": []})
        return httpx.Response(
            200,
            json={
                "ldhName": "example.com",
                "events": [{"eventAction": "registration", "eventDate": "1995-08-14T04:00:00Z"}],
                "entities": [
                    {
                        "roles": ["registrar"],
                        "vcardArray": ["vcard", [["fn", {}, "text", "Example Registrar"]]],
                    }
                ],
                "nameservers": [{"ldhName": "a.iana-servers.net"}],
            },
        )

    real_enrich = enrichment_module.enrich_domain

    def fake_enrich(
        domain, *, connectors=None, timeout=8.0, whois_server="whois.iana.org", **kwargs
    ):
        client = httpx.Client(transport=httpx.MockTransport(handler), timeout=timeout)
        return real_enrich(
            domain,
            connectors=["dns", "rdap"],
            client=client,
            timeout=timeout,
            whois_server=whois_server,
        )

    monkeypatch.setattr(enrichment_module, "enrich_domain", fake_enrich)

    code = main(
        [
            "--no-color",
            "graph",
            "enrich",
            "example.com",
            "--connector",
            "dns",
            "--connector",
            "rdap",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["graph"] == {"entities": 5, "edges": 4, "evidence": 2}
    assert {"type": "MX", "value": "10 mail.example.com", "source": "dns"} in payload["records"]
    assert {"type": "REGISTRAR", "value": "Example Registrar", "source": "rdap"} in payload[
        "records"
    ]
    assert graph.get_entity(entity_id(EntityType.IP, "93.184.216.34")) is not None
    assert graph.get_entity(entity_id(EntityType.SOURCE, "registrar:example registrar")) is not None
