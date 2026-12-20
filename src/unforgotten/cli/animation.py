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
SPINNER = ["|", "/", "-", "\\"]


def _os_environ_term() -> str:
    import os

    return os.environ.get("TERM", "")


def supports_animation(*, no_color: bool = False) -> bool:
    if no_color:
        return False
    stream = sys.stdout
    if not hasattr(stream, "isatty") or not stream.isatty():
        return False
    if _os_environ_term().lower() == "dumb":
        return False
    return True


def _can_animate(*, no_color: bool) -> bool:
    return supports_animation(no_color=no_color)


def scramble_reveal(lines: list[str], *, duration: float = 0.55, steps: int = 12) -> None:
    """Reveal text with a light scramble effect."""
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
                progress = idx / max(1, len(line) - 1)
                if progress < threshold:
                    chars.append(ch)
                elif progress < threshold + 0.12:
                    chars.append(rng.choice(GLYPHS))
                else:
                    chars.append(" ")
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


def wipe_reveal(lines: list[str], *, duration: float = 0.45, no_color: bool = False) -> None:
    """Reveal banner with a left-to-right wipe."""
    width = shutil.get_terminal_size((80, 24)).columns
    final = [line[: max(0, width - 1)] for line in lines]
    max_len = max((len(line) for line in final), default=0)
    steps = max(10, min(max_len, 48))
    delay = max(0.01, duration / steps)
    total_lines = len(final)
    cyan = "" if no_color else "\x1b[36m"
    reset = "" if no_color else "\x1b[0m"

    for step in range(1, steps + 1):
        cutoff = int((step / steps) * max_len)
        if step > 1:
            sys.stdout.write(f"\x1b[{total_lines}A")
        for line in final:
            visible = line[:cutoff]
            cursor = "_" if cutoff < len(line) else ""
            sys.stdout.write("\r" + cyan + visible + cursor + reset + "\x1b[K\n")
        sys.stdout.flush()
        time.sleep(delay)

    sys.stdout.write(f"\x1b[{total_lines}A")
    for line in final:
        sys.stdout.write("\r" + cyan + line + reset + "\x1b[K\n")
    sys.stdout.flush()


def play_scan_intro(*, usernames: list[str], provider_count: int, no_color: bool = False) -> None:
    """Small animated intro shown before scanning (TTY only)."""
    if not supports_animation(no_color=no_color):
        return
    names = ", ".join(usernames[:3])
    if len(usernames) > 3:
        names += f" (+{len(usernames) - 3} more)"
    lines = [
        f"[>] targets   : {names}",
        f"[>] providers : {provider_count}",
        "[>] mode      : async public reconnaissance",
    ]
    for line in lines:
        out = ""
        step = max(1, len(line) // 28)
        for i in range(0, len(line), step):
            out = line[: i + step]
            sys.stdout.write("\r" + out + "\x1b[K")
            sys.stdout.flush()
            time.sleep(0.008)
        sys.stdout.write("\r" + line + "\x1b[K\n")
        sys.stdout.flush()
        time.sleep(0.03)

    msg = "[>] initializing"
    for i in range(10):
        frame = SPINNER[i % len(SPINNER)]
        sys.stdout.write("\r" + msg + " " + frame + "\x1b[K")
        sys.stdout.flush()
        time.sleep(0.04)
    sys.stdout.write("\r" + msg + " done\x1b[K\n\n")
    sys.stdout.flush()


def play_completion_pulse(*, found: int, total: int, no_color: bool = False) -> None:
    """Small completion pulse after scan (TTY only)."""
    if not supports_animation(no_color=no_color):
        return
    bar_width = 18
    for i in range(bar_width + 1):
        filled = "#" * i
        empty = "." * (bar_width - i)
        sys.stdout.write(f"\r[{'#' if i == bar_width else '='}{filled}{empty}] scan complete\x1b[K")
        sys.stdout.flush()
        time.sleep(0.012)
    sys.stdout.write(f"\r[+] scan complete  |  found={found}  checks={total}\x1b[K\n")
    sys.stdout.flush()
    time.sleep(0.05)


def render_banner_lines(*, animate: bool = False, no_color: bool = False) -> list[str]:
    """Return banner lines; optionally play a short reveal animation."""
    if animate and _can_animate(no_color=no_color):
        try:
            wipe_reveal(BANNER_LINES, no_color=no_color)
            return []
        except Exception:
            return list(BANNER_LINES)
    return list(BANNER_LINES)
