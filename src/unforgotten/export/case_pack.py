from __future__ import annotations

import hashlib
import html
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from unforgotten.core.errors import ExportError, ValidationError
from unforgotten.core.graph import utc_now_iso
from unforgotten.export.graph_export import export_graph_graphml
from unforgotten.storage.graph import GraphStore
from unforgotten.version import __version__

CASE_PACK_SCHEMA = "unforgotten.case-pack/1"
CASE_PACK_FORMATS = ("html", "md")


def normalize_case_pack_formats(formats: str | list[str] | tuple[str, ...] | None) -> list[str]:
    """Normalize requested case pack report formats, preserving order."""
    if formats is None:
        raw: list[str] = ["html", "md"]
    elif isinstance(formats, str):
        raw = [part.strip().lower() for part in formats.split(",") if part.strip()]
    else:
        raw = [str(part).strip().lower() for part in formats if str(part).strip()]
    if not raw:
        raw = ["html", "md"]
    aliases = {"markdown": "md", "htm": "html"}
    chosen: list[str] = []
    for item in raw:
        fmt = aliases.get(item, item)
        if fmt == "json":
            # case.json is always included in the pack.
            continue
        if fmt not in CASE_PACK_FORMATS:
            valid = "html, md (plus always-included json)"
            raise ValidationError(f"Unsupported case pack format: {item} (valid: {valid})")
        if fmt not in chosen:
            chosen.append(fmt)
    return chosen


def _case_slug(case: Any) -> str:
    label = str(getattr(case, "label", "") or getattr(case, "value", "") or "case")
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:48] or "case"


def case_pack_filename(case: Any) -> str:
    """Return a safe download filename for a case entity."""
    return f"{_case_slug(case)}-case-pack.zip"


def _collect_case_data(
    store: GraphStore, case_id: str, *, depth: int, limit: int
) -> tuple[dict[str, Any], dict[str, Any]]:
    case = store.get_case(case_id)
    if case is None:
        raise ValueError(f"Case not found: {case_id}")
    depth = max(0, min(int(depth), 4))
    limit = max(1, min(int(limit), 20000))
    members = store.case_members(case_id, limit=limit)
    subgraph = store.subgraph(case_id, depth=depth, limit=limit)
    timeline = store.timeline(case_id=case_id, limit=min(limit, 1000))
    node_index = {node["id"]: node for node in subgraph["nodes"]}
    edges: list[dict[str, Any]] = []
    for raw_edge in subgraph["edges"]:
        edge = dict(raw_edge)
        for side in ("source", "target"):
            node = node_index.get(edge[f"{side}_id"])
            edge[f"{side}_label"] = (
                str(node.get("label") or node.get("value") or "") if node else ""
            )
            edge[f"{side}_type"] = str(node.get("type") or "") if node else ""
        edges.append(edge)
    description = str(case.properties.get("description") or "")
    data: dict[str, Any] = {
        "schema": CASE_PACK_SCHEMA,
        "version": __version__,
        "generated_at": utc_now_iso(),
        "case": case.to_dict(),
        "description": description,
        "members": [member.to_dict() for member in members],
        "member_count": len(members),
        "edges": edges,
        "edge_count": len(edges),
        "evidence": timeline["items"],
        "evidence_total": timeline["total"],
        "evidence_count": timeline["returned"],
        "kinds": timeline["kinds"],
        "summary": store.case_metrics(case_id),
    }
    return data, subgraph


def _md_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return " ".join(text.split()).replace("|", "\\|")


def _short_time(value: Any) -> str:
    return str(value or "")[:19].replace("T", " ")


