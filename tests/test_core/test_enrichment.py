from __future__ import annotations

import json

import httpx
import pytest

from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import EntityType, entity_id
from unforgotten.intelligence.enrichment import (
    _query_whois_server,
    collect_dns,
    collect_rdap,
    collect_whois,
    discover_domains,
    enrich_domain,
    normalize_domain,
    parse_whois_text,
    project_enrichment,
)
from unforgotten.storage.graph import GraphStore


def test_normalize_domain():
    assert normalize_domain("  Example.COM. ") == "example.com"
    assert normalize_domain("sub.example.co.uk") == "sub.example.co.uk"
    for bad in (
        "",
        "localhost",
        "https://example.com",
        "example.com/path",
        "bad_domain.com",
        "-x.com",
        "1.2.3.4",
    ):
        with pytest.raises(ValidationError):
            normalize_domain(bad)


def _doh_transport(record_map: dict[str, list[dict]]):
    def handler(request: httpx.Request) -> httpx.Response:
        rtype = request.url.params["type"]
        return httpx.Response(200, json={"Status": 0, "Answer": record_map.get(rtype, [])})

    return httpx.MockTransport(handler)


def test_collect_dns_parses_record_types():
    transport = _doh_transport(
        {
            "A": [{"type": 1, "data": "93.184.216.34"}, {"type": 1, "data": "93.184.216.34"}],
            "AAAA": [{"type": 28, "data": "2606:2800:220:1:248:1893:25c8:1946"}],
            "CNAME": [],
            "NS": [
                {"type": 2, "data": "a.iana-servers.net."},
                {"type": 2, "data": "b.iana-servers.net."},
            ],
            "MX": [
                {"type": 15, "data": "10 mail.example.com."},
                {"type": 15, "data": "20 backup.example.com."},
            ],
            "TXT": [{"type": 16, "data": '"v=spf1 -all"'}, {"type": 16, "data": '"part1" "part2"'}],
        }
    )
    with httpx.Client(transport=transport) as client:
        dns = collect_dns("example.com", client=client)
    assert dns["a"] == ["93.184.216.34"]
    assert dns["aaaa"] == ["2606:2800:220:1:248:1893:25c8:1946"]
    assert dns["cname"] == []
    assert dns["ns"] == ["a.iana-servers.net", "b.iana-servers.net"]
    assert dns["mx"] == [
        {"priority": 10, "host": "mail.example.com"},
        {"priority": 20, "host": "backup.example.com"},
    ]
    assert dns["txt"] == ["v=spf1 -all", "part1part2"]


RDAP_PAYLOAD = {
    "handle": "2336799_DOMAIN_COM-VRSN",
    "ldhName": "EXAMPLE.COM",
    "status": ["client delete prohibited", "client transfer prohibited"],
    "events": [
        {"eventAction": "registration", "eventDate": "1995-08-14T04:00:00Z"},
        {"eventAction": "last changed", "eventDate": "2024-08-14T07:01:38Z"},
        {"eventAction": "expiration", "eventDate": "2025-08-13T04:00:00Z"},
    ],
    "entities": [
        {
            "handle": "376",
            "roles": ["registrar"],
            "vcardArray": [
                "vcard",
                [
                    ["version", {}, "text", "4.0"],
                    ["fn", {}, "text", "RESERVED-Internet Assigned Numbers Authority"],
                ],
            ],
        },
        {
            "handle": "REG1",
            "roles": ["registrant"],
            "vcardArray": [
                "vcard",
                [["version", {}, "text", "4.0"], ["fn", {}, "text", "Example Org"]],
            ],
        },
    ],
    "nameservers": [{"ldhName": "A.IANA-SERVERS.NET"}, {"ldhName": "B.IANA-SERVERS.NET"}],
}


def test_collect_rdap_parses_registrar_events_and_nameservers():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=RDAP_PAYLOAD)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        rdap = collect_rdap("example.com", client=client)
    assert str(seen[0].url) == "https://rdap.org/domain/example.com"
    assert seen[0].headers["accept"] == "application/rdap+json"
    assert rdap["registrar"] == "RESERVED-Internet Assigned Numbers Authority"
    assert rdap["registrant"] == "Example Org"
    assert rdap["created"] == "1995-08-14T04:00:00Z"
    assert rdap["updated"] == "2024-08-14T07:01:38Z"
    assert rdap["expires"] == "2025-08-13T04:00:00Z"
    assert rdap["nameservers"] == ["a.iana-servers.net", "b.iana-servers.net"]
    assert rdap["status"] == ["client delete prohibited", "client transfer prohibited"]


