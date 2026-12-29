from __future__ import annotations

import re
import socket
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import httpx

from unforgotten.core.errors import ValidationError
from unforgotten.core.graph import (
    Confidence,
    Edge,
    EdgeType,
    Entity,
    EntityType,
    Evidence,
    utc_now_iso,
)

CONNECTORS = ("dns", "rdap", "whois")
DOH_ENDPOINT = "https://dns.google/resolve"
RDAP_BASE_URL = "https://rdap.org"
IANA_WHOIS = "whois.iana.org"
WHOIS_PORT = 43
MAX_WHOIS_BYTES = 256 * 1024

_DOMAIN_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normalize_domain(value: str) -> str:
    """Validate and normalize a domain name (lowercase, no trailing dot)."""
    raw = (value or "").strip().lower().rstrip(".")
    if not raw:
        raise ValidationError("Domain cannot be empty.")
    if "://" in raw or "/" in raw or "@" in raw or " " in raw:
        raise ValidationError(f"Invalid domain '{value}'. Use a bare hostname like example.com.")
    try:
        ascii_domain = raw.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValidationError(f"Invalid domain '{value}'.") from exc
    labels = ascii_domain.split(".")
    if len(labels) < 2 or len(ascii_domain) > 253:
        raise ValidationError(f"Invalid domain '{value}'. Use a bare hostname like example.com.")
    if any(not _DOMAIN_LABEL.match(label) for label in labels):
        raise ValidationError(f"Invalid domain '{value}'.")
    if labels[-1].isdigit():
        raise ValidationError(f"Invalid domain '{value}'. TLD cannot be numeric.")
    return ascii_domain


def doh_query(
    client: httpx.Client,
    name: str,
    record_type: str,
    *,
    endpoint: str = DOH_ENDPOINT,
) -> list[str]:
    """Resolve one record type through DNS-over-HTTPS (Google JSON API)."""
    response = client.get(endpoint, params={"name": name, "type": record_type})
    response.raise_for_status()
    payload = response.json()
    answers = payload.get("Answer") or []
    values: list[str] = []
    for answer in answers:
        if not isinstance(answer, dict) or answer.get("type") not in _DNS_TYPES.get(
            record_type, ()
        ):
            continue
        data = str(answer.get("data") or "").strip()
        if data:
            values.append(data)
    return values


_DNS_TYPES = {"A": {1}, "AAAA": {28}, "NS": {2}, "MX": {15}, "TXT": {16}, "CNAME": {5}}


def _clean_host(value: str) -> str:
    return value.strip().rstrip(".").lower()


def _parse_mx(data: str) -> dict[str, Any]:
    parts = data.split(None, 1)
    if len(parts) == 2 and parts[0].isdigit():
        return {"priority": int(parts[0]), "host": _clean_host(parts[1])}
    return {"priority": None, "host": _clean_host(data)}


def _parse_txt(data: str) -> str:
    chunks = re.findall(r'"([^"]*)"', data)
    return "".join(chunks) if chunks else data.strip('"')


def collect_dns(
    domain: str,
    *,
    client: httpx.Client,
    query: Callable[[httpx.Client, str, str], list[str]] = doh_query,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "a": [],
        "aaaa": [],
        "cname": [],
        "ns": [],
        "mx": [],
        "txt": [],
    }
    for rtype, key in (
        ("A", "a"),
        ("AAAA", "aaaa"),
        ("CNAME", "cname"),
        ("NS", "ns"),
        ("MX", "mx"),
        ("TXT", "txt"),
    ):
        raw = query(client, domain, rtype)
        if key in ("a", "aaaa", "cname"):
            out[key] = list(dict.fromkeys(_clean_host(item) for item in raw if item.strip()))
        elif key == "ns":
            out[key] = list(dict.fromkeys(_clean_host(item) for item in raw if item.strip()))
        elif key == "mx":
            parsed = [_parse_mx(item) for item in raw if item.strip()]
            out[key] = list({(item["priority"], item["host"]): item for item in parsed}.values())
        elif key == "txt":
            out[key] = list(dict.fromkeys(_parse_txt(item) for item in raw if item.strip()))
    return out


def _vcard_name(entity: dict[str, Any]) -> str:
    vcard = entity.get("vcardArray")
    if isinstance(vcard, list) and len(vcard) >= 2 and isinstance(vcard[1], list):
        for prop in vcard[1]:
            if (
                isinstance(prop, list)
                and len(prop) >= 4
                and str(prop[0]).lower() == "fn"
                and str(prop[3]).strip()
            ):
                return str(prop[3]).strip()
    return ""


