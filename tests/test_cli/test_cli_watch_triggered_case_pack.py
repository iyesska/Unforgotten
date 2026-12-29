from __future__ import annotations

import json
import zipfile

from unforgotten.cli.app import main
from unforgotten.core.app import UnforgottenApp
from unforgotten.core.models import (
    Confidence,
    Investigation,
    MatchStatus,
    QueryMethod,
    ScanResult,
    UsernameScan,
)
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.history import HistoryStore
from unforgotten.storage.watchlist import WatchStore


def _result(
    username: str,
    provider_id: str,
    *,
    confidence: Confidence = Confidence.HIGH,
    url: str | None = None,
    category: str = "development",
    status: MatchStatus = MatchStatus.FOUND,
) -> ScanResult:
    return ScanResult(
        username=username,
        provider_id=provider_id,
        provider_name=provider_id.title(),
        category=category,
        site_url=f"https://{provider_id}.example",
        profile_url=url if url is not None else f"https://{provider_id}.example/{username}",
        status=status,
        confidence=confidence,
        reason="mock",
        evidence="",
        method=QueryMethod.STATUS_CODE,
        http_status=200,
        elapsed_ms=1,
        checked_at="2026-01-01T00:00:00+00:00",
    )


def _investigation(inv_id: str, username: str, results: list[ScanResult]) -> Investigation:
    inv = Investigation(id=inv_id, usernames=[username], started_at="2026-01-01T00:00:00+00:00")
    inv.scans.append(UsernameScan(username=username, results=results))
    return inv


def _setup(monkeypatch, tmp_path):
    history = HistoryStore(tmp_path / "history.db")
    graph = GraphStore(tmp_path / "graph.db")
    cache = CacheStore(tmp_path / "cache.db")
    watchlist = WatchStore(tmp_path / "watchlist.db")
    monkeypatch.setattr("unforgotten.core.app.HistoryStore", lambda: history)
    monkeypatch.setattr("unforgotten.core.app.GraphStore", lambda: graph)
    monkeypatch.setattr("unforgotten.core.app.CacheStore", lambda: cache)
    monkeypatch.setattr("unforgotten.core.app.WatchStore", lambda: watchlist)
    return graph, cache


def _scans() -> list[Investigation]:
    return [
        _investigation(
            "inv-1",
            "alice",
            [
                _result("alice", "github"),
                _result("alice", "reddit", confidence=Confidence.MEDIUM, category="social"),
            ],
        ),
        _investigation(
            "inv-2",
            "alice",
            [
                _result("alice", "github", confidence=Confidence.MEDIUM),
                _result("alice", "gitlab", url="https://gitlab.com/alice"),
            ],
        ),
        _investigation(
            "inv-3",
            "alice",
            [
                _result("alice", "github", confidence=Confidence.MEDIUM),
                _result("alice", "gitlab", url="https://gitlab.com/alice"),
            ],
        ),
    ]


def test_cli_watch_run_records_changes_in_case_and_writes_pack(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "240")
    graph, _cache = _setup(monkeypatch, tmp_path)
    case = graph.create_case("Watch Case")
    scans = _scans()

    def fake_scan(self, usernames, **kwargs):
        return scans.pop(0), {}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    pack_path = tmp_path / "watch-pack.zip"

    assert main(["--no-color", "watch", "add", "alice", "-p", "github", "--every", "1h"]) == 0
    capsys.readouterr()

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--case",
            "Watch Case",
            "--case-pack",
            str(pack_path),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "baseline established" in out
    assert (
        f"Recorded 0 watch change(s) in case Watch Case ({case.id}); 1 username(s) linked." in out
    )
    assert "No watch changes detected; case pack not written." in out
    assert not pack_path.exists()
    assert [member.value for member in graph.case_members(case.id)] == ["alice"]

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--case",
            "Watch Case",
            "--case-pack",
            str(pack_path),
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["results"]) == 1
    assert payload["results"][0]["has_changes"] is True
    summary = payload["case"]
    assert summary["case_id"] == case.id
    assert summary["usernames"] == ["alice"]
    assert summary["evidence_added"] == 3
    assert summary["runs"][0]["added"] == 1
    assert summary["runs"][0]["removed"] == 1
    assert summary["runs"][0]["changed"] == 1
    pack = payload["case_pack"]
    assert pack["path"] == str(pack_path)
    assert pack_path.exists()
    with zipfile.ZipFile(pack_path) as archive:
        names = set(archive.namelist())
        assert {"case.json", "case.html", "case.md", "manifest.json"} <= names
        case_data = json.loads(archive.read("case.json"))
        kinds = sorted(item["kind"] for item in case_data["evidence"])
        assert kinds == ["watch_changed", "watch_found", "watch_lost"]

    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--case",
            "Watch Case",
            "--case-pack",
            str(tmp_path / "quiet.zip"),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert f"Recorded 0 watch change(s) in case Watch Case ({case.id})" in out
    assert "No watch changes detected; case pack not written." in out
    assert not (tmp_path / "quiet.zip").exists()


