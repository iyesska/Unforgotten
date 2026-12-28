from __future__ import annotations

import io

from rich.console import Console

from unforgotten.cli import hero
from unforgotten.cli.app import main
from unforgotten.cli.lineedit import (
    LineEditorState,
    _Renderer,
    _run_editor,
    read_line,
)
from unforgotten.cli.shell import GOODBYE, UnforgottenShell
from unforgotten.config.settings import AppConfig
from unforgotten.core.app import UnforgottenApp


class _FakeTTY(io.StringIO):
    def isatty(self) -> bool:
        return True


def _console(buffer: io.StringIO, *, width: int = 100) -> Console:
    return Console(file=buffer, no_color=True, force_terminal=False, width=width)


def _shell(
    *,
    stdout: io.StringIO | None = None,
    stealth: bool = False,
    ghost: bool = False,
    cli_main=None,
) -> tuple[UnforgottenShell, io.StringIO, list[str | None]]:
    buffer = stdout or io.StringIO()
    lines: list[str | None] = []
    shell = UnforgottenShell(
        UnforgottenApp(config=AppConfig()),
        _console(buffer),
        no_color=True,
        animate=False,
        stealth=stealth,
        ghost=ghost,
        read_line_fn=lambda _placeholder: lines.pop(0) if lines else None,
        cli_main=cli_main,
    )
    return shell, buffer, lines


def test_hero_static_layout_contains_branding():
    lines = hero.render_hero_lines(columns=80, rows=24, color=False, unicode_ok=True)
    text = "\n".join(lines)
    assert hero.WORDMARK in text
    assert "What can I do for you?" in text
    assert "/ commands" in text
    assert "U N F O R G O T T E N" in text
    # Emblem renders real shading, not a blank box.
    shading = set(hero.RAMP[1:])
    assert sum(1 for ch in text if ch in shading) > 100
    assert all(len(line) <= 80 for line in lines)
    assert len(lines) == hero.eye_dimensions(80, 24)[1] + 8


def test_eye_brightness_moves_over_time():
    early = hero.render_eye_frame(0.05, width=40, height=10)
    settled = hero.render_eye_frame(hero.SETTLED_T, width=40, height=10)
    assert early != settled
    assert any(ch in settled_line for settled_line in settled for ch in "#%@")
    assert hero.render_eye_frame(hero.SETTLED_T, width=40, height=10) == settled


def test_play_hero_non_tty_is_plain_text():
    stream = io.StringIO()
    hero.play_hero(stream=stream, animate=True, columns=80, rows=24)
    output = stream.getvalue()
    assert "What can I do for you?" in output
    assert "\x1b[" not in output


def test_play_hero_animated_tty_draws_and_restores_cursor(monkeypatch):
    monkeypatch.setenv("TERM", "xterm-256color")
    stream = _FakeTTY()
    hero.play_hero(
        stream=stream,
        no_color=True,
        animate=True,
        duration=0.1,
        fps=60,
        columns=80,
        rows=24,
    )
    output = stream.getvalue()
    assert output.startswith(hero.HIDE_CURSOR)
    assert hero.SHOW_CURSOR in output
    assert "\x1b[" in output
    assert "What can I do for you?" in output
    assert output.rstrip().endswith(
        hero._hero_tail_lines(columns=80, color=False, unicode_ok=True)[-1].strip()
    )


def test_hero_falls_back_to_ascii_on_legacy_encoding():
    class _AsciiTTY(io.StringIO):
        encoding = "ascii"

        def isatty(self) -> bool:
            return True

    stream = _AsciiTTY()
    hero.play_hero(stream=stream, no_color=True, animate=False, columns=80, rows=24)
    output = stream.getvalue()
    assert "What can I do for you?" in output
    assert "/ commands - @ usernames - ? help" in output
    output.encode("ascii")


def test_line_editor_state_editing_and_history():
    state = LineEditorState(history=["scan alice", "platforms list"])
    state.insert("scan bob")
    state.backspace()
    assert state.text == "scan bo"
    state.insert("b")
    assert state.text == "scan bob"
    state.home()
    state.delete()
    assert state.text == "can bob"
    state.end()
    state.left()
    state.insert("!")
    assert state.text == "can bo!b"
    state.history_up()
    assert state.text == "platforms list"
    state.history_up()
    assert state.text == "scan alice"
    state.history_down()
    assert state.text == "platforms list"
    state.history_down()
    assert state.text == "can bo!b"
    state.kill_to_start()
    assert state.text == ""


