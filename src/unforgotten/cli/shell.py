"""Interactive prompt for Unforgotten: hero screen, slash commands, line editing.

Runs when `unforgotten` is invoked with no subcommand on a TTY or through
`unforgotten shell`. Session toggles (/stealth, /ghost, /bypass) are applied to
every scan started from the prompt unless the scan line overrides them.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from unforgotten.cli.hero import LiveEye, enable_ansi, play_hero
from unforgotten.cli.lineedit import read_line
from unforgotten.core.app import UnforgottenApp
from unforgotten.core.models import Investigation
from unforgotten.export.engine import ExportEngine

PLACEHOLDER = "put the username here."
PROMPT = "> "
GOODBYE = "Leaving the shell. Results stay in history."
SAVE_QUESTION = "Save results to a file? [y/N]"

_EXPORT_FORMATS = ("json", "csv", "txt", "html", "md")


def _default_export_path(investigation: Investigation) -> str:
    raw = investigation.usernames[0] if investigation.usernames else "scan"
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("_") or "scan"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"unforgotten-{safe}-{stamp}.json"


def _export_format_for(path: str, default_format: str | None) -> str:
    suffix = Path(path).suffix.lower().lstrip(".")
    if suffix == "markdown":
        return "md"
    if suffix in _EXPORT_FORMATS:
        return suffix
    default = (default_format or "json").strip().lower()
    if default == "markdown":
        return "md"
    if default in _EXPORT_FORMATS:
        return default
    return "json"


HELP_ROWS: tuple[tuple[str, str], ...] = (
    ("<username> ...", "Scan usernames directly (or @username)"),
    ("/scan <args>", "Scan with any scan flag: /scan alice --ghost --export out.json"),
    ("/stealth [on|off]", "Toggle stealth mode for scans in this session"),
    ("/ghost [on|off]", "Toggle ghost preset (stealth, pacing, quarantine, challenge bypass)"),
    ("/bypass [on|off]", "Toggle anti-bot challenge solving for scans in this session"),
    ("/platforms [query]", "List platforms, or search with a query"),
    ("/platform <id>", "Show one platform"),
    ("/history [limit]", "Show investigation history"),
    ("/graph [args]", "Graph commands (default: /graph stats)"),
    ("/config", "Show effective configuration"),
    ("/cache [stats|path|clear]", "Cache commands (default: stats)"),
    ("/report <args>", "Report export/pack/verify commands"),
    ("/watch [args]", "Watchlist: add, list, show, remove, run, schedule (default: list)"),
    ("/intro", "Replay the animated hero screen"),
    ("/clear", "Clear the screen and redraw the hero"),
    ("/help, ?", "Show this help"),
    ("/exit, /quit", "Leave the shell"),
)

_CLI_SUBCOMMANDS = {"platforms", "history", "graph", "config", "cache", "report", "watch"}


class UnforgottenShell:
    """Line-oriented interactive prompt over the existing CLI handlers."""

    def __init__(
        self,
        app: UnforgottenApp,
        console: Console,
        *,
        no_color: bool = False,
        animate: bool = True,
        stealth: bool = False,
        ghost: bool = False,
        bypass: bool = False,
        read_line_fn: Callable[[str], str | None] | None = None,
        cli_main: Callable[[list[str]], int] | None = None,
    ) -> None:
        self.app = app
        self.console = console
        self.no_color = no_color
        self.animate = animate
        self.ghost = bool(ghost)
        self.stealth = bool(stealth or ghost)
        self.bypass = bool(bypass or ghost)
        self.history: list[str] = []
        self._read_line_fn = read_line_fn
        self._cli_main = cli_main
        self._hero_fresh = False

    # ------------------------------------------------------------------ output
    def _error(self, message: str) -> None:
        self.console.print(f"[bold red]Error:[/bold red] {escape(message)}")

    def _status(self) -> None:
        stealth = "on" if self.stealth else "off"
        ghost = "on" if self.ghost else "off"
        bypass = "on" if self.bypass else "off"
        self.console.print(
            f"[cyan]stealth:[/cyan] {stealth}   [cyan]ghost:[/cyan] {ghost}   "
            f"[cyan]bypass:[/cyan] {bypass}"
        )

    def print_help(self) -> None:
        table = Table.grid(padding=(0, 2))
        table.add_column(style="bold cyan", no_wrap=True)
        table.add_column()
        for command, description in HELP_ROWS:
            table.add_row(escape(command), escape(description))
        self.console.print()
        self.console.print("[bold]Commands[/bold]")
        self.console.print(table)
        self.console.print(
            "[dim]Type a username and press Enter to scan it. /exit or /quit leaves the shell.[/dim]"
        )
        self.console.print()

    def play_intro(self) -> None:
        play_hero(stream=self.console.file, no_color=self.no_color, animate=self.animate)
        self._hero_fresh = True

    def clear_screen(self) -> None:
        stream = self.console.file
        try:
            if stream.isatty():
                enable_ansi()
                stream.write("\x1b[2J\x1b[H")
                stream.flush()
        except Exception:  # noqa: BLE001 - non-tty stream just reprints below
            pass
        play_hero(stream=stream, no_color=self.no_color, animate=False)
        self._hero_fresh = True

    # ---------------------------------------------------------------- dispatch
    def _run_cli(self, argv: list[str]) -> int:
        cli_main = self._cli_main
        if cli_main is None:
            from unforgotten.cli.app import main as cli_main_module

            app = self.app

            def bound(args: list[str]) -> int:
                return int(cli_main_module(args, app=app) or 0)

            self._cli_main = bound
            cli_main = bound
        global_flags = ["--no-color"] if self.no_color else []
        try:
            return int(cli_main([*global_flags, *argv]) or 0)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
            if code not in (0, None):
                self._error("Invalid arguments. Run /help for usage.")
            return code
        except Exception as exc:  # noqa: BLE001 - the shell must survive command errors
            self._error(str(exc))
            return 1

    def _run_cli_command(self, argv: list[str]) -> bool:
        self._run_cli(argv)
        return True

    def _scan(self, tokens: list[str]) -> bool:
        names = [tok.lstrip("@") if tok.startswith("@") else tok for tok in tokens]
        if not names:
            self.console.print(
                "[yellow]Usage:[/yellow] /scan <username> [flags] — or type a username directly."
            )
            return True
        argv = ["scan", *names]
        if "--no-banner" not in names:
            argv.append("--no-banner")
        if "--ghost" not in names and "--stealth" not in names:
            if self.ghost:
                argv.append("--ghost")
            elif self.stealth:
                argv.append("--stealth")
        if "--bypass-challenges" not in names and "--no-bypass-challenges" not in names:
            if self.bypass and not self.ghost and "--ghost" not in names:
                argv.append("--bypass-challenges")
            elif not self.bypass and self.ghost and "--ghost" not in names:
                # Ghost includes challenge solving; an explicit /bypass off
                # still wins for session scans.
                argv.append("--no-bypass-challenges")
        self.app.last_investigation = None
        code = self._run_cli(argv)
        investigation = self.app.last_investigation
        if code in (0, 3) and investigation is not None:
            try:
                self._prompt_save(investigation)
            finally:
                self.clear_screen()
        return True

    def _prompt_save(self, investigation: Investigation) -> None:
        answer = self._ask(SAVE_QUESTION, placeholder="y / n")
        if answer is None or answer.strip().lower() not in ("y", "yes", "s", "si", "sí"):
            return
        default_path = _default_export_path(investigation)
        raw_path = self._ask(
            f"File path (Enter for {default_path})",
            placeholder=default_path,
        )
        if raw_path is None:
            return
        path = raw_path.strip() or default_path
        try:
            fmt = _export_format_for(path, self.app.config.output.default_format)
            out = ExportEngine().export(investigation, output=path, fmt=fmt)
        except Exception as exc:  # noqa: BLE001 - keep the shell alive on disk errors
            self._error(str(exc))
            return
        self.console.print(f"[green]Report exported:[/green] {escape(str(out))}")

    def _toggle_mode(self, name: str, rest: list[str]) -> None:
        if rest:
            word = rest[0].lower()
            if word in ("on", "1", "true", "enable"):
                value = True
            elif word in ("off", "0", "false", "disable"):
                value = False
            else:
                self._error(f"Usage: /{name} [on|off]")
                return
        else:
            value = not bool(getattr(self, name))
        setattr(self, name, value)
        if name == "ghost":
            # Ghost is the full preset: it owns stealth and bypass while it is
            # on, and turning it off returns to the plain session toggles.
            self.stealth = value
            self.bypass = value
        elif name == "stealth" and not value:
            self.ghost = False
        self._status()

    def _handle_slash(self, line: str) -> bool:
        import shlex

        try:
            tokens = shlex.split(line[1:])
        except ValueError as exc:
            self._error(str(exc))
            return True
        if not tokens:
            self._error("Empty command. Try /help.")
            return True
        cmd = tokens[0].lower()
        rest = tokens[1:]

        if cmd in ("exit", "quit", "q"):
            return False
        if cmd in ("help", "h", "?"):
            self.print_help()
        elif cmd == "clear":
            self.clear_screen()
        elif cmd == "intro":
            self.play_intro()
        elif cmd == "scan":
            return self._scan(rest)
        elif cmd == "stealth":
            self._toggle_mode("stealth", rest)
        elif cmd == "ghost":
            self._toggle_mode("ghost", rest)
        elif cmd in ("bypass", "bypass-challenges", "solver"):
            self._toggle_mode("bypass", rest)
        elif cmd == "platforms":
            if rest and rest[0].lower() in ("list", "search", "info", "categories"):
                return self._run_cli_command(["platforms", *rest])
            if rest:
                return self._run_cli_command(["platforms", "search", " ".join(rest)])
            return self._run_cli_command(["platforms", "list"])
        elif cmd == "platform":
            if not rest:
                self._error("Usage: /platform <id>")
            else:
                return self._run_cli_command(["platforms", "info", rest[0]])
        elif cmd == "history":
            if rest and rest[0].isdigit():
                return self._run_cli_command(["history", "--limit", rest[0], *rest[1:]])
            return self._run_cli_command(["history", *rest])
        elif cmd == "graph":
            return self._run_cli_command(["graph", *(rest or ["stats"])])
        elif cmd == "config":
            return self._run_cli_command(["config", "show"])
        elif cmd == "cache":
            return self._run_cli_command(["cache", *(rest or ["stats"])])
        elif cmd == "report":
            if not rest:
                self._error("Usage: /report export --output <file>")
            else:
                return self._run_cli_command(["report", *rest])
        elif cmd == "watch":
            return self._run_cli_command(["watch", *(rest or ["list"])])
        else:
            self._error(f"Unknown command: /{cmd}. Try /help.")
        return True

    def handle_line(self, line: str) -> bool:
        """Execute one input line. Returns False when the shell should exit."""
        import shlex

        line = line.strip()
        if not line:
            return True
        if line.startswith("/"):
            return self._handle_slash(line)
        if line.startswith("?"):
            self.print_help()
            return True
        try:
            tokens = shlex.split(line)
        except ValueError as exc:
            self._error(str(exc))
            return True
        if not tokens:
            return True
        if line.startswith("@"):
            names = [tok.lstrip("@") for tok in tokens if tok.lstrip("@")]
            return self._scan(names)
        head = tokens[0].lower()
        if head == "scan":
            return self._scan(tokens[1:])
        if head in _CLI_SUBCOMMANDS:
            return self._run_cli_command([head, *tokens[1:]])
        if head in ("help", "?"):
            self.print_help()
            return True
        if head in ("exit", "quit"):
            return False
        return self._scan(tokens)

    # -------------------------------------------------------------- input loop
    def _live_tick(self) -> Callable[[], None] | None:
        if not self.animate or not self._hero_fresh:
            return None
        return LiveEye(stream=self.console.file, no_color=self.no_color).tick

    def _read_input(self) -> str | None:
        on_tick = self._live_tick()
        if self._read_line_fn is not None:
            return self._read_line_fn(PLACEHOLDER)
        return read_line(
            PROMPT,
            placeholder=PLACEHOLDER,
            history=self.history,
            stream=self.console.file,
            color=not self.no_color,
            on_tick=on_tick,
            on_clear=self.clear_screen if on_tick is not None else None,
        )

    def _ask(self, question: str, *, placeholder: str = "") -> str | None:
        self.console.print(escape(question))
        if self._read_line_fn is not None:
            return self._read_line_fn(placeholder)
        return read_line(
            PROMPT,
            placeholder=placeholder,
            stream=self.console.file,
            color=not self.no_color,
        )

    def run(self) -> int:
        self.play_intro()
        while True:
            was_fresh = self._hero_fresh
            try:
                raw = self._read_input()
            except KeyboardInterrupt:
                self._hero_fresh = False
                self.console.print()
                if self.animate:
                    self.clear_screen()
                continue
            except EOFError:
                raw = None
            self._hero_fresh = False
            if raw is None:
                self.console.print(f"[dim]{GOODBYE}[/dim]")
                return 0
            line = raw.strip()
            if line:
                self.history.append(line)
            elif was_fresh and self.animate:
                self.clear_screen()
            try:
                keep_going = self.handle_line(line)
            except KeyboardInterrupt:
                self.console.print()
                keep_going = True
            except Exception as exc:  # noqa: BLE001 - shell survives command failures
                self._error(str(exc))
                keep_going = True
            if not keep_going:
                self.console.print(f"[dim]{GOODBYE}[/dim]")
                return 0