def _render_case_markdown(data: dict[str, Any]) -> str:
    case = data["case"]
    lines = [f"# Case: {_md_cell(case.get('label') or case.get('id'))}", ""]
    lines.append(f"- Case id: `{case.get('id', '')}`")
    lines.append(f"- Generated: {data['generated_at']}")
    lines.append(f"- Unforgotten: {data['version']}")
    lines.append(f"- Members: {data['member_count']}")
    lines.append(f"- Relationships: {data['edge_count']}")
    lines.append(
        f"- Evidence: {data['evidence_count']} of {data['evidence_total']} "
        f"({', '.join(f'{k}={v}' for k, v in data['kinds'].items()) or 'none'})"
    )
    summary = data.get("summary") or {}
    member_types = ", ".join(f"{k}={v}" for k, v in (summary.get("member_types") or {}).items())
    edge_types = ", ".join(f"{k}={v}" for k, v in (summary.get("edge_types") or {}).items())
    top_text = ", ".join(
        f"{_md_cell(m.get('label') or m.get('value'))} "
        f"({m.get('edges', 0)} edges, {m.get('evidence', 0)} evidence)"
        for m in (summary.get("top_members") or [])
    )
    if member_types:
        lines.append(f"- Members by type: {member_types}")
    if edge_types:
        lines.append(f"- Relationships by type: {edge_types}")
    if summary.get("first_observed") or summary.get("last_observed"):
        lines.append(
            f"- Observed window: {_short_time(summary.get('first_observed'))} -> "
            f"{_short_time(summary.get('last_observed'))}"
        )
    if top_text:
        lines.append(f"- Top connected members: {top_text}")
    if data.get("description"):
        lines.extend(["", "## Description", "", data["description"]])
    lines.extend(["", f"## Members ({data['member_count']})", ""])
    if data["members"]:
        lines.append("| label | type | value | last seen |")
        lines.append("| --- | --- | --- | --- |")
        for member in data["members"]:
            lines.append(
                "| "
                + " | ".join(
                    [
                        _md_cell(member.get("label")),
                        _md_cell(member.get("type")),
                        _md_cell(member.get("value")),
                        _md_cell(_short_time(member.get("last_seen"))),
                    ]
                )
                + " |"
            )
    else:
        lines.append("No members.")
    lines.extend(["", f"## Relationships ({data['edge_count']})", ""])
    if data["edges"]:
        lines.append("| source | type | target | confidence | observed |")
        lines.append("| --- | --- | --- | --- | --- |")
        for edge in data["edges"]:
            lines.append(
                "| "
                + " | ".join(
                    [
                        _md_cell(edge.get("source_label") or edge.get("source_id")),
                        _md_cell(edge.get("type")),
                        _md_cell(edge.get("target_label") or edge.get("target_id")),
                        _md_cell(edge.get("confidence")),
                        _md_cell(_short_time(edge.get("observed_at"))),
                    ]
                )
                + " |"
            )
    else:
        lines.append("No relationships.")
    lines.extend(["", f"## Evidence ({data['evidence_count']} of {data['evidence_total']})", ""])
    if data["evidence"]:
        lines.append("| when | subject | kind | summary | source |")
        lines.append("| --- | --- | --- | --- | --- |")
        for item in data["evidence"]:
            subject = item.get("subject_label") or item.get("subject_id") or ""
            lines.append(
                "| "
                + " | ".join(
                    [
                        _md_cell(_short_time(item.get("observed_at"))),
                        _md_cell(subject),
                        _md_cell(item.get("kind")),
                        _md_cell(item.get("summary")),
                        _md_cell(item.get("source")),
                    ]
                )
                + " |"
            )
    else:
        lines.append("No evidence recorded.")
    return "\n".join(lines) + "\n"