def collect_rdap(
    domain: str,
    *,
    client: httpx.Client,
    base_url: str = RDAP_BASE_URL,
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/domain/{quote(domain)}"
    response = client.get(url, headers={"Accept": "application/rdap+json"})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Unexpected RDAP response shape.")

    events: dict[str, str] = {}
    for event in payload.get("events") or []:
        if not isinstance(event, dict):
            continue
        action = str(event.get("eventAction") or "").strip().lower()
        date = str(event.get("eventDate") or "").strip()
        if action and date:
            events[action] = date

    registrar = ""
    registrant = ""
    for entity in payload.get("entities") or []:
        if not isinstance(entity, dict):
            continue
        name = _vcard_name(entity) or str(entity.get("handle") or "").strip()
        roles = {str(role).lower() for role in entity.get("roles") or []}
        if "registrar" in roles and name and not registrar:
            registrar = name
        if "registrant" in roles and name and not registrant:
            registrant = name

    nameservers = []
    for item in payload.get("nameservers") or []:
        if isinstance(item, dict):
            ns = _clean_host(str(item.get("ldhName") or ""))
            if ns:
                nameservers.append(ns)

    return {
        "handle": str(payload.get("handle") or ""),
        "name": str(payload.get("ldhName") or domain).lower(),
        "status": [str(s) for s in payload.get("status") or []],
        "registrar": registrar,
        "registrant": registrant,
        "created": events.get("registration", ""),
        "updated": events.get("last changed", events.get("last update of rdap database", "")),
        "expires": events.get("expiration", ""),
        "nameservers": sorted(set(nameservers)),
    }


def _query_whois_server(server: str, query: str, timeout: float) -> str:
    with socket.create_connection((server, WHOIS_PORT), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall((query + "\r\n").encode("ascii", errors="ignore"))
        chunks: list[bytes] = []
        total = 0
        while total < MAX_WHOIS_BYTES:
            chunk = sock.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    return b"".join(chunks)[:MAX_WHOIS_BYTES].decode("utf-8", errors="replace")


def _whois_entries(text: str) -> dict[str, list[str]]:
    entries: dict[str, list[str]] = {}
    for line in text.splitlines():
        if not line or line.startswith(("%", "#")) or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key and value and not value.startswith("http"):
            entries.setdefault(key, []).append(value)
    return entries


def _first(entries: dict[str, list[str]], *keys: str) -> str:
    for key in keys:
        values = entries.get(key)
        if values:
            return values[0]
    return ""


def parse_whois_text(text: str) -> dict[str, Any]:
    entries = _whois_entries(text)
    nameservers = [
        _clean_host(item)
        for item in entries.get("name server", []) + entries.get("nserver", [])
        if item.strip()
    ]
    return {
        "registrar": _first(
            entries,
            "registrar",
            "sponsoring registrar",
            "registrar name",
            "registrar organization",
        ),
        "registrant": _first(
            entries,
            "registrant name",
            "registrant organization",
            "registrant",
            "org",
            "organisation",
        ),
        "created": _first(
            entries,
            "creation date",
            "created",
            "created on",
            "registered on",
            "registration date",
        ),
        "updated": _first(entries, "updated date", "last updated", "changed", "last modified"),
        "expires": _first(
            entries,
            "registry expiry date",
            "registrar registration expiration date",
            "expiry date",
            "expiration date",
            "paid-till",
        ),
        "status": sorted(
            {
                item.split()[0].strip()
                for item in entries.get("domain status", []) + entries.get("status", [])
                if item.strip()
            }
        ),
        "nameservers": sorted(set(ns for ns in nameservers if ns)),
    }


def collect_whois(
    domain: str,
    *,
    timeout: float = 8.0,
    server: str = IANA_WHOIS,
    query: Callable[[str, str, float], str] = _query_whois_server,
) -> dict[str, Any]:
    """Query IANA for the authoritative WHOIS server, then parse the record."""
    first = query(server, domain, timeout)
    entries = _whois_entries(first)
    refer = _first(entries, "refer", "whois")
    parsed = parse_whois_text(first)
    if refer:
        registrar_server = refer.split()[0].lower()
        second = query(registrar_server, domain, timeout)
        parsed = parse_whois_text(second)
        parsed["whois_server"] = registrar_server
    else:
        parsed["whois_server"] = server
    if not any(
        parsed.get(key) for key in ("registrar", "registrant", "created", "expires", "nameservers")
    ):
        raise ValueError("WHOIS response contained no recognizable domain fields.")
    return parsed


def flatten_records(report: dict[str, Any]) -> list[dict[str, str]]:
    """Turn the normalized report into flat type/value/source rows."""
    records: list[dict[str, str]] = []
    dns = report.get("dns") or {}
    for key, rtype in (
        ("a", "A"),
        ("aaaa", "AAAA"),
        ("cname", "CNAME"),
        ("ns", "NS"),
        ("txt", "TXT"),
    ):
        for value in dns.get(key) or []:
            records.append({"type": rtype, "value": str(value), "source": "dns"})
    for mx in dns.get("mx") or []:
        value = (
            f"{mx['priority']} {mx['host']}"
            if mx.get("priority") is not None
            else str(mx.get("host"))
        )
        records.append({"type": "MX", "value": value, "source": "dns"})

    rdap = report.get("rdap") or {}
    if rdap:
        for field, label in (
            ("registrar", "REGISTRAR"),
            ("registrant", "REGISTRANT"),
            ("created", "CREATED"),
            ("updated", "UPDATED"),
            ("expires", "EXPIRES"),
        ):
            if rdap.get(field):
                records.append({"type": label, "value": str(rdap[field]), "source": "rdap"})
        for ns in rdap.get("nameservers") or []:
            records.append({"type": "NAMESERVER", "value": str(ns), "source": "rdap"})
        for status in rdap.get("status") or []:
            records.append({"type": "STATUS", "value": str(status), "source": "rdap"})

    whois = report.get("whois") or {}
    if whois:
        for field, label in (
            ("registrar", "REGISTRAR"),
            ("registrant", "REGISTRANT"),
            ("created", "CREATED"),
            ("updated", "UPDATED"),
            ("expires", "EXPIRES"),
        ):
            if whois.get(field):
                records.append({"type": label, "value": str(whois[field]), "source": "whois"})
        for ns in whois.get("nameservers") or []:
            records.append({"type": "NAMESERVER", "value": str(ns), "source": "whois"})
    return records


def enrich_domain(
    domain: str,
    *,
    connectors: tuple[str, ...] | list[str] | None = None,
    client: httpx.Client | None = None,
    timeout: float = 8.0,
    whois_server: str = IANA_WHOIS,
    dns_query: Callable[[httpx.Client, str, str], list[str]] = doh_query,
    whois_query: Callable[[str, str, float], str] = _query_whois_server,
) -> dict[str, Any]:
    """Collect DNS, RDAP, and WHOIS records for a domain. Partial failures are recorded."""
    normalized = normalize_domain(domain)
    selected = tuple(connectors) if connectors is not None else CONNECTORS
    unknown = [name for name in selected if name not in CONNECTORS]
    if unknown:
        raise ValidationError(
            f"Unknown connector(s): {', '.join(unknown)}. Valid: {', '.join(CONNECTORS)}"
        )
    if not selected:
        raise ValidationError("At least one connector is required.")

    report: dict[str, Any] = {
        "domain": normalized,
        "connectors": list(selected),
        "observed_at": utc_now_iso(),
        "dns": {},
        "rdap": {},
        "whois": {},
        "errors": {},
    }
    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout, follow_redirects=True)
    try:
        if "dns" in selected:
            try:
                report["dns"] = collect_dns(normalized, client=http_client, query=dns_query)
            except Exception as exc:  # noqa: BLE001 - one connector must not sink the rest
                report["errors"]["dns"] = str(exc) or exc.__class__.__name__
        if "rdap" in selected:
            try:
                report["rdap"] = collect_rdap(normalized, client=http_client)
            except Exception as exc:  # noqa: BLE001
                report["errors"]["rdap"] = str(exc) or exc.__class__.__name__
        if "whois" in selected:
            try:
                report["whois"] = collect_whois(
                    normalized,
                    timeout=timeout,
                    server=whois_server,
                    query=whois_query,
                )
            except Exception as exc:  # noqa: BLE001
                report["errors"]["whois"] = str(exc) or exc.__class__.__name__
    finally:
        if owns_client:
            http_client.close()
    report["records"] = flatten_records(report)
    return report


def discover_domains(investigation: Any, *, limit: int = 3) -> list[str]:
    """Collect unique profile-url hosts from FOUND results, preserving first-seen order."""
    from urllib.parse import urlsplit

    from unforgotten.core.models import MatchStatus

    if limit <= 0:
        return []
    seen: set[str] = set()
    domains: list[str] = []
    for scan in getattr(investigation, "scans", []) or []:
        for result in getattr(scan, "results", []) or []:
            if getattr(result, "status", None) != MatchStatus.FOUND:
                continue
            url = str(getattr(result, "profile_url", None) or "")
            if not url:
                continue
            try:
                host = (urlsplit(url).hostname or "").strip().lower()
            except Exception:  # noqa: BLE001
                continue
            if not host:
                continue
            try:
                domain = normalize_domain(host)
            except ValidationError:
                continue
            if domain in seen:
                continue
            seen.add(domain)
            domains.append(domain)
            if len(domains) >= limit:
                return domains
    return domains


def enrich_investigation(
    app: Any,
    investigation: Any,
    *,
    limit: int = 3,
    connectors: list[str] | None = None,
    no_cache: bool = False,
    timeout: float = 8.0,
) -> list[dict[str, Any]]:
    """Enrich domains discovered on found profile URLs and project them into the graph."""
    domains = discover_domains(investigation, limit=limit)
    if not domains:
        return []
    case_id = str((investigation.options or {}).get("case_id") or "").strip() or None
    ttl_seconds = int(getattr(app.config.cache, "ttl_seconds", 900) or 900)
    summaries: list[dict[str, Any]] = []
    for domain in domains:
        cached_report = None
        if not no_cache:
            cached_report = app.cache.get_enrichment(domain)
        if cached_report is not None:
            report = dict(cached_report)
            from_cache = True
        else:
            report = enrich_domain(domain, connectors=connectors, timeout=timeout)
            from_cache = False
            if not no_cache:
                app.cache.set_enrichment(domain, report, ttl_seconds=ttl_seconds)
        graph_counts = project_enrichment(app.graph, report, case_id=case_id)
        summaries.append(
            {
                "domain": report["domain"],
                "records": len(report.get("records") or []),
                "errors": dict(report.get("errors") or {}),
                "connectors": list(report.get("connectors") or []),
                "cached": from_cache,
                "graph": graph_counts,
            }
        )
    return summaries


def _record_evidence(
    subject_id: str,
    *,
    kind: str,
    summary: str,
    source: str,
    observed_at: str,
    confidence: Confidence,
    data: dict[str, Any],
) -> Evidence:
    return Evidence.create(
        subject_id,
        kind=kind,
        summary=summary,
        source=source,
        observed_at=observed_at,
        confidence=confidence,
        data=data,
    )


def project_enrichment(
    store,
    report: dict[str, Any],
    *,
    case_id: str | None = None,
) -> dict[str, int]:
    """Write an enrichment report into the graph store as entities, edges, and evidence."""
    domain = normalize_domain(str(report["domain"]))
    observed_at = str(report.get("observed_at") or utc_now_iso())
    counts = {"entities": 0, "edges": 0, "evidence": 0}

    domain_entity = Entity.create(
        EntityType.DOMAIN,
        domain,
        label=domain,
        properties={
            "enriched": True,
            "connectors": list(report.get("connectors") or []),
            "last_enriched_at": observed_at,
        },
        observed_at=observed_at,
    )
    store.upsert_entity(domain_entity)
    counts["entities"] += 1

    def add_entity(entity: Entity) -> None:
        nonlocal counts
        store.upsert_entity(entity)
        counts["entities"] += 1

    def add_edge(edge: Edge) -> None:
        nonlocal counts
        store.upsert_edge(edge)
        counts["edges"] += 1

    def add_evidence(item: Evidence) -> None:
        nonlocal counts
        store.add_evidence(item)
        counts["evidence"] += 1

    dns = report.get("dns") or {}
    for record_type, key, _label in (
        ("A", "a", "resolves to IPv4"),
        ("AAAA", "aaaa", "resolves to IPv6"),
    ):
        for value in dns.get(key) or []:
            ip_entity = Entity.create(
                EntityType.IP,
                str(value),
                observed_at=observed_at,
            )
            add_entity(ip_entity)
            add_edge(
                Edge.create(
                    domain_entity.id,
                    ip_entity.id,
                    EdgeType.RESOLVES_TO,
                    label=f"{record_type} record",
                    confidence=Confidence.HIGH,
                    observed_at=observed_at,
                    properties={"record_type": record_type},
                )
            )

    for ns in sorted(
        set(dns.get("ns") or [])
        | set((report.get("rdap") or {}).get("nameservers") or [])
        | set((report.get("whois") or {}).get("nameservers") or [])
    ):
        normalized_ns = _clean_host(str(ns))
        if not normalized_ns:
            continue
        ns_entity = Entity.create(
            EntityType.DOMAIN,
            normalized_ns,
            properties={"role": "nameserver"},
            observed_at=observed_at,
        )
        add_entity(ns_entity)
        add_edge(
            Edge.create(
                domain_entity.id,
                ns_entity.id,
                EdgeType.LINKS_TO,
                label="nameserver",
                confidence=Confidence.HIGH,
                observed_at=observed_at,
                properties={"relation": "nameserver"},
            )
        )

    for mx in dns.get("mx") or []:
        host = _clean_host(str(mx.get("host") or ""))
        if not host:
            continue
        mx_entity = Entity.create(
            EntityType.DOMAIN,
            host,
            properties={"role": "mail_exchange", "priority": mx.get("priority")},
            observed_at=observed_at,
        )
        add_entity(mx_entity)
        add_edge(
            Edge.create(
                domain_entity.id,
                mx_entity.id,
                EdgeType.LINKS_TO,
                label="mail exchange",
                confidence=Confidence.HIGH,
                observed_at=observed_at,
                properties={"relation": "mx", "priority": mx.get("priority")},
            )
        )

    if dns.get("cname"):
        for cname in dns["cname"]:
            target = Entity.create(EntityType.DOMAIN, cname, observed_at=observed_at)
            add_entity(target)
            add_edge(
                Edge.create(
                    domain_entity.id,
                    target.id,
                    EdgeType.LINKS_TO,
                    label="cname",
                    confidence=Confidence.HIGH,
                    observed_at=observed_at,
                    properties={"relation": "cname"},
                )
            )

    registrars_written: set[str] = set()
    for key in ("rdap", "whois"):
        section = report.get(key) or {}
        if not section:
            continue
        registrar = str(section.get("registrar") or "").strip()
        registrar_key = registrar.lower()
        if registrar and registrar_key not in registrars_written:
            registrars_written.add(registrar_key)
            registrar_entity = Entity.create(
                EntityType.SOURCE,
                f"registrar:{registrar.lower()}",
                label=registrar,
                properties={"role": "registrar", "discovered_via": key},
                observed_at=observed_at,
            )
            add_entity(registrar_entity)
            add_edge(
                Edge.create(
                    domain_entity.id,
                    registrar_entity.id,
                    EdgeType.LINKS_TO,
                    label="registrar",
                    confidence=Confidence.HIGH,
                    observed_at=observed_at,
                    properties={"relation": "registrar", "discovered_via": key},
                )
            )
        add_evidence(
            _record_evidence(
                domain_entity.id,
                kind=f"domain_{key}",
                summary=(
                    f"{key.upper()} {domain}: registrar={registrar or '?'}, "
                    f"created={section.get('created') or '?'}, expires={section.get('expires') or '?'}"
                ),
                source=f"{key}:{domain}",
                observed_at=observed_at,
                confidence=Confidence.HIGH,
                data=dict(section),
            )
        )

    if dns:
        add_evidence(
            _record_evidence(
                domain_entity.id,
                kind="domain_dns",
                summary=(
                    f"DNS {domain}: {len(dns.get('a') or [])} A, {len(dns.get('aaaa') or [])} AAAA, "
                    f"{len(dns.get('ns') or [])} NS, {len(dns.get('mx') or [])} MX"
                ),
                source=f"dns:{domain}",
                observed_at=observed_at,
                confidence=Confidence.HIGH,
                data=dict(dns),
            )
        )

    for connector, error in (report.get("errors") or {}).items():
        add_evidence(
            _record_evidence(
                domain_entity.id,
                kind=f"domain_{connector}_error",
                summary=f"{connector.upper()} enrichment failed for {domain}: {error}",
                source=f"{connector}:{domain}",
                observed_at=observed_at,
                confidence=Confidence.LOW,
                data={"error": str(error)},
            )
        )

    if case_id:
        case_entity = store.get_case(case_id)
        if case_entity is not None:
            store.upsert_edge(
                Edge.create(
                    domain_entity.id,
                    case_entity.id,
                    EdgeType.PART_OF_CASE,
                    label="part of case",
                    confidence=Confidence.HIGH,
                    observed_at=observed_at,
                    properties={"case_id": case_entity.id},
                )
            )
            counts["edges"] += 1

    return counts
