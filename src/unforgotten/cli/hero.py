"""Animated hero screen used by the interactive shell and `unforgotten intro`.

Shading-ramp technique inspired by diquu/ascii-anim
(https://github.com/diquu/ascii-anim): each frame is drawn by computing a
per-cell luminance and mapping it through a character ramp, with no words
inside the animated block. The eye emblem, wordmark and layout are original
to Unforgotten and use only the standard library.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import sys
import time
from collections.abc import Callable
from typing import TextIO

RAMP = " .:-=+*#%@"
RESET = "\x1b[0m"
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"

WORDMARK = " ".join("UNFORGOTTEN")
TAGLINE = "What can I do for you?"
HINT = "/ commands · @ usernames · /exit · ? help"

# Time (seconds) of the settled frame: the eye is open, looking slightly right.
SETTLED_T = 2.4

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# Deep shadow -> body -> highlight -> glint. Read against a dark terminal.
_EYE_COLORS: tuple[tuple[int, int, int], ...] = (
    (10, 48, 42),
    (16, 120, 94),
    (52, 211, 153),
    (190, 250, 232),
)


def enable_ansi() -> None:
    """Turn on VT processing for legacy Windows consoles; harmless elsewhere."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:  # noqa: BLE001 - best effort only
        pass


def _is_tty(stream: TextIO) -> bool:
    if not hasattr(stream, "isatty"):
        return False
    try:
        if not stream.isatty():
            return False
    except Exception:  # noqa: BLE001
        return False
    return os.environ.get("TERM", "").lower() != "dumb"


def _supports_unicode(stream: TextIO) -> bool:
    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        "─·".encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def _lerp_color(t: float) -> tuple[int, int, int]:
    stops = _EYE_COLORS
    if t <= 0.0:
        return stops[0]
    if t >= 1.0:
        return stops[-1]
    pos = t * (len(stops) - 1)
    idx = int(pos)
    frac = pos - idx
    a, b = stops[idx], stops[idx + 1]
    return (
        int(round(a[0] + (b[0] - a[0]) * frac)),
        int(round(a[1] + (b[1] - a[1]) * frac)),
        int(round(a[2] + (b[2] - a[2]) * frac)),
    )


def _paint(ch: str, brightness: float, *, color: bool) -> str:
    if not color or ch == " ":
        return ch
    r, g, b = _lerp_color(brightness)
    return f"\x1b[38;2;{r};{g};{b}m{ch}{RESET}"


def _style(text: str, code: str, *, color: bool) -> str:
    return f"{code}{text}{RESET}" if color else text


def eye_brightness(u: float, v: float, t: float) -> float:
    """Return 0..1 luminance for one cell of the eye emblem at time ``t``.

    ``u`` and ``v`` are square physical units: ``v`` spans -1..1 across the
    rows, ``u`` spans -width/(2*height)..+width/(2*height) across the columns,
    which compensates for terminal cells being about twice as tall as wide.
    """
    half_w = 1.55
    if abs(u) >= half_w:
        return 0.0
    span = 1.0 - (u / half_w) ** 2
    if span <= 0.0:
        return 0.0
    # Aperture: snaps open quickly, then holds (eyelids part, the eye wakes).
    openness = 0.14 + 0.86 * (1.0 - math.exp(-max(0.0, t) * 2.8))
    top = 0.74 * (span**0.80) * openness
    bottom = -0.62 * (span**0.92) * openness
    if v > top or v < bottom:
        return 0.0
    edge = min(top - v, v - bottom)

    # Iris drifts side to side once the eye is open.
    look = min(1.0, max(0.0, (t - 0.25) / 1.4))
    ix = 0.38 * math.sin(t * 0.85) * look
    iy = 0.06 * math.sin(t * 1.35) * look
    dx, dy = u - ix, v - iy
    d = math.hypot(dx, dy)
    iris_r = 0.46

    if d <= iris_r:
        angle = math.atan2(dy, dx)
        fibre = 0.5 + 0.5 * math.sin(angle * 16.0 + math.sin(d * 26.0 - t * 2.4) * 1.3)
        ring = 0.5 + 0.5 * math.sin(d * 34.0 - t * 3.1)
        bright = 0.40 + 0.22 * fibre + 0.10 * ring
        if d > iris_r - 0.08:  # limbal ring: dark rim around the iris
            bright = 0.92
        if d < 0.17:  # pupil: almost black, slightly softer at the centre
            bright = 0.07 + 0.05 * (d / 0.17)
        glint = math.hypot(dx + 0.16, dy + 0.15)
        if glint < 0.085:
            bright = 1.0
        elif glint < 0.15:
            bright = max(bright, 0.78)
    else:
        falloff = max(0.0, 1.0 - abs(u) / half_w)
        bright = 0.19 + 0.28 * falloff + 0.05 * math.sin(u * 5.0 - t * 2.2)
        if d < iris_r + 0.14:  # soft shadow cast by the iris rim
            bright += 0.10 * (1.0 - (d - iris_r) / 0.14)

    if edge < 0.085:  # eyelid line: crisp glowing lid edges
        bright = max(bright, 0.86 + 0.08 * math.sin(u * 6.0 + t * 1.6))
    return max(0.0, min(1.0, bright))