_CASE_HTML_STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; padding: 32px; font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #1c2430; background: #f4f6f9; }
main { max-width: 1100px; margin: 0 auto; background: #fff; border: 1px solid #d9e0e8; border-radius: 10px; padding: 32px 36px; }
h1 { margin: 0 0 4px; font-size: 26px; }
h2 { margin: 28px 0 10px; font-size: 17px; border-bottom: 1px solid #e3e8ee; padding-bottom: 6px; }
.sub { color: #5b6878; font-size: 13px; margin-bottom: 18px; }
.cards { display: flex; gap: 12px; flex-wrap: wrap; margin: 16px 0 8px; }
.card { flex: 1 1 140px; border: 1px solid #d9e0e8; border-radius: 8px; padding: 10px 14px; background: #f8fafc; }
.card b { display: block; font-size: 22px; }
.card span { color: #5b6878; font-size: 12px; text-transform: uppercase; letter-spacing: .04em; }
table { width: 100%; border-collapse: collapse; margin-top: 6px; }
th { text-align: left; font-size: 12px; text-transform: uppercase; letter-spacing: .04em; color: #5b6878; border-bottom: 2px solid #d9e0e8; padding: 6px 8px; }
td { border-bottom: 1px solid #eef1f5; padding: 6px 8px; vertical-align: top; word-break: break-word; }
tr:nth-child(even) td { background: #fafbfd; }
code, .mono { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px; }
.pill { display: inline-block; padding: 1px 7px; border-radius: 999px; background: #e8eef6; font-size: 11px; }
.muted { color: #5b6878; }
.desc { white-space: pre-wrap; background: #f8fafc; border: 1px solid #e3e8ee; border-radius: 8px; padding: 12px 14px; }
footer { margin-top: 28px; color: #5b6878; font-size: 12px; }
@media print { body { background: #fff; padding: 0; } main { border: 0; padding: 0; } }
"""


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _render_case_html(data: dict[str, Any]) -> str:
    case = data["case"]
    title = _esc(case.get("label") or case.get("id"))
    kind_text = ", ".join(f"{key}: {value}" for key, value in data["kinds"].items()) or "none"
    parts: list[str] = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Case pack - {title}</title>",
        f"<style>{_CASE_HTML_STYLE}</style></head><body><main>",
        f"<h1>{title}</h1>",
        f'<div class="sub"><code>{_esc(case.get("id"))}</code> &middot; generated '
        f"{_esc(data['generated_at'])} &middot; Unforgotten {_esc(data['version'])}</div>",
        '<div class="cards">',
        f'<div class="card"><b>{data["member_count"]}</b><span>members</span></div>',
        f'<div class="card"><b>{data["edge_count"]}</b><span>relationships</span></div>',
        f'<div class="card"><b>{data["evidence_count"]}</b><span>evidence (of '
        f"{data['evidence_total']})</span></div>",
        "</div>",
    ]
    summary = data.get("summary") or {}
    if summary:
        member_types = ", ".join(
            f"{key}: {value}" for key, value in (summary.get("member_types") or {}).items()
        )
        edge_types = ", ".join(
            f"{key}: {value}" for key, value in (summary.get("edge_types") or {}).items()
        )
        parts.append("<h2>Dashboard</h2>")
        parts.append('<div class="desc">')
        if member_types:
            parts.append(f"<div>Members by type: {_esc(member_types)}</div>")
        if edge_types:
            parts.append(f"<div>Relationships by type: {_esc(edge_types)}</div>")
        if summary.get("first_observed") or summary.get("last_observed"):
            parts.append(
                "<div>Observed window: "
                f"{_esc(_short_time(summary.get('first_observed')))} &rarr; "
                f"{_esc(_short_time(summary.get('last_observed')))}</div>"
            )
        if summary.get("top_members"):
            parts.append("<div>Top connected members:</div><ul>")
            for member in summary["top_members"]:
                parts.append(
                    f"<li>{_esc(member.get('label') or member.get('value'))} "
                    f'<span class="muted">({_esc(member.get("type"))}; '
                    f"{_esc(member.get('edges', 0))} edges, "
                    f"{_esc(member.get('evidence', 0))} evidence)</span></li>"
                )
            parts.append("</ul>")
        parts.append("</div>")

    if data.get("description"):
        parts.append("<h2>Description</h2>")
        parts.append(f'<div class="desc">{_esc(data["description"])}</div>')

    parts.append(f"<h2>Members ({data['member_count']})</h2>")
    if data["members"]:
        parts.append(
            "<table><thead><tr><th>label</th><th>type</th><th>value</th>"
            "<th>last seen</th></tr></thead><tbody>"
        )
        for member in data["members"]:
            parts.append(
                "<tr>"
                f"<td>{_esc(member.get('label'))}</td>"
                f'<td><span class="pill">{_esc(member.get("type"))}</span></td>'
                f"<td>{_esc(member.get('value'))}</td>"
                f'<td class="mono muted">{_esc(_short_time(member.get("last_seen")))}</td>'
                "</tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append('<p class="muted">No members.</p>')

    parts.append(f"<h2>Relationships ({data['edge_count']})</h2>")
    if data["edges"]:
        parts.append(
            "<table><thead><tr><th>source</th><th>type</th><th>target</th>"
            "<th>confidence</th><th>observed</th></tr></thead><tbody>"
        )
        for edge in data["edges"]:
            parts.append(
                "<tr>"
                f"<td>{_esc(edge.get('source_label') or edge.get('source_id'))}</td>"
                f'<td><span class="pill">{_esc(edge.get("type"))}</span></td>'
                f"<td>{_esc(edge.get('target_label') or edge.get('target_id'))}</td>"
                f"<td>{_esc(edge.get('confidence'))}</td>"
                f'<td class="mono muted">{_esc(_short_time(edge.get("observed_at")))}</td>'
                "</tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append('<p class="muted">No relationships.</p>')

    parts.append(
        f"<h2>Evidence ({data['evidence_count']} of {data['evidence_total']}) "
        f'<span class="muted" style="font-weight:400;font-size:12px">{_esc(kind_text)}</span></h2>'
    )
    if data["evidence"]:
        parts.append(
            "<table><thead><tr><th>when</th><th>subject</th><th>kind</th>"
            "<th>summary</th><th>source</th></tr></thead><tbody>"
        )
        for item in data["evidence"]:
            parts.append(
                "<tr>"
                f'<td class="mono muted">{_esc(_short_time(item.get("observed_at")))}</td>'
                f"<td>{_esc(item.get('subject_label') or item.get('subject_id'))}"
                f' <span class="muted">{_esc(item.get("subject_type"))}</span></td>'
                f'<td><span class="pill">{_esc(item.get("kind"))}</span></td>'
                f"<td>{_esc(item.get('summary'))}</td>"
                f'<td class="mono muted">{_esc(item.get("source"))}</td>'
                "</tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append('<p class="muted">No evidence recorded.</p>')

    parts.append(
        "<footer>Generated by Unforgotten. Checksums for every file are in "
        "manifest.json inside the case pack.</footer>"
    )
    parts.append("</main></body></html>")
    return "\n".join(parts) + "\n"


def build_case_pack_bytes(
    store: GraphStore,
    case_id: str,
    *,
    formats: str | list[str] | tuple[str, ...] | None = None,
    depth: int = 4,
    limit: int = 5000,
) -> tuple[bytes, dict[str, Any]]:
    """Build a case pack zip in memory. Returns (zip_bytes, manifest)."""
    chosen = normalize_case_pack_formats(formats)
    data, subgraph = _collect_case_data(store, case_id, depth=depth, limit=limit)
    files: dict[str, bytes] = {}
    files["case.json"] = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    if "html" in chosen:
        files["case.html"] = _render_case_html(data).encode("utf-8")
    if "md" in chosen:
        files["case.md"] = _render_case_markdown(data).encode("utf-8")
    files["graph.json"] = json.dumps(subgraph, ensure_ascii=False, indent=2).encode("utf-8")
    files["graph.graphml"] = export_graph_graphml(
        store=store, root_id=case_id, depth=depth, limit=limit
    ).encode("utf-8")

    manifest: dict[str, Any] = {
        "schema": CASE_PACK_SCHEMA,
        "created_at": data["generated_at"],
        "version": __version__,
        "case_id": case_id,
        "case_label": data["case"].get("label", ""),
        "formats": chosen,
        "member_count": data["member_count"],
        "edge_count": data["edge_count"],
        "evidence_count": data["evidence_count"],
        "files": [
            {
                "path": name,
                "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
            for name, payload in sorted(files.items())
        ],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for name in sorted(files):
            archive.writestr(name, files[name])
    return buffer.getvalue(), manifest


def write_case_pack(
    store: GraphStore,
    case_id: str,
    *,
    output: str | Path,
    formats: str | list[str] | tuple[str, ...] | None = None,
    depth: int = 4,
    limit: int = 5000,
) -> tuple[Path, dict[str, Any]]:
    """Write a case pack zip to disk. Returns (path, manifest)."""
    payload, manifest = build_case_pack_bytes(
        store, case_id, formats=formats, depth=depth, limit=limit
    )
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(payload)
    except OSError as exc:
        raise ExportError(f"Could not write case pack '{path}': {exc}") from exc
    return path, manifest


def _validate_keep(keep: int) -> int:
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 1:
        raise ValidationError("keep must be a positive integer")
    return keep


def _rotated_pack_key(path: Path, slug: str) -> tuple[int, int, str] | None:
    match = re.match(rf"^{re.escape(slug)}-(\d+)(?:-(\d+))?\.zip$", path.name)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2) or 0), path.name


def prune_case_packs(directory: str | Path, slug: str, keep: int) -> list[Path]:
    """Delete oldest rotated case packs for a slug, keeping the newest ``keep`` files."""
    bounded = _validate_keep(keep)
    folder = Path(directory)
    if not folder.is_dir():
        return []
    matched: list[tuple[tuple[int, int, str], Path]] = []
    for path in folder.iterdir():
        if not path.is_file():
            continue
        key = _rotated_pack_key(path, slug)
        if key is not None:
            matched.append((key, path))
    matched.sort(key=lambda item: item[0])
    stale = matched[:-bounded] if len(matched) > bounded else []
    deleted: list[Path] = []
    for _, path in stale:
        try:
            path.unlink()
        except OSError as exc:
            raise ExportError(f"Could not prune old case pack '{path}': {exc}") from exc
        deleted.append(path)
    return deleted


def write_rotated_case_pack(
    store: GraphStore,
    case_id: str,
    *,
    directory: str | Path,
    keep: int = 10,
    formats: str | list[str] | tuple[str, ...] | None = None,
    depth: int = 4,
    limit: int = 5000,
) -> tuple[Path, dict[str, Any], list[Path]]:
    """Write a timestamped case pack and prune older versions for the same case.

    Returns ``(path, manifest, pruned_paths)``. Only files matching
    ``<case-slug>-<digits>[-<counter>].zip`` are eligible for pruning, so unrelated
    files in the directory are never touched.
    """
    bounded = _validate_keep(keep)
    case = store.get_case(case_id)
    if case is None:
        raise KeyError(case_id)
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    slug = _case_slug(case)
    stamp = re.sub(r"\D", "", utc_now_iso())[:20] or "0" * 14
    candidate = folder / f"{slug}-{stamp}.zip"
    counter = 1
    while candidate.exists():
        candidate = folder / f"{slug}-{stamp}-{counter}.zip"
        counter += 1
    path, manifest = write_case_pack(
        store, case_id, output=candidate, formats=formats, depth=depth, limit=limit
    )
    pruned = prune_case_packs(folder, slug, bounded)
    return path, manifest, pruned
