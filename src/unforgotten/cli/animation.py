from __future__ import annotations

import random
import shutil
import sys
import time

# ASCII animation inspiration/credit:
# diquu/ascii-anim (https://github.com/diquu/ascii-anim) - terminal ASCII animations.
# The banner reveal below is an original minimal implementation for Unforgotten.

BANNER_LINES = [
    r" _   _        __                      _   _            ",
    r"| | | |_ __  / _| ___  _ __ __ _  ___ | |_| |_ ___ _ __ ",
    r"| | | | '_ \| |_ / _ \| '__/ _` |/ _ \| __| __/ _ \ '_ \ ",
    r"| |_| | | | |  _| (_) | | | (_| | (_) | |_| ||  __/ | | |",
    r" \___/|_| |_|_|  \___/|_|  \__, |\___/ \__|\__\___|_| |_|",
    r"                           |___/                        ",
]

GLYPHS = " .:-=+*#%@"


def _os_environ_term() -> str:
    import os

    return os.environ.get("TERM", "")


def _can_animate(*, no_color: bool) -> bool:
    if no_color:
        return False
    stream = sys.stdout
    if not hasattr(stream, "isatty") or not stream.isatty():
        return False
    if _os_environ_term() == "dumb":
        return False
    return True


def scramble_reveal(lines: list[str], *, duration: float = 0.45, steps: int = 9) -> None:
    """Reveal text with a light scramble effect. No-op on unsupported terminals."""
    width = shutil.get_terminal_size((80, 24)).columns
    final = [line[: max(0, width - 1)] for line in lines]
    rng = random.Random(7)
    delay = max(0.01, duration / max(1, steps))

    frames: list[list[str]] = []
    for step in range(steps):
        frame: list[str] = []
        threshold = (step + 1) / steps
        for line in final:
            chars: list[str] = []
            for idx, ch in enumerate(line):
                if ch == " ":
                    chars.append(" ")
                    continue
                if idx / max(1, len(line)) < threshold:
                    chars.append(ch)
                else:
                    chars.append(rng.choice(GLYPHS))
            frame.append("".join(chars))
        frames.append(frame)
    frames.append(final)

    total_lines = len(final)
    for i, frame in enumerate(frames):
        if i > 0:
            sys.stdout.write(f"\x1b[{total_lines}A")
        for line in frame:
            sys.stdout.write("\r" + line + "\x1b[K\n")
        sys.stdout.flush()
        if i < len(frames) - 1:
            time.sleep(delay)


def render_banner_lines(*, animate: bool = False, no_color: bool = False) -> list[str]:
    """Return banner lines; optionally play a short reveal animation."""
    if animate and _can_animate(no_color=no_color):
        try:
            scramble_reveal(BANNER_LINES)
            return []
        except Exception:
            return list(BANNER_LINES)
    return list(BANNER_LINES)
