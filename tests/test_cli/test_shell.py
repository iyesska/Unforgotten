from __future__ import annotations

import io

from rich.console import Console

from unforgotten.cli import hero
from unforgotten.cli.app import main
from unforgotten.cli.lineedit import (
    NO_KEY,
    LineEditorState,
    _Renderer,
    _run_editor,
    read_line,
)
from unforgotten.cli.shell import GOODBYE, PLACEHOLDER, UnforgottenShell
from unforgotten.config.settings import AppConfig
from unforgotten.core.app import UnforgottenApp
from unforgotten.core.models import Investigation, UsernameScan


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
    assert "/exit" in text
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
    assert "/ commands - @ usernames - /exit - ? help" in output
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
    assert "/exit, /quit" in output
    assert "/exit or /quit leaves the shell" in output
    assert GOODBYE in output
    assert shell.history == ["?", "/exit"]


def test_shell_exit_and_quit_commands_stop_the_loop():
    for command in ("/exit", "/EXIT", "exit", "/quit", "quit", "/q"):
        shell, _buffer, _lines = _shell()
        assert shell.handle_line(command) is False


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


def _shell_investigation(username: str = "alice") -> Investigation:
    investigation = Investigation(
        id="inv_shell", usernames=[username], started_at="2026-01-01T00:00:00+00:00"
    )
    investigation.scans.append(UsernameScan(username=username, results=[]))
    return investigation


def test_live_eye_redraws_animated_frames_in_place(monkeypatch):
    monkeypatch.setenv("TERM", "xterm-256color")
    stream = _FakeTTY()
    values = iter([100.0, 100.0, 101.4])
    eye = hero.LiveEye(
        stream=stream,
        no_color=True,
        columns=80,
        rows=24,
        clock=lambda: next(values),
    )
    assert eye.tick() is True
    first = stream.getvalue()
    stream.seek(0)
    stream.truncate(0)
    assert eye.tick() is True
    second = stream.getvalue()
    assert first != second
    assert "\x1b[" in first
    assert "\x1b[2K" in first
    assert first.endswith("\r")

    plain = io.StringIO()
    assert hero.LiveEye(stream=plain, no_color=True).tick() is False


def test_line_editor_tick_runs_while_idle():
    stdout = io.StringIO()
    renderer = _Renderer("> ", "put the username here.", stream=stdout, color=False)
    keys = iter([NO_KEY, NO_KEY, "a", "ENTER"])
    ticks: list[int] = []
    state = LineEditorState()
    result = _run_editor(state, renderer, lambda: next(keys), on_tick=lambda: ticks.append(1))
    assert result == "a"
    assert len(ticks) == 2
    output = stdout.getvalue()
    assert hero.HIDE_CURSOR in output
    assert hero.SHOW_CURSOR in output
    assert "put the username here." in output


def test_shell_uses_username_placeholder_and_live_eye(monkeypatch):
    import unforgotten.cli.shell as shell_module

    monkeypatch.setenv("TERM", "xterm-256color")
    buffer = _FakeTTY()
    seen: dict[str, object] = {}

    def fake_read_line(
        prompt,
        *,
        placeholder,
        history,
        stream,
        color,
        on_tick=None,
        on_clear=None,
        tick_interval=0.08,
    ):
        seen["prompt"] = prompt
        seen["placeholder"] = placeholder
        seen["on_tick"] = on_tick
        if on_tick is not None:
            on_tick()
        return None

    monkeypatch.setattr(shell_module, "read_line", fake_read_line)
    shell = UnforgottenShell(
        UnforgottenApp(config=AppConfig()),
        _console(buffer),
        no_color=True,
        animate=False,
    )
    shell.animate = True
    shell._hero_fresh = True
    assert shell._read_input() is None
    assert PLACEHOLDER == "put the username here."
    assert seen["placeholder"] == "put the username here."
    assert seen["on_tick"] is not None
    assert "\x1b[2K" in buffer.getvalue()