def test_line_editor_loop_edits_and_uses_history():
    stdout = io.StringIO()
    renderer = _Renderer("> ", "Ask for a change", stream=stdout, color=False)
    keys = iter(["a", "b", "LEFT", "X", "ENTER"])
    state = LineEditorState()
    assert _run_editor(state, renderer, lambda: next(keys)) == "aXb"
    assert "> " in stdout.getvalue()
    assert "Ask for a change" in stdout.getvalue()

    stdout = io.StringIO()
    renderer = _Renderer("> ", "Ask for a change", stream=stdout, color=False)
    keys = iter(["UP", "ENTER"])
    state = LineEditorState(history=["scan alice"])
    assert _run_editor(state, renderer, lambda: next(keys)) == "scan alice"

    stdout = io.StringIO()
    renderer = _Renderer("> ", "Ask for a change", stream=stdout, color=False)
    keys = iter(["CTRL_C"])
    state = LineEditorState()
    try:
        _run_editor(state, renderer, lambda: next(keys))
        raise AssertionError("expected KeyboardInterrupt")
    except KeyboardInterrupt:
        pass
    assert "^C" in stdout.getvalue()

    stdout = io.StringIO()
    renderer = _Renderer("> ", "Ask for a change", stream=stdout, color=False)
    keys = iter(["CTRL_D"])
    state = LineEditorState()
    assert _run_editor(state, renderer, lambda: next(keys)) is None


def test_read_line_plain_fallback_for_redirected_streams():
    stdin = io.StringIO("alice\nbob\n")
    stdout = io.StringIO()
    assert read_line("> ", stdin=stdin, stream=stdout) == "alice"
    assert read_line("> ", stdin=stdin, stream=stdout) == "bob"
    assert read_line("> ", stdin=stdin, stream=stdout) is None
    assert stdout.getvalue() == "> > > "


def test_shell_help_and_exit():
    shell, buffer, lines = _shell()
    lines.extend(["?", "/exit"])
    assert shell.run() == 0
    output = buffer.getvalue()
    assert "Commands" in output
    assert "/scan <args>" in output
    assert "/ghost [on|off]" in output
    assert GOODBYE in output
    assert shell.history == ["?", "/exit"]


def test_shell_slash_commands_dispatch_to_cli():
    calls: list[list[str]] = []

    def fake_cli(argv: list[str]) -> int:
        calls.append(argv)
        return 0

    shell, _buffer, _lines = _shell(cli_main=fake_cli)
    for line in (
        "/platforms github",
        "/platforms list --category gaming",
        "/platform leakcheck",
        "/history 5",
        "/graph",
        "/cache path",
        "/config",
        "/report export --output out.json",
        "platforms info",
        "alice",
    ):
        assert shell.handle_line(line) is True
    assert calls == [
        ["--no-color", "platforms", "search", "github"],
        ["--no-color", "platforms", "list", "--category", "gaming"],
        ["--no-color", "platforms", "info", "leakcheck"],
        ["--no-color", "history", "--limit", "5"],
        ["--no-color", "graph", "stats"],
        ["--no-color", "cache", "path"],
        ["--no-color", "config", "show"],
        ["--no-color", "report", "export", "--output", "out.json"],
        ["--no-color", "platforms", "info"],
        ["--no-color", "scan", "alice", "--no-banner"],
    ]


def test_shell_scan_inherits_session_modes_and_overrides():
    calls: list[list[str]] = []

    def fake_cli(argv: list[str]) -> int:
        calls.append(argv)
        return 0

    shell, buffer, _lines = _shell(cli_main=fake_cli, stealth=True)
    assert shell.handle_line("alice") is True
    assert shell.handle_line("@bob charlie --ghost") is True
    assert shell.handle_line("/scan dave --stealth --no-banner") is True
    assert shell.handle_line("/ghost on") is True
    assert shell.handle_line("erin") is True
    assert shell.handle_line("/stealth off") is True
    assert shell.handle_line("/ghost on") is True
    assert shell.handle_line("/ghost off") is True
    assert shell.handle_line("frank") is True
    assert calls == [
        ["--no-color", "scan", "alice", "--no-banner", "--stealth"],
        ["--no-color", "scan", "bob", "charlie", "--ghost", "--no-banner"],
        ["--no-color", "scan", "dave", "--stealth", "--no-banner"],
        ["--no-color", "scan", "erin", "--no-banner", "--ghost"],
        ["--no-color", "scan", "frank", "--no-banner"],
    ]
    output = buffer.getvalue()
    assert "stealth: on   ghost: on" in output
    assert "stealth: off   ghost: off" in output


