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
