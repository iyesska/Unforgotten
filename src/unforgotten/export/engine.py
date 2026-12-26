from __future__ import annotations

import csv
import json
from html import escape
from pathlib import Path
from typing import Any

from unforgotten.core.errors import ExportError
from unforgotten.core.models import Investigation, MatchStatus
from unforgotten.intelligence.analysis import summarize_investigation


class ExportEngine:
    """Exports investigation data to common report formats."""

    SUPPORTED_FORMATS = ("json", "csv", "txt", "html", "md")

    def export(self, investigation: Investigation, *, output: str | Path, fmt: str) -> Path:
        format_name = fmt.strip().lower().lstrip(".")
        if format_name == "markdown":
            format_name = "md"
        if format_name not in self.SUPPORTED_FORMATS:
            raise ExportError(f"Unsupported export format: {fmt}")

        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = investigation.to_dict()
        summary = summarize_investigation(investigation)

        try:
            if format_name == "json":
                path.write_text(
                    json.dumps(
                        {"investigation": data, "summary": summary}, ensure_ascii=False, indent=2
                    ),
                    encoding="utf-8",
                )
            elif format_name == "csv":
                self._write_csv(path, investigation)
            elif format_name == "txt":
                self._write_txt(path, investigation, summary)
            elif format_name == "html":
                self._write_html(path, investigation, summary)
            elif format_name == "md":
                self._write_markdown(path, investigation, summary)
        except OSError as exc:
            raise ExportError(f"Could not write report '{path}': {exc}") from exc
        return path

    def _write_csv(self, path: Path, investigation: Investigation) -> None:
        fieldnames = [
            "investigation_id",
            "username",
            "provider_id",
            "provider_name",
            "category",
            "site_url",
            "profile_url",
            "status",
            "confidence",
            "reason",
            "evidence",
            "method",
            "http_status",
            "elapsed_ms",
            "checked_at",
            "from_cache",
            "error",
            "final_url",
        ]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for scan in investigation.scans:
                for result in scan.results:
                    row = {"investigation_id": investigation.id, **result.to_dict()}
                    writer.writerow(row)

    def _write_txt(self, path: Path, investigation: Investigation, summary: dict[str, Any]) -> None:
        lines: list[str] = []
        lines.append("UNFORGOTTEN INVESTIGATION REPORT")
        lines.append("=" * 32)
        lines.append(f"Investigation: {investigation.id}")
        lines.append(f"Started:       {investigation.started_at}")
        lines.append(f"Finished:      {investigation.finished_at or '-'}")
        lines.append(f"Duration:      {investigation.duration_ms or 0} ms")
        lines.append(f"Usernames:     {', '.join(investigation.usernames)}")
        lines.append("")
        lines.append("Summary")
        lines.append("-------")
        lines.append(f"Total checks:  {summary.get('total_checks', 0)}")
        lines.append(f"Total found:   {summary.get('total_found', 0)}")
        status_counts = summary.get("status_counts", {})
        if isinstance(status_counts, dict):
            for key, value in status_counts.items():
                lines.append(f"  - {key}: {value}")
        lines.append("")
        lines.append("Note: A username match does not confirm the same real-world person.")
        lines.append("")

        for scan in investigation.scans:
            lines.append(f"Username: {scan.username}")
            lines.append("-" * (10 + len(scan.username)))
            found = [r for r in scan.results if r.status == MatchStatus.FOUND]
            if not found:
                lines.append("No public profile matches found with high-confidence rules.")
            else:
                for result in found:
                    lines.append(f"[FOUND] {result.provider_name} ({result.category})")
                    lines.append(f"  URL:        {result.profile_url or '-'}")
                    if result.final_url and result.final_url != result.profile_url:
                        lines.append(f"  Final URL:  {result.final_url}")
                    lines.append(f"  Confidence: {result.confidence.value}")
                    lines.append(f"  Reason:     {result.reason}")
                    if result.evidence:
                        lines.append(f"  Evidence:   {result.evidence}")
            lines.append("")

        path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    def _write_markdown(
        self, path: Path, investigation: Investigation, summary: dict[str, Any]
    ) -> None:
        def cell(value: object) -> str:
            text = str(value if value is not None else "-")
            text = text.replace("|", "\\|").replace("\n", " ").strip()
            return text or "-"

        lines: list[str] = [
            "# Unforgotten Investigation Report",
            "",
            f"- **Investigation:** `{investigation.id}`",
            f"- **Started:** {investigation.started_at}",
            f"- **Finished:** {investigation.finished_at or '-'}",
            f"- **Duration:** {investigation.duration_ms or 0} ms",
            f"- **Usernames:** {', '.join(f'`{name}`' for name in investigation.usernames)}",
            f"- **Total checks:** {summary.get('total_checks', 0)}",
            f"- **Total found:** {summary.get('total_found', 0)}",
            "",
            "> A username match only indicates that the same username exists on a platform.",
            "> It does not confirm the same real-world identity.",
            "",
            "## Summary",
            "",
        ]

        status_counts = summary.get("status_counts", {})
        if isinstance(status_counts, dict) and status_counts:
            lines.extend(["| Status | Count |", "| --- | ---: |"])
            ordered_keys = ["found", "not_found", "unknown", "error", "invalid"]
            seen_keys: set[str] = set()
            for key in ordered_keys:
                if key in status_counts:
                    lines.append(f"| {key} | {int(status_counts[key])} |")
                    seen_keys.add(key)
            for key, value in status_counts.items():
                if key not in seen_keys:
                    lines.append(f"| {cell(key)} | {int(value)} |")
        else:
            lines.append("No status data available.")

        categories = summary.get("found_by_category", {})
        if isinstance(categories, dict) and categories:
            top = sorted(categories.items(), key=lambda kv: (-int(kv[1]), str(kv[0])))
            lines.extend(
                ["", "**Matches by category:** " + ", ".join(f"{cell(k)} ({v})" for k, v in top)]
            )

        lines.extend(["", "## Results by username", ""])
        for scan in investigation.scans:
            found = [r for r in scan.results if r.status == MatchStatus.FOUND]
            lines.extend([f"### {cell(scan.username)}", ""])
            if not found:
                lines.extend(["No public profile matches found.", ""])
                continue
            lines.extend(
                [
                    "| Platform | Category | Confidence | Profile | Evidence |",
                    "| --- | --- | --- | --- | --- |",
                ]
            )
            for result in found:
                profile = f"<{result.profile_url}>" if result.profile_url else "-"
                detail = result.evidence or result.reason or "-"
                lines.append(
                    f"| {cell(result.provider_name)} | {cell(result.category)} | "
                    f"{cell(result.confidence.value)} | {cell(profile)} | {cell(detail)} |"
                )
            lines.append("")

        path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    def _write_html(
        self, path: Path, investigation: Investigation, summary: dict[str, Any]
    ) -> None:
        title = f"Unforgotten Report - {investigation.id}"
        rows: list[str] = []
        for scan in investigation.scans:
            for result in scan.results:
                profile = escape(result.profile_url or "")
                link = f'<a href="{profile}">{profile}</a>' if profile else "-"
                final = escape(result.final_url or "")
                final_link = f'<a href="{final}">{final}</a>' if final else "-"
                rows.append(
                    "<tr>"
                    f"<td>{escape(scan.username)}</td>"
                    f"<td>{escape(result.provider_name)}</td>"
                    f"<td>{escape(result.category)}</td>"
                    f"<td class='status status-{escape(result.status.value)}'>{escape(result.status.value)}</td>"
                    f"<td>{escape(result.confidence.value)}</td>"
                    f"<td>{link}</td>"
                    f"<td>{final_link}</td>"
                    f"<td>{escape(result.reason)}</td>"
                    f"<td>{escape(str(result.http_status) if result.http_status is not None else '-')}</td>"
                    "</tr>"
                )

        status_counts = summary.get("status_counts", {}) if isinstance(summary, dict) else {}
        summary_items = "".join(
            f"<li><strong>{escape(str(k))}:</strong> {escape(str(v))}</li>"
            for k, v in (status_counts.items() if isinstance(status_counts, dict) else [])
        )

        html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{escape(title)}</title>
  <style>
    :root {{
      --bg: #f6f7f9;
      --card: #ffffff;
      --ink: #18212b;
      --muted: #5a6775;
      --line: #d9e0e7;
      --accent: #0f766e;
      --found: #166534;
      --notfound: #6b7280;
      --unknown: #92400e;
      --error: #991b1b;
      --invalid: #7c2d12;
    }}
    body {{ margin: 0; font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; background: var(--bg); color: var(--ink); }}
    main {{ max-width: 1400px; margin: 0 auto; padding: 24px; }}
    .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 20px; margin-bottom: 16px; }}
    h1, h2 {{ margin: 0 0 12px 0; }}
    p, li {{ color: var(--muted); }}
    .meta {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px 16px; }}
    .meta div {{ padding: 4px 0; }}
    .label {{ color: var(--ink); font-weight: 600; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
    th, td {{ border-bottom: 1px solid var(--line); padding: 10px 8px; text-align: left; vertical-align: top; }}
    th {{ position: sticky; top: 0; background: #fbfcfd; }}
    .status {{ font-weight: 600; text-transform: uppercase; font-size: 12px; letter-spacing: 0.03em; }}
    .status-found {{ color: var(--found); }}
    .status-not_found {{ color: var(--notfound); }}
    .status-unknown {{ color: var(--unknown); }}
    .status-error {{ color: var(--error); }}
    .status-invalid {{ color: var(--invalid); }}
    .note {{ border-left: 4px solid var(--accent); padding-left: 12px; }}
    a {{ color: #0b5fff; word-break: break-word; }}
    .table-wrap {{ overflow-x: auto; }}
  </style>
</head>
<body>
  <main>
    <div class="card">
      <h1>Unforgotten Investigation Report</h1>
      <p class="note">Matches indicate public profiles using the same username on different platforms. A username match does not confirm the same real-world person.</p>
      <div class="meta">
        <div><span class="label">Investigation:</span> {escape(investigation.id)}</div>
        <div><span class="label">Started:</span> {escape(investigation.started_at)}</div>
        <div><span class="label">Finished:</span> {escape(investigation.finished_at or "-")}</div>
        <div><span class="label">Duration:</span> {escape(str(investigation.duration_ms or 0))} ms</div>
        <div><span class="label">Usernames:</span> {escape(", ".join(investigation.usernames))}</div>
        <div><span class="label">Found:</span> {escape(str(summary.get("total_found", 0)))}</div>
      </div>
    </div>
    <div class="card">
      <h2>Summary</h2>
      <ul>{summary_items}</ul>
    </div>
    <div class="card table-wrap">
      <h2>Results</h2>
      <table>
        <thead>
          <tr>
            <th>Username</th>
            <th>Platform</th>
            <th>Category</th>
            <th>Status</th>
            <th>Confidence</th>
            <th>Profile URL</th>
            <th>Final URL</th>
            <th>Reason</th>
            <th>HTTP</th>
          </tr>
        </thead>
        <tbody>
          {"".join(rows)}
        </tbody>
      </table>
    </div>
  </main>
</body>
</html>"""
        path.write_text(html, encoding="utf-8")