def render_eye_frame(
    t: float, *, width: int = 44, height: int = 12, color: bool = False
) -> list[str]:
    """Render one shaded frame of the eye emblem as ``height`` text lines."""
    width = max(20, min(int(width), 64))
    height = max(7, min(int(height), 18))
    u_half = width / (2.0 * height)
    lines: list[str] = []
    for row in range(height):
        v = ((row + 0.5) / height) * 2.0 - 1.0
        cells: list[str] = []
        for col in range(width):
            u = (((col + 0.5) / width) * 2.0 - 1.0) * u_half
            brightness = eye_brightness(u, v, t)
            if brightness <= 0.04:
                cells.append(" ")
                continue
            idx = int(round(brightness * (len(RAMP) - 1)))
            ch = RAMP[max(1, min(len(RAMP) - 1, idx))]
            cells.append(_paint(ch, brightness, color=color))
        lines.append("".join(cells).rstrip())
    return lines


def terminal_metrics(columns: int | None = None, rows: int | None = None) -> tuple[int, int]:
    size = shutil.get_terminal_size((80, 24))
    width = columns if columns is not None else size.columns
    height = rows if rows is not None else size.lines
    return max(40, int(width)), max(16, int(height))


def eye_dimensions(columns: int, rows: int) -> tuple[int, int]:
    """Pick emblem size for the terminal; stays readable on short windows."""
    if columns >= 72:
        width = 52
    elif columns >= 60:
        width = 44
    else:
        width = max(28, columns - 12)
    height = max(9, min(14, int(round(width * 0.27))))
    if rows < 24:
        # Keep the hero (art + 8 tail lines) on screen so the live redraw
        # never scrolls the eye out from under the prompt.
        height = max(7, min(10, height, rows - 9))
    return width, height