def test_cli_watch_run_case_pack_dir_rotates_and_prunes(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("COLUMNS", "240")
    graph, _cache = _setup(monkeypatch, tmp_path)
    graph.create_case("Rotate Case")
    folder = tmp_path / "packs"
    scans = [
        _investigation("inv-0", "alice", [_result("alice", "github")]),
        _investigation(
            "inv-1",
            "alice",
            [_result("alice", "github"), _result("alice", "gitlab")],
        ),
        _investigation(
            "inv-2",
            "alice",
            [
                _result("alice", "github", confidence=Confidence.MEDIUM),
                _result("alice", "gitlab"),
            ],
        ),
        _investigation(
            "inv-3",
            "alice",
            [
                _result("alice", "github"),
                _result("alice", "gitlab"),
                _result("alice", "reddit", category="social"),
            ],
        ),
        _investigation(
            "inv-4",
            "alice",
            [
                _result("alice", "github"),
                _result("alice", "gitlab"),
                _result("alice", "reddit", category="social"),
                _result("alice", "codeberg"),
            ],
        ),
    ]

    def fake_scan(self, usernames, **kwargs):
        return scans.pop(0), {}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    assert main(["--no-color", "watch", "add", "alice", "-p", "github", "--every", "1h"]) == 0
    capsys.readouterr()

    base_args = [
        "--no-color",
        "watch",
        "run",
        "alice",
        "--case",
        "Rotate Case",
        "--case-pack-dir",
        str(folder),
        "--case-pack-keep",
        "2",
    ]
    code = main(base_args)
    assert code == 0
    out = capsys.readouterr().out
    assert "No watch changes detected; case pack not written." in out
    assert not folder.exists()

    written = []
    pruned_runs = []
    for _ in range(3):
        code = main([*base_args, "--json"])
        assert code == 0
        payload = json.loads(capsys.readouterr().out)
        pack = payload["case_pack"]
        assert pack["keep"] == 2
        written.append(pack["path"])
        pruned_runs.append(pack["pruned"])
    assert [len(item) for item in pruned_runs] == [0, 0, 1]
    assert pruned_runs[2] == [written[0]]
    assert len(set(written)) == 3
    assert not (tmp_path / written[0]).exists()
    remaining = sorted(p.name for p in folder.iterdir())
    assert len(remaining) == 2
    assert all(name.startswith("rotate-case-") and name.endswith(".zip") for name in remaining)

    code = main(base_args)
    assert code == 0
    out = capsys.readouterr().out
    assert "Case pack created:" in out
    assert "Pruned 1 old case pack(s)." in out
    assert len(list(folder.iterdir())) == 2


def test_cli_watch_run_case_flag_validation(monkeypatch, tmp_path, capsys):
    _setup(monkeypatch, tmp_path)

    code = main(["--no-color", "watch", "run", "alice", "--case-pack", "out.zip"])
    assert code == 2
    assert "--case-pack/--case-pack-dir requires --case" in capsys.readouterr().out

    code = main(["--no-color", "watch", "run", "alice", "--case-pack-dir", "outdir"])
    assert code == 2
    assert "--case-pack/--case-pack-dir requires --case" in capsys.readouterr().out

    graph, _cache = _setup(monkeypatch, tmp_path / "both")
    graph.create_case("Both Case")
    code = main(
        [
            "--no-color",
            "watch",
            "run",
            "alice",
            "--case",
            "Both Case",
            "--case-pack",
            "out.zip",
            "--case-pack-dir",
            "outdir",
        ]
    )
    assert code == 2
    assert "--case-pack and --case-pack-dir are mutually exclusive" in capsys.readouterr().out

    code = main(["--no-color", "watch", "run", "alice", "--case", "Missing Case"])
    assert code == 2
    assert "Graph case not found: Missing Case" in capsys.readouterr().out