def test_collect_whois_follows_refer_and_parses():
    calls: list[tuple[str, str]] = []

    def fake_query(server: str, domain: str, timeout: float) -> str:
        calls.append((server, domain))
        if server == "whois.iana.org":
            return "domain: EXAMPLE.COM\nrefer: whois.verisign-grs.com\n"
        return (
            "Domain Name: EXAMPLE.COM\n"
            "Registrar: RESERVED-Internet Assigned Numbers Authority\n"
            "Creation Date: 1995-08-14T04:00:00Z\n"
            "Registry Expiry Date: 2025-08-13T04:00:00Z\n"
            "Name Server: A.IANA-SERVERS.NET\n"
            "Name Server: B.IANA-SERVERS.NET\n"
            "Domain Status: clientTransferProhibited https://icann.org/epp\n"
        )

    whois = collect_whois("example.com", query=fake_query)
    assert calls == [
        ("whois.iana.org", "example.com"),
        ("whois.verisign-grs.com", "example.com"),
    ]
    assert whois["registrar"] == "RESERVED-Internet Assigned Numbers Authority"
    assert whois["created"] == "1995-08-14T04:00:00Z"
    assert whois["expires"] == "2025-08-13T04:00:00Z"
    assert whois["nameservers"] == ["a.iana-servers.net", "b.iana-servers.net"]
    assert whois["whois_server"] == "whois.verisign-grs.com"
    assert whois["status"] == ["clientTransferProhibited"]

    direct = parse_whois_text("Registrant Name: Jane Doe\nRegistrant Organization: Acme\n")
    assert direct["registrant"] == "Jane Doe"

    with pytest.raises(ValueError):
        collect_whois("example.com", query=lambda server, domain, timeout: "no fields here")

    no_ref = collect_whois(
        "example.com",
        query=lambda server, domain, timeout: "Registrar: Direct Registrar\n",
    )
    assert no_ref["whois_server"] == "whois.iana.org"
    assert no_ref["registrar"] == "Direct Registrar"


def test_query_whois_server_sends_query_and_bounds_reads(monkeypatch):
    sent: list[bytes] = []
    chunks = [b"Domain Name: EXAMPLE.COM\r\n", b"Registrar: Acme\r\n", b""]

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def settimeout(self, value):
            pass

        def sendall(self, data: bytes):
            sent.append(data)

        def recv(self, size: int) -> bytes:
            return chunks.pop(0)

    monkeypatch.setattr(
        "unforgotten.intelligence.enrichment.socket.create_connection",
        lambda address, timeout: FakeSocket(),
    )
    text = _query_whois_server("whois.example", "example.com", 2.0)
    assert sent == [b"example.com\r\n"]
    assert "Registrar: Acme" in text


