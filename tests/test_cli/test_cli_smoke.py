from __future__ import annotations

from unforgotten.cli.app import main


def test_cli_version(capsys):
    # argparse version action exits via SystemExit
    try:
        main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    out = capsys.readouterr().out
    assert "unforgotten" in out


def test_cli_platforms_list(capsys):
    code = main(["--no-color", "platforms", "list"])
    out = capsys.readouterr().out
    assert code == 0
    assert "github" in out.lower()
    assert "steam" in out.lower()
    assert "Total:" in out


def test_cli_config_show(capsys):
    code = main(["--no-color", "config", "show"])
    out = capsys.readouterr().out
    assert code == 0
    assert "scan:" in out


def test_cli_platforms_categories(capsys):
    code = main(["--no-color", "platforms", "categories"])
    out = capsys.readouterr().out
    assert code == 0
    assert "development" in out.lower()
    assert "Total:" in out


def test_cli_scan_json_no_history(monkeypatch, capsys):
    from unforgotten.core.app import UnforgottenApp
    from unforgotten.core.models import (
        Confidence,
        Investigation,
        MatchStatus,
        QueryMethod,
        ScanResult,
        UsernameScan,
    )

    def fake_scan(self, usernames, **kwargs):
        assert kwargs.get("save_history") is False
        inv = Investigation(
            id="inv_test", usernames=usernames, started_at="2026-01-01T00:00:00+00:00"
        )
        inv.scans.append(
            UsernameScan(
                username=usernames[0],
                results=[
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
                        elapsed_ms=10,
                    )
                ],
            )
        )
        return inv, {"total_found": 1, "total_checks": 1, "status_counts": {"found": 1}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    code = main(["--no-color", "scan", "alice", "--json", "--no-history", "--no-banner"])
    out = capsys.readouterr().out
    assert code == 0
    assert '"investigation"' in out
    assert '"total_found": 1' in out


def test_cli_scan_animate_flag_no_tty(monkeypatch, capsys):
    # --animate should be accepted and must not crash when not a TTY.
    from unforgotten.core.app import UnforgottenApp
    from unforgotten.core.models import Investigation, UsernameScan

    def fake_scan(self, usernames, **kwargs):
        inv = Investigation(
            id="inv_test2", usernames=usernames, started_at="2026-01-01T00:00:00+00:00"
        )
        inv.scans.append(UsernameScan(username=usernames[0], results=[]))
        return inv, {"total_found": 0, "total_checks": 0, "status_counts": {}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    code = main(["--no-color", "scan", "alice", "--animate", "--no-history", "--no-banner"])
    _ = capsys.readouterr().out
    assert code == 0


def test_cli_platforms_search(capsys):
    code = main(["--no-color", "platforms", "search", "discourse"])
    out = capsys.readouterr().out
    assert code == 0
    assert "python-discourse" in out.lower()
    assert "Total:" in out


def test_cli_platforms_list_search(capsys):
    code = main(["--no-color", "platforms", "list", "--search", "graphql"])
    out = capsys.readouterr().out
    assert code == 0
    assert "leetcode" in out.lower()
    assert "anilist" in out.lower()


def _fake_audit_results():
    from unforgotten.core.models import (
        Confidence,
        MatchStatus,
        QueryMethod,
        ScanResult,
    )

    return [
        ScanResult(
            username="zzprobe9f3k2xq7",
            provider_id="github",
            provider_name="GitHub",
            category="development",
            site_url="https://github.com",
            profile_url="https://github.com/zzprobe9f3k2xq7",
            status=MatchStatus.NOT_FOUND,
            confidence=Confidence.HIGH,
            reason="HTTP 404 response.",
            evidence="",
            method=QueryMethod.JSON_MARKERS,
            http_status=404,
            elapsed_ms=12,
        ),
        ScanResult(
            username="zzprobe9f3k2xq7",
            provider_id="soft404",
            provider_name="Soft 404",
            category="social",
            site_url="https://soft404.test",
            profile_url="https://soft404.test/zzprobe9f3k2xq7",
            status=MatchStatus.FOUND,
            confidence=Confidence.HIGH,
            reason="HTTP 200 response.",
            evidence="",
            method=QueryMethod.STATUS_CODE,
            http_status=200,
            elapsed_ms=20,
        ),
    ]


def test_cli_platforms_audit_reports_and_fails_on_found(monkeypatch, capsys):
    from unforgotten.core.app import UnforgottenApp

    captured = {}

    def fake_audit(self, username, **kwargs):
        captured["username"] = username
        captured.update(kwargs)
        return _fake_audit_results()

    monkeypatch.setattr(UnforgottenApp, "audit_platforms", fake_audit)
    code = main(
        [
            "--no-color",
            "platforms",
            "audit",
            "--platform",
            "soft404",
            "--fail-on-found",
        ]
    )
    out = capsys.readouterr().out
    assert code == 3
    assert "Audited 2 platforms" in out
    assert "not_found: 1" in out
    assert "found: 1" in out
    assert "! soft404: found" in out
    assert captured["username"] == "zzprobe9f3k2xq7"
    assert captured["platforms"] == ["soft404"]

    code = main(["--no-color", "platforms", "audit", "--json"])
    out = capsys.readouterr().out
    assert code == 0
    assert '"total": 2' in out
    assert '"found": 1' in out
    assert '"soft404"' in out


def test_cli_platforms_audit_requires_known_platform(capsys):
    code = main(["--no-color", "platforms", "audit", "--platform", "no-such-platform-xyz"])
    out = capsys.readouterr().out
    assert code == 2
    assert "No platforms matched" in out


def test_cli_platforms_search_no_match(capsys):
    code = main(["--no-color", "platforms", "search", "no-such-platform-xyz"])
    out = capsys.readouterr().out
    assert code == 0
    assert "No platforms matched" in out


def test_cli_scan_fail_on_found_exit_code(monkeypatch, capsys):
    from unforgotten.core.app import UnforgottenApp
    from unforgotten.core.models import Investigation, UsernameScan

    def fake_scan(self, usernames, **kwargs):
        inv = Investigation(
            id="inv_ff", usernames=usernames, started_at="2026-01-01T00:00:00+00:00"
        )
        inv.scans.append(UsernameScan(username=usernames[0], results=[]))
        return inv, {"total_found": 1, "total_checks": 1, "status_counts": {"found": 1}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    code = main(["--no-color", "scan", "alice", "--json", "--no-history", "--fail-on-found"])
    _ = capsys.readouterr().out
    assert code == 3


def test_cli_scan_fail_on_found_zero_matches(monkeypatch, capsys):
    from unforgotten.core.app import UnforgottenApp
    from unforgotten.core.models import Investigation, UsernameScan

    def fake_scan(self, usernames, **kwargs):
        inv = Investigation(
            id="inv_ff0", usernames=usernames, started_at="2026-01-01T00:00:00+00:00"
        )
        inv.scans.append(UsernameScan(username=usernames[0], results=[]))
        return inv, {"total_found": 0, "total_checks": 1, "status_counts": {"not_found": 1}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    code = main(["--no-color", "scan", "alice", "--json", "--no-history", "--fail-on-found"])
    _ = capsys.readouterr().out
    assert code == 0


def test_cli_scan_stealth_flags_passed_to_app(monkeypatch, capsys):
    from unforgotten.core.app import UnforgottenApp
    from unforgotten.core.models import Investigation, UsernameScan

    captured: dict[str, object] = {}

    def fake_scan(self, usernames, **kwargs):
        captured.update(kwargs)
        inv = Investigation(
            id="inv_stealth", usernames=usernames, started_at="2026-01-01T00:00:00+00:00"
        )
        inv.scans.append(UsernameScan(username=usernames[0], results=[]))
        return inv, {"total_found": 0, "total_checks": 0, "status_counts": {}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    code = main(
        [
            "--no-color",
            "scan",
            "alice",
            "--stealth",
            "--delay-ms",
            "150",
            "--jitter-ms",
            "300",
            "--json",
            "--no-history",
        ]
    )
    _ = capsys.readouterr().out
    assert code == 0
    assert captured["stealth"] is True
    assert captured["delay_ms"] == 150
    assert captured["jitter_ms"] == 300


def test_cli_scan_keyboard_interrupt_prints_real_newline(monkeypatch, capsys):
    from unforgotten.core.app import UnforgottenApp

    def fake_scan(self, usernames, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    code = main(["--no-color", "scan", "alice", "--no-history", "--no-banner"])
    out = capsys.readouterr().out
    assert code == 130
    assert "\\nInterrupted." not in out
    assert "Interrupted." in out


def test_cli_scan_include_nsfw_defers_to_config_when_omitted(monkeypatch, capsys):
    from unforgotten.core.app import UnforgottenApp
    from unforgotten.core.models import Investigation, UsernameScan

    captured: dict[str, object] = {}

    def fake_scan(self, usernames, **kwargs):
        captured.update(kwargs)
        inv = Investigation(
            id="inv_nsfw", usernames=usernames, started_at="2026-01-01T00:00:00+00:00"
        )
        inv.scans.append(UsernameScan(username=usernames[0], results=[]))
        return inv, {"total_found": 0, "total_checks": 0, "status_counts": {}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    code = main(["--no-color", "scan", "alice", "--json", "--no-history", "--no-banner"])
    _ = capsys.readouterr().out
    assert code == 0
    assert captured["include_nsfw"] is None

    code = main(
        [
            "--no-color",
            "scan",
            "alice",
            "--include-nsfw",
            "--json",
            "--no-history",
            "--no-banner",
        ]
    )
    _ = capsys.readouterr().out
    assert code == 0
    assert captured["include_nsfw"] is True


def test_cli_history_diff_table_and_json(monkeypatch, tmp_path, capsys):
    import json

    import unforgotten.core.app as app_module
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

    history = HistoryStore(tmp_path / "history.db")
    for inv_id, status in (("inv-old", MatchStatus.FOUND), ("inv-new", MatchStatus.NOT_FOUND)):
        inv = Investigation(
            id=inv_id,
            usernames=["alice"],
            started_at="2026-01-01T00:00:00+00:00",
        )
        inv.scans.append(
            UsernameScan(
                username="alice",
                results=[
                    ScanResult(
                        username="alice",
                        provider_id="github",
                        provider_name="GitHub",
                        category="development",
                        site_url="https://github.com",
                        profile_url="https://github.com/alice",
                        status=status,
                        confidence=Confidence.HIGH,
                        reason="test",
                        evidence="",
                        method=QueryMethod.STATUS_CODE,
                        http_status=200,
                        elapsed_ms=1,
                        checked_at="2026-01-01T00:00:00+00:00",
                    )
                ],
            )
        )
        history.save(inv)

    monkeypatch.setattr(app_module, "HistoryStore", lambda: history)
    monkeypatch.setattr(app_module, "CacheStore", lambda: CacheStore(tmp_path / "cache.db"))
    monkeypatch.setattr(app_module, "GraphStore", lambda: GraphStore(tmp_path / "graph.db"))

    code = main(["--no-color", "history", "diff", "inv-old", "inv-new"])
    out = capsys.readouterr().out
    assert code == 0
    assert "History diff" in out
    assert "changed" in out
    assert "Changed: 1" in out

    code = main(["--no-color", "history", "diff", "inv-old", "inv-new", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["changed"][0]["old_status"] == "found"
    assert payload["changed"][0]["new_status"] == "not_found"

    code = main(["--no-color", "history", "diff", "inv-old", "nope"])
    assert code == 2
