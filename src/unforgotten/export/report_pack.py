from __future__ import annotations

import hashlib
import json
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from unforgotten.core.errors import ExportError, ValidationError
from unforgotten.core.graph import utc_now_iso
from unforgotten.core.models import Investigation
from unforgotten.export.engine import ExportEngine
from unforgotten.export.graph_export import export_graph_graphml, export_graph_json
from unforgotten.intelligence.analysis import summarize_investigation
from unforgotten.storage.graph import GraphStore
from unforgotten.version import __version__

REPORT_PACK_SCHEMA = "unforgotten.report-pack/1"
REPORT_PACK_FORMATS = ("html", "md", "txt", "csv")


def normalize_pack_formats(formats: str | list[str] | tuple[str, ...] | None) -> list[str]:
    """Normalize requested pack report formats, preserving order and rejecting unknowns."""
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
            # investigation.json is always included in the pack.
            continue
        if fmt not in REPORT_PACK_FORMATS:
            valid = ", ".join([*REPORT_PACK_FORMATS, "json"])
            raise ValidationError(f"Unsupported report pack format: {item} (valid: {valid})")
        if fmt not in chosen:
            chosen.append(fmt)
    return chosen


def _build_files(
    investigation: Investigation,
    formats: list[str],
    summary: dict[str, Any],
) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    payload = json.dumps(
        {"investigation": investigation.to_dict(), "summary": summary},
        ensure_ascii=False,
        indent=2,
    )
    files["investigation.json"] = payload.encode("utf-8")

    engine = ExportEngine()
    with tempfile.TemporaryDirectory(prefix="unforgotten-pack-") as tmp:
        tmpdir = Path(tmp)
        for fmt in formats:
            rendered = engine.export(investigation, output=tmpdir / f"report.{fmt}", fmt=fmt)
            files[f"report.{fmt}"] = rendered.read_bytes()
    return files


def build_report_pack(
    investigation: Investigation,
    *,
    output: str | Path,
    formats: str | list[str] | tuple[str, ...] | None = None,
    graph: GraphStore | None = None,
    root_id: str | None = None,
    depth: int = 2,
    limit: int = 5000,
) -> Path:
    """Build a shareable zip pack with report renders, graph bundle, and checksums."""
    chosen = normalize_pack_formats(formats)
    summary = summarize_investigation(investigation)
    files = _build_files(investigation, chosen, summary)

    if graph is not None:
        graph_data = export_graph_json(
            store=graph,
            root_id=root_id,
            depth=max(0, min(int(depth), 4)),
            limit=max(1, int(limit)),
        )
        files["graph.json"] = json.dumps(graph_data, ensure_ascii=False, indent=2).encode("utf-8")
        files["graph.graphml"] = export_graph_graphml(
            store=graph,
            root_id=root_id,
            depth=max(0, min(int(depth), 4)),
            limit=max(1, int(limit)),
        ).encode("utf-8")

    manifest: dict[str, Any] = {
        "schema": REPORT_PACK_SCHEMA,
        "created_at": utc_now_iso(),
        "version": __version__,
        "investigation_id": investigation.id,
        "usernames": list(investigation.usernames),
        "formats": chosen,
        "graph_root_id": root_id if graph is not None else None,
        "summary": {
            "total_checks": summary.get("total_checks", 0),
            "total_found": summary.get("total_found", 0),
            "status_counts": summary.get("status_counts", {}),
        },
        "files": [
            {
                "path": name,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            for name, data in sorted(files.items())
        ],
    }

    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )
            for name in sorted(files):
                archive.writestr(name, files[name])
    except OSError as exc:
        raise ExportError(f"Could not write report pack '{path}': {exc}") from exc
    return path


def verify_report_pack(path: str | Path) -> dict[str, Any]:
    """Verify a report pack's manifest and per-file SHA-256 checksums."""
    source = Path(path)
    try:
        with zipfile.ZipFile(source) as archive:
            names = set(archive.namelist())
            if "manifest.json" not in names:
                raise ValidationError("Report pack is missing manifest.json.")
            try:
                manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValidationError(f"Report pack manifest is invalid: {exc}") from exc
            if not isinstance(manifest, dict):
                raise ValidationError("Report pack manifest must be a JSON object.")
            entries = manifest.get("files")
            if not isinstance(entries, list) or not entries:
                raise ValidationError("Report pack manifest has no file entries.")
            mismatches: list[str] = []
            verified = 0
            for entry in entries:
                if not isinstance(entry, dict):
                    mismatches.append("<invalid entry>")
                    continue
                name = entry.get("path")
                expected = entry.get("sha256")
                if not isinstance(name, str) or not name:
                    mismatches.append("<missing path>")
                    continue
                if name not in names:
                    mismatches.append(f"{name}: missing")
                    continue
                data = archive.read(name)
                actual = hashlib.sha256(data).hexdigest()
                if expected != actual:
                    mismatches.append(f"{name}: checksum mismatch")
                    continue
                if "size" in entry and entry.get("size") != len(data):
                    mismatches.append(f"{name}: size mismatch")
                    continue
                verified += 1
    except zipfile.BadZipFile as exc:
        raise ValidationError(f"Invalid report pack '{source}': {exc}") from exc
    except OSError as exc:
        raise ValidationError(f"Could not open report pack '{source}': {exc}") from exc

    return {
        "ok": not mismatches,
        "path": str(source),
        "schema": manifest.get("schema", ""),
        "investigation_id": manifest.get("investigation_id"),
        "files": verified,
        "mismatches": mismatches,
    }
