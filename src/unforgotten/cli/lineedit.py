"""Small cross-platform line editor: placeholder, cursor keys and history.

Used by the interactive shell so the prompt can show a dim placeholder like a
modern TUI while still falling back to plain ``readline`` when stdin or stdout
is not a terminal (pipes, tests, CI).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from typing import TextIO

from rich.cells import cell_len

from unforgotten.cli.hero import enable_ansi

RESET = "\x1b[0m"
PROMPT_COLOR = "\x1b[1;38;2;94;234;212m"
PLACEHOLDER_COLOR = "\x1b[38;2;110;120;130m"

_NAMED_KEYS = {
    "ENTER",
    "BACKSPACE",
    "DELETE",
    "LEFT",
    "RIGHT",
    "UP",
    "DOWN",
    "HOME",
    "END",
    "CTRL_C",
    "CTRL_D",
    "CTRL_U",
    "CTRL_L",
    "TAB",
    "ESC",
    "OTHER",
}


def _is_tty(stream: TextIO) -> bool:
    if not hasattr(stream, "isatty"):
        return False
    try:
        return bool(stream.isatty())
    except Exception:  # noqa: BLE001
        return False


class LineEditorState:
    """Pure editing state, separated from terminal I/O so it can be unit tested."""

    def __init__(self, history: list[str] | None = None) -> None:
        self.history = history if history is not None else []
        self.buf: list[str] = []
        self.cursor = 0
        self.hist_index: int | None = None
        self.draft = ""

    @property
    def text(self) -> str:
        return "".join(self.buf)

    def reset(self) -> None:
        self.buf = []
        self.cursor = 0
        self.hist_index = None
        self.draft = ""

    def _edited(self) -> None:
        self.hist_index = None

    def insert(self, text: str) -> None:
        self.buf[self.cursor : self.cursor] = list(text)
        self.cursor += len(text)
        self._edited()

    def backspace(self) -> None:
        if self.cursor > 0:
            del self.buf[self.cursor - 1]
            self.cursor -= 1
            self._edited()

    def delete(self) -> None:
        if self.cursor < len(self.buf):
            del self.buf[self.cursor]
            self._edited()

    def left(self) -> None:
        self.cursor = max(0, self.cursor - 1)

    def right(self) -> None:
        self.cursor = min(len(self.buf), self.cursor + 1)

    def home(self) -> None:
        self.cursor = 0

    def end(self) -> None:
        self.cursor = len(self.buf)

    def kill_to_start(self) -> None:
        del self.buf[: self.cursor]
        self.cursor = 0
        self._edited()

    def history_up(self) -> None:
        if not self.history:
            return
        if self.hist_index is None:
            self.draft = self.text
            self.hist_index = len(self.history) - 1
        elif self.hist_index > 0:
            self.hist_index -= 1
        else:
            return
        self.buf = list(self.history[self.hist_index])
        self.cursor = len(self.buf)

    def history_down(self) -> None:
        if self.hist_index is None:
            return
        if self.hist_index < len(self.history) - 1:
            self.hist_index += 1
            self.buf = list(self.history[self.hist_index])
        else:
            self.hist_index = None
            self.buf = list(self.draft)
        self.cursor = len(self.buf)

    def apply(self, key: str) -> None:
        if key == "BACKSPACE":
            self.backspace()
        elif key == "DELETE":
            self.delete()
        elif key == "LEFT":
            self.left()
        elif key == "RIGHT":
            self.right()
        elif key == "HOME":
            self.home()
        elif key == "END":
            self.end()
        elif key == "UP":
            self.history_up()
        elif key == "DOWN":
            self.history_down()
        elif key == "CTRL_U":
            self.kill_to_start()
        elif key not in _NAMED_KEYS and key:
            self.insert(key)


def _paint(text: str, code: str, *, color: bool) -> str:
    return f"{code}{text}{RESET}" if color else text


class _Renderer:
    def __init__(self, prompt: str, placeholder: str, *, stream: TextIO, color: bool) -> None:
        self.prompt = prompt
        self.placeholder = placeholder
        self.stream = stream
        self.color = color

    def _prompt(self) -> str:
        return _paint(self.prompt, PROMPT_COLOR, color=self.color)

    def draw(self, state: LineEditorState) -> None:
        out = self.stream
        out.write("\r\x1b[2K")
        out.write(self._prompt())
        if not state.buf and self.placeholder:
            out.write(_paint(self.placeholder, PLACEHOLDER_COLOR, color=self.color))
        else:
            out.write(state.text)
        col = cell_len(self.prompt) + cell_len("".join(state.buf[: state.cursor])) + 1
        out.write(f"\x1b[{col}G")
        out.flush()

    def finish(self, state: LineEditorState) -> None:
        self.stream.write("\r\x1b[2K" + self._prompt() + state.text + "\n")
        self.stream.flush()

    def abort(self) -> None:
        self.stream.write("^C\n")
        self.stream.flush()

    def clear(self) -> None:
        self.stream.write("\x1b[2J\x1b[H")
        self.stream.flush()


def _run_editor(
    state: LineEditorState, renderer: _Renderer, reader: Callable[[], str | None]
) -> str | None:
    renderer.draw(state)
    while True:
        key = reader()
        if key is None:
            renderer.stream.write("\n")
            renderer.stream.flush()
            return None
        if key == "ENTER":
            result = state.text
            renderer.finish(state)
            return result
        if key == "CTRL_C":
            renderer.abort()
            raise KeyboardInterrupt
        if key == "CTRL_D":
            if not state.buf:
                renderer.stream.write("\n")
                renderer.stream.flush()
                return None
            continue
        if key == "CTRL_L":
            renderer.clear()
            renderer.draw(state)
            continue
        if key == "ESC" or key == "TAB":
            continue
        if key not in _NAMED_KEYS and not key.isprintable():
            continue
        state.apply(key)
        renderer.draw(state)


def _windows_reader() -> Callable[[], str | None]:
    import msvcrt

    arrows = {
        "H": "UP",
        "P": "DOWN",
        "K": "LEFT",
        "M": "RIGHT",
        "G": "HOME",
        "O": "END",
        "S": "DELETE",
    }

    def read_key() -> str | None:
        while True:
            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0"):
                return arrows.get(msvcrt.getwch(), "OTHER")
            if ch == "\r":
                return "ENTER"
            if ch == "\x03":
                return "CTRL_C"
            if ch == "\x04":
                return "CTRL_D"
            if ch in ("\x08", "\x7f"):
                return "BACKSPACE"
            if ch == "\x15":
                return "CTRL_U"
            if ch == "\x0c":
                return "CTRL_L"
            if ch == "\t":
                return "TAB"
            if ch == "\x1b":
                return "ESC"
            if ch == "\x1a":  # Ctrl+Z is not input on a shell prompt
                continue
            return ch

    return read_key


def _posix_reader(stdin: TextIO) -> tuple[Callable[[], str | None], Callable[[], None]]:
    import termios
    import tty

    fd = stdin.fileno()
    old_attrs = termios.tcgetattr(fd)
    tty.setcbreak(fd, termios.TCSADRAIN)

    def restore() -> None:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)

    def read_key() -> str | None:
        ch = stdin.read(1)
        if ch == "":
            return None
        if ch == "\x1b":
            nxt = stdin.read(1)
            if nxt == "":
                return "ESC"
            if nxt == "[":
                code = stdin.read(1)
                if code in ("A", "B", "C", "D", "H", "F"):
                    return {
                        "A": "UP",
                        "B": "DOWN",
                        "C": "RIGHT",
                        "D": "LEFT",
                        "H": "HOME",
                        "F": "END",
                    }[code]
                if code.isdigit():
                    tilde = stdin.read(1)
                    if code == "3" and tilde == "~":
                        return "DELETE"
                    if code == "1" and tilde == "~":
                        return "HOME"
                    if code == "4" and tilde == "~":
                        return "END"
                return "OTHER"
            if nxt == "O":
                code = stdin.read(1)
                return {"H": "HOME", "F": "END"}.get(code, "OTHER")
            return "ESC"
        if ch in ("\r", "\n"):
            return "ENTER"
        if ch == "\x03":
            return "CTRL_C"
        if ch == "\x04":
            return "CTRL_D"
        if ch in ("\x7f", "\x08"):
            return "BACKSPACE"
        if ch == "\x15":
            return "CTRL_U"
        if ch == "\x0c":
            return "CTRL_L"
        if ch == "\t":
            return "TAB"
        return ch

    return read_key, restore


def read_line(
    prompt: str = "> ",
    *,
    placeholder: str = "",
    history: list[str] | None = None,
    stdin: TextIO | None = None,
    stream: TextIO | None = None,
    color: bool = True,
) -> str | None:
    """Read one line. Returns None on EOF. Raises KeyboardInterrupt on Ctrl+C."""
    stdin = stdin or sys.stdin
    stream = stream or sys.stdout
    if not (_is_tty(stdin) and _is_tty(stream)) or os.environ.get("TERM", "").lower() == "dumb":
        stream.write(prompt)
        stream.flush()
        raw = stdin.readline()
        if raw == "":
            return None
        return raw.rstrip("\r\n")

    enable_ansi()
    state = LineEditorState(history=history)
    renderer = _Renderer(prompt, placeholder, stream=stream, color=color)

    if os.name == "nt":
        return _run_editor(state, renderer, _windows_reader())

    reader, restore = _posix_reader(stdin)
    try:
        return _run_editor(state, renderer, reader)
    finally:
        restore()