def test_shell_bypass_toggle_and_ghost_interaction():
    calls: list[list[str]] = []

    def fake_cli(argv: list[str]) -> int:
        calls.append(argv)
        return 0

    shell, buffer, _lines = _shell(cli_main=fake_cli)
    assert shell.handle_line("/bypass on") is True
    assert shell.handle_line("alice") is True
    assert shell.handle_line("/ghost on") is True
    assert shell.handle_line("bob") is True
    assert shell.handle_line("/bypass off") is True
    assert shell.handle_line("carol") is True
    assert shell.handle_line("/ghost off") is True
    assert shell.handle_line("dave") is True
    assert calls == [
        ["--no-color", "scan", "alice", "--no-banner", "--bypass-challenges"],
        ["--no-color", "scan", "bob", "--no-banner", "--ghost"],
        ["--no-color", "scan", "carol", "--no-banner", "--ghost", "--no-bypass-challenges"],
        ["--no-color", "scan", "dave", "--no-banner"],
    ]
    output = buffer.getvalue()
    assert "bypass: on" in output
    assert "bypass: off" in output
    assert "stealth: on   ghost: on   bypass: on" in output


def test_shell_reports_cli_usage_errors_without_dying():
    def fake_cli(argv: list[str]) -> int:
        raise SystemExit(2)

    shell, buffer, _lines = _shell(cli_main=fake_cli)
    assert shell.handle_line("/platforms") is True
    assert shell.handle_line("/unknown") is True
    assert shell.handle_line("/scan") is True
    output = buffer.getvalue()
    assert "Invalid arguments" in output
    assert "Unknown command: /unknown" in output
    assert "Usage:" in output


def test_shell_run_handles_eof_and_blank_lines():
    shell, buffer, lines = _shell()
    lines.extend(["", "   "])
    assert shell.run() == 0
    output = buffer.getvalue()
    assert "What can I do for you?" in output
    assert GOODBYE in output
    assert shell.history == []


def test_cli_intro_static(capsys):
    code = main(["--no-color", "intro", "--no-animate"])
    out = capsys.readouterr().out
    assert code == 0
    assert "What can I do for you?" in out
    assert "U N F O R G O T T E N" in out


def test_cli_no_args_non_tty_prints_help(capsys):
    code = main(["--no-color"])
    out = capsys.readouterr().out
    assert code == 0
    assert "usage: unforgotten" in out.lower()
    assert "shell" in out


def test_cli_shell_subcommand_delegates(monkeypatch):
    seen: dict[str, object] = {}

    def fake_run(self):
        seen["stealth"] = self.stealth
        seen["ghost"] = self.ghost
        return 0

    monkeypatch.setattr(UnforgottenShell, "run", fake_run)
    code = main(["--no-color", "shell", "--no-animate", "--ghost"])
    assert code == 0
    assert seen == {"stealth": True, "ghost": True}


def test_cli_scan_accepts_stealth_flags(monkeypatch, capsys):
    from unforgotten.core.models import Investigation, UsernameScan

    captured: dict[str, object] = {}

    def fake_scan(self, usernames, **kwargs):
        captured.update(kwargs)
        inv = Investigation(
            id="inv_ghost", usernames=usernames, started_at="2026-01-01T00:00:00+00:00"
        )
        inv.scans.append(UsernameScan(username=usernames[0], results=[]))
        return inv, {"total_found": 0, "total_checks": 0, "status_counts": {}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    code = main(
        [
            "--no-color",
            "scan",
            "alice",
            "--ghost",
            "--host-concurrency",
            "1",
            "--host-block-limit",
            "4",
            "--human-pacing",
            "--no-banner",
            "--no-progress",
            "--no-history",
        ]
    )
    _ = capsys.readouterr().out
    assert code == 0
    assert captured["ghost"] is True
    assert captured["host_concurrency"] == 1
    assert captured["host_block_limit"] == 4
    assert captured["human_pacing"] is True


def test_cli_scan_accepts_challenge_bypass_flags(monkeypatch, capsys):
    from unforgotten.core.models import Investigation, UsernameScan

    captured: dict[str, object] = {}

    def fake_scan(self, usernames, **kwargs):
        captured.update(kwargs)
        inv = Investigation(
            id="inv_bypass", usernames=usernames, started_at="2026-01-01T00:00:00+00:00"
        )
        inv.scans.append(UsernameScan(username=usernames[0], results=[]))
        return inv, {"total_found": 0, "total_checks": 0, "status_counts": {}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    base = [
        "--no-color",
        "scan",
        "alice",
        "--no-banner",
        "--no-progress",
        "--no-history",
    ]
    code = main(
        [
            *base,
            "--bypass-challenges",
            "--challenge-solver",
            "flaresolverr",
            "--challenge-solver-url",
            "http://127.0.0.1:8191",
            "--challenge-timeout",
            "12",
        ]
    )
    capsys.readouterr()
    assert code == 0
    assert captured["bypass_challenges"] is True
    assert captured["challenge_solver"] == "flaresolverr"
    assert captured["challenge_solver_url"] == "http://127.0.0.1:8191"
    assert captured["challenge_timeout"] == 12.0

    code = main([*base, "--ghost", "--no-bypass-challenges"])
    capsys.readouterr()
    assert code == 0
    assert captured["ghost"] is True
    assert captured["bypass_challenges"] is False
    assert captured["challenge_solver"] is None