def _center(text: str, columns: int) -> str:
    plain = _ANSI_RE.sub("", text)
    pad = max(0, (columns - len(plain)) // 2)
    return " " * pad + text


def _hero_tail_lines(*, columns: int, color: bool, unicode_ok: bool) -> list[str]:
    teal = "\x1b[1;38;2;94;234;212m"
    rule_color = "\x1b[38;2;70;80;90m"
    hint_color = "\x1b[38;2;120;130;140m"
    dot = "·" if unicode_ok else "-"
    rule_char = "─" if unicode_ok else "-"
    hint = HINT if dot == "·" else HINT.replace("·", "-")
    rule_width = max(20, min(columns - 8, 64))
    rule = rule_char * rule_width
    return [
        "",
        _center(_style(WORDMARK, teal, color=color), columns),
        "",
        _center(_style(TAGLINE, "\x1b[1;97m", color=color), columns),
        "",
        _center(_style(hint, hint_color, color=color), columns),
        "",
        _center(_style(rule, rule_color, color=color), columns),
    ]


def render_hero_lines(
    *,
    columns: int | None = None,
    rows: int | None = None,
    color: bool = False,
    t: float = SETTLED_T,
    unicode_ok: bool = True,
) -> list[str]:
    """Return the full static hero screen (emblem, wordmark, tagline, hint, rule)."""
    columns, rows = terminal_metrics(columns, rows)
    art_w, art_h = eye_dimensions(columns, rows)
    art = render_eye_frame(t, width=art_w, height=art_h, color=color)
    pad = " " * max(0, (columns - art_w) // 2)
    lines = [pad + line for line in art]
    lines.extend(_hero_tail_lines(columns=columns, color=color, unicode_ok=unicode_ok))
    return lines


def play_hero(
    *,
    stream: TextIO | None = None,
    no_color: bool = False,
    animate: bool = True,
    duration: float = 1.5,
    fps: int = 30,
    columns: int | None = None,
    rows: int | None = None,
) -> None:
    """Print the hero screen; plays the shaded eye opening when the stream is a TTY."""
    out = stream or sys.stdout
    columns, rows = terminal_metrics(columns, rows)
    tty = _is_tty(out)
    color = tty and not no_color
    unicode_ok = _supports_unicode(out)

    if tty and (animate or color):
        enable_ansi()
    if not (animate and tty):
        for line in render_hero_lines(
            columns=columns, rows=rows, color=color, unicode_ok=unicode_ok
        ):
            out.write(line + "\n")
        out.flush()
        return

    art_w, art_h = eye_dimensions(columns, rows)
    pad = " " * max(0, (columns - art_w) // 2)
    frame_delay = 1.0 / max(1, fps)
    frames = max(6, int(duration * fps))
    out.write(HIDE_CURSOR)
    try:
        for index in range(frames + 1):
            progress = index / frames
            eased = 1.0 - (1.0 - progress) ** 2  # fast open, gentle settle
            t = 0.05 + (SETTLED_T - 0.05) * eased
            art = [
                pad + line for line in render_eye_frame(t, width=art_w, height=art_h, color=color)
            ]
            if index > 0:
                out.write(f"\x1b[{art_h}A")
            for line in art:
                out.write("\r\x1b[2K" + line + "\n")
            out.flush()
            if index < frames:
                time.sleep(frame_delay)
    finally:
        out.write(SHOW_CURSOR)
        out.flush()

    for line in _hero_tail_lines(columns=columns, color=color, unicode_ok=unicode_ok):
        out.write(line + "\n")
    out.flush()


class LiveEye:
    """Continuously redraws the eye emblem in place above the active prompt.

    The caller must keep the cursor on the row right below the hero block
    (art + tail). ``tick`` moves up to the emblem, paints one time-based frame
    and returns the cursor to the prompt row so the line editor can repaint
    its input line.
    """

    def __init__(
        self,
        *,
        stream: TextIO,
        no_color: bool = False,
        columns: int | None = None,
        rows: int | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.stream = stream
        self.columns, self.rows = terminal_metrics(columns, rows)
        self.color = _is_tty(stream) and not no_color
        self.unicode_ok = _supports_unicode(stream)
        self.art_w, self.art_h = eye_dimensions(self.columns, self.rows)
        self._pad = " " * max(0, (self.columns - self.art_w) // 2)
        self._tail_count = len(
            _hero_tail_lines(columns=self.columns, color=self.color, unicode_ok=self.unicode_ok)
        )
        self._header_lines = self.art_h + self._tail_count
        self._clock = clock or time.monotonic
        self._started = float(self._clock())

    def tick(self) -> bool:
        """Paint the next eye frame; returns False for non-TTY streams."""
        if not _is_tty(self.stream):
            return False
        elapsed = max(0.0, float(self._clock()) - self._started)
        art = [
            self._pad + line
            for line in render_eye_frame(
                SETTLED_T + elapsed,
                width=self.art_w,
                height=self.art_h,
                color=self.color,
            )
        ]
        out = self.stream
        out.write(f"\x1b[{self._header_lines}A\r")
        for line in art:
            out.write("\x1b[2K" + line + "\n")
        out.write(f"\x1b[{self._header_lines - self.art_h}B\r")
        out.flush()
        return True