def test_shell_scan_prompts_to_save_and_reloads_interface(tmp_path):
    investigation = _shell_investigation()
    buffer = _FakeTTY()
    prompts: list[str] = []
    calls: list[list[str]] = []
    lines: list[str | None] = ["alice", "y", str(tmp_path / "result.json"), None]

    def fake_read_line(placeholder: str) -> str | None:
        prompts.append(placeholder)
        return lines.pop(0) if lines else None

    def fake_cli(argv: list[str]) -> int:
        calls.append(argv)
        shell.app.last_investigation = investigation
        return 0

    shell = UnforgottenShell(
        UnforgottenApp(config=AppConfig()),
        _console(buffer),
        no_color=True,
        animate=False,
        read_line_fn=fake_read_line,
        cli_main=fake_cli,
    )
    assert shell.run() == 0
    output = buffer.getvalue()
    assert calls == [["--no-color", "scan", "alice", "--no-banner"]]
    assert "Save results to a file? [y/N]" in output
    assert "Report exported:" in output
    exported = tmp_path / "result.json"
    assert exported.exists()
    assert "investigation" in exported.read_text(encoding="utf-8")
    assert prompts[:2] == [PLACEHOLDER, "y / n"]
    assert prompts[2].startswith("unforgotten-alice-")
    assert prompts[2].endswith(".json")
    assert prompts[3] == PLACEHOLDER
    assert shell.history == ["alice"]
    assert "\x1b[2J\x1b[H" in output
    assert output.count("What can I do for you?") >= 2


def test_shell_scan_declines_save_and_reloads_interface():
    investigation = _shell_investigation()
    buffer = _FakeTTY()
    lines: list[str | None] = ["alice", "n", None]

    def fake_cli(_argv: list[str]) -> int:
        shell.app.last_investigation = investigation
        return 0

    shell = UnforgottenShell(
        UnforgottenApp(config=AppConfig()),
        _console(buffer),
        no_color=True,
        animate=False,
        read_line_fn=lambda _placeholder: lines.pop(0) if lines else None,
        cli_main=fake_cli,
    )
    assert shell.run() == 0
    output = buffer.getvalue()
    assert "Save results to a file? [y/N]" in output
    assert "Report exported:" not in output
    assert "\x1b[2J\x1b[H" in output
    assert output.count("What can I do for you?") >= 2


def test_shell_failed_scan_skips_save_prompt_and_reload():
    buffer = _FakeTTY()
    lines: list[str | None] = ["alice", None]

    def fake_cli(_argv: list[str]) -> int:
        return 2

    shell = UnforgottenShell(
        UnforgottenApp(config=AppConfig()),
        _console(buffer),
        no_color=True,
        animate=False,
        read_line_fn=lambda _placeholder: lines.pop(0) if lines else None,
        cli_main=fake_cli,
    )
    assert shell.run() == 0
    output = buffer.getvalue()
    assert "Save results to a file?" not in output
    assert "\x1b[2J\x1b[H" not in output
    assert output.count("What can I do for you?") == 1


def test_shell_default_cli_uses_shared_app_for_scan_results(monkeypatch, tmp_path):
    from unforgotten.storage.cache import CacheStore
    from unforgotten.storage.graph import GraphStore
    from unforgotten.storage.history import HistoryStore

    investigation = _shell_investigation()

    def fake_scan(self, usernames, **kwargs):
        assert usernames == ["alice"]
        assert kwargs["save_history"] is True
        return investigation, {"total_found": 0, "total_checks": 0, "status_counts": {}}

    monkeypatch.setattr(UnforgottenApp, "scan", fake_scan)
    app = UnforgottenApp(
        config=AppConfig(),
        history=HistoryStore(tmp_path / "history.db"),
        cache=CacheStore(tmp_path / "cache.db"),
        graph=GraphStore(tmp_path / "graph.db"),
    )
    buffer = _FakeTTY()
    lines: list[str | None] = ["alice", "n", None]
    shell = UnforgottenShell(
        app,
        _console(buffer),
        no_color=True,
        animate=False,
        read_line_fn=lambda _placeholder: lines.pop(0) if lines else None,
        cli_main=None,
    )
    assert shell.run() == 0
    assert shell.app.last_investigation is investigation
    assert "Save results to a file? [y/N]" in buffer.getvalue()