def test_enrich_domain_handles_partial_failures_and_validation():
    transport = _doh_transport(
        {
            "A": [{"type": 1, "data": "93.184.216.34"}],
            "MX": [{"type": 15, "data": "10 mail.example.com."}],
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    def combined(request: httpx.Request) -> httpx.Response:
        if "dns.google" in str(request.url):
            return transport.handle_request(request)
        return handler(request)

    with httpx.Client(transport=httpx.MockTransport(combined)) as client:
        report = enrich_domain(
            "Example.com",
            client=client,
            whois_query=lambda server, domain, timeout: (_ for _ in ()).throw(
                OSError("whois down")
            ),
        )
    assert report["domain"] == "example.com"
    assert report["dns"]["a"] == ["93.184.216.34"]
    assert report["rdap"] == {}
    assert report["whois"] == {}
    assert "503" in report["errors"]["rdap"]
    assert "whois down" in report["errors"]["whois"]
    assert "dns" not in report["errors"]
    assert {"type": "A", "value": "93.184.216.34", "source": "dns"} in report["records"]
    assert {"type": "MX", "value": "10 mail.example.com", "source": "dns"} in report["records"]

    with httpx.Client(transport=transport) as client:
        only_dns = enrich_domain("example.com", connectors=["dns"], client=client)
    assert only_dns["connectors"] == ["dns"]
    assert only_dns["rdap"] == {}
    assert only_dns["whois"] == {}
    assert only_dns["errors"] == {}

    with pytest.raises(ValidationError):
        enrich_domain("example.com", connectors=["bogus"])
    with pytest.raises(ValidationError):
        enrich_domain("example.com", connectors=[])
    with pytest.raises(ValidationError):
        enrich_domain("not a domain")


def _found_result(username: str, provider_id: str, url: str | None):
    from unforgotten.core.models import Confidence as ScanConfidence
    from unforgotten.core.models import MatchStatus, QueryMethod, ScanResult

    return ScanResult(
        username=username,
        provider_id=provider_id,
        provider_name=provider_id.title(),
        category="development",
        site_url=f"https://{provider_id}.example",
        profile_url=url,
        status=MatchStatus.FOUND,
        confidence=ScanConfidence.HIGH,
        reason="test",
        evidence="",
        method=QueryMethod.STATUS_CODE,
        http_status=200,
        elapsed_ms=1,
        checked_at="2026-01-01T00:00:00+00:00",
    )


def _investigation_with_urls(rows: list[tuple[str, str, str]]):
    from unforgotten.core.models import Investigation, UsernameScan

    inv = Investigation(id="inv-e", usernames=["alice"], started_at="2026-01-01T00:00:00+00:00")
    inv.scans.append(
        UsernameScan(
            username="alice",
            results=[_found_result("alice", pid, url) for pid, _name, url in rows],
        )
    )
    return inv


def test_discover_domains_limits_and_dedupes():
    inv = _investigation_with_urls(
        [
            ("github", "GitHub", "https://github.com/alice"),
            ("github2", "GH2", "https://github.com/alice/repo"),
            ("reddit", "Reddit", "https://www.reddit.com/user/alice"),
            ("port", "Portfolio", "https://alice.example.com/"),
            ("bad", "Bad", "http://localhost/alice"),
            ("none", "None", None),
        ]
    )
    assert discover_domains(inv, limit=2) == ["github.com", "www.reddit.com"]
    assert discover_domains(inv, limit=10) == ["github.com", "www.reddit.com", "alice.example.com"]
    assert discover_domains(inv, limit=0) == []


def test_enrich_investigation_caches_and_projects(tmp_path, monkeypatch):
    from unforgotten.config.settings import AppConfig
    from unforgotten.core.app import UnforgottenApp
    from unforgotten.intelligence import enrichment as enrichment_module
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.history import HistoryStore
    from unforgotten.storage.watchlist import WatchStore

    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    app = UnforgottenApp(
        AppConfig(),
        history=HistoryStore(tmp_path / "history.db"),
        cache=cache,
        graph=graph,
        watchlist=WatchStore(tmp_path / "watchlist.db"),
    )
    inv = _investigation_with_urls(
        [
            ("github", "GitHub", "https://github.com/alice"),
            ("reddit", "Reddit", "https://www.reddit.com/user/alice"),
            ("gitlab", "GitLab", "https://gitlab.com/alice"),
        ]
    )
    calls: list[tuple[str, object, float]] = []

    def fake_enrich(domain, *, connectors=None, timeout=8.0, **kwargs):
        calls.append((domain, connectors, timeout))
        return {
            "domain": domain,
            "connectors": list(connectors or ["dns", "rdap", "whois"]),
            "observed_at": "2026-01-01T00:00:00+00:00",
            "dns": {
                "a": ["93.184.216.34"],
                "aaaa": [],
                "cname": [],
                "ns": [],
                "mx": [],
                "txt": [],
            },
            "rdap": {},
            "whois": {},
            "errors": {},
            "records": [{"type": "A", "value": "93.184.216.34", "source": "dns"}],
        }

    monkeypatch.setattr(enrichment_module, "enrich_domain", fake_enrich)
    summaries = enrichment_module.enrich_investigation(app, inv, limit=2, connectors=["dns"])
    assert [s["domain"] for s in summaries] == ["github.com", "www.reddit.com"]
    assert all(s["cached"] is False for s in summaries)
    assert calls == [("github.com", ["dns"], 8.0), ("www.reddit.com", ["dns"], 8.0)]
    assert summaries[0]["graph"]["entities"] == 2  # domain + IP
    assert graph.get_entity(entity_id(EntityType.DOMAIN, "github.com")) is not None
    assert cache.get_enrichment("github.com")["records"][0]["type"] == "A"

    again = enrichment_module.enrich_investigation(app, inv, limit=2, connectors=["dns"])
    assert all(s["cached"] is True for s in again)
    assert len(calls) == 2

    refreshed = enrichment_module.enrich_investigation(
        app, inv, limit=1, connectors=["dns"], no_cache=True
    )
    assert refreshed[0]["cached"] is False
    assert len(calls) == 3

    assert enrichment_module.enrich_investigation(app, inv, limit=0) == []


def test_project_enrichment_writes_graph(tmp_path):
    store = GraphStore(tmp_path / "graph.db")
    case = store.create_case("acme")
    report = {
        "domain": "example.com",
        "connectors": ["dns", "rdap", "whois"],
        "observed_at": "2026-01-01T00:00:00+00:00",
        "dns": {
            "a": ["93.184.216.34"],
            "aaaa": ["2606:2800:220:1:248:1893:25c8:1946"],
            "cname": [],
            "ns": ["a.iana-servers.net"],
            "mx": [{"priority": 10, "host": "mail.example.com"}],
            "txt": ["v=spf1 -all"],
        },
        "rdap": {
            "registrar": "Example Registrar",
            "registrant": "Example Org",
            "created": "1995-08-14T04:00:00Z",
            "updated": "",
            "expires": "2025-08-13T04:00:00Z",
            "nameservers": ["a.iana-servers.net", "b.iana-servers.net"],
            "status": ["client transfer prohibited"],
        },
        "whois": {
            "registrar": "Example Registrar",
            "registrant": "Example Org",
            "created": "1995-08-14T04:00:00Z",
            "updated": "",
            "expires": "2025-08-13T04:00:00Z",
            "nameservers": ["a.iana-servers.net", "b.iana-servers.net"],
            "status": ["clientTransferProhibited"],
        },
        "errors": {"whois": "timeout"},
        "records": [],
    }
    counts = project_enrichment(store, report, case_id=case.id)
    assert counts["entities"] == 7  # domain + 2 IPs + 2 NS + 1 MX + registrar
    assert counts["edges"] == 7  # 2 ip + 2 ns + 1 mx + 1 registrar + 1 case
    assert counts["evidence"] == 4  # dns + rdap + whois + whois error

    domain_entity = store.get_entity(entity_id(EntityType.DOMAIN, "example.com"))
    assert domain_entity is not None
    assert domain_entity.properties["enriched"] is True
    ip_entity = store.get_entity(entity_id(EntityType.IP, "93.184.216.34"))
    assert ip_entity is not None and ip_entity.type == EntityType.IP
    registrar = store.get_entity(entity_id(EntityType.SOURCE, "registrar:example registrar"))
    assert registrar is not None and registrar.label == "Example Registrar"

    subgraph = store.subgraph(domain_entity.id, depth=1, limit=50)
    edge_types = {(edge["type"], edge["label"]) for edge in subgraph["edges"]}
    assert ("resolves_to", "A record") in edge_types
    assert ("resolves_to", "AAAA record") in edge_types
    assert ("links_to", "nameserver") in edge_types
    assert ("links_to", "mail exchange") in edge_types
    assert ("links_to", "registrar") in edge_types
    assert ("part_of_case", "part of case") in edge_types

    node_values = {node["value"] for node in subgraph["nodes"]}
    assert {
        "example.com",
        "93.184.216.34",
        "a.iana-servers.net",
        "b.iana-servers.net",
        "mail.example.com",
    } <= node_values

    evidence = store.list_evidence(subject_id=domain_entity.id, limit=50)
    kinds = {item.kind for item in evidence}
    assert {"domain_dns", "domain_rdap", "domain_whois_error"} <= kinds

    # Re-projecting is idempotent for node/edge counts.
    again = project_enrichment(store, report)
    assert again["entities"] == 7
    assert len(store.list_entities(limit=100)) == 8  # 7 enriched + the case entity
    assert len(store.list_edges(limit=100)) == 7

    json.dumps(store.subgraph(domain_entity.id, depth=1, limit=50))  # JSON-serializable snapshot
