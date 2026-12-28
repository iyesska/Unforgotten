from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_cache_dir, user_config_dir, user_data_dir

APP_NAME = "Unforgotten"
APP_SLUG = "unforgotten"


@dataclass(frozen=True, slots=True)
class AppPaths:
    """Resolved filesystem locations used by Unforgotten."""

    config_dir: Path
    data_dir: Path
    cache_dir: Path
    config_file: Path
    history_db: Path
    cache_db: Path
    graph_db: Path
    watchlist_db: Path
    reports_dir: Path

    def ensure(self) -> None:
        for path in (self.config_dir, self.data_dir, self.cache_dir, self.reports_dir):
            path.mkdir(parents=True, exist_ok=True)


def get_paths() -> AppPaths:
    config_dir = Path(user_config_dir(APP_NAME, appauthor=False))
    data_dir = Path(user_data_dir(APP_NAME, appauthor=False))
    cache_dir = Path(user_cache_dir(APP_NAME, appauthor=False))
    return AppPaths(
        config_dir=config_dir,
        data_dir=data_dir,
        cache_dir=cache_dir,
        config_file=config_dir / "config.yaml",
        history_db=data_dir / "history.db",
        cache_db=cache_dir / "cache.db",
        graph_db=data_dir / "graph.db",
        watchlist_db=data_dir / "watchlist.db",
        reports_dir=data_dir / "reports",
    )


def is_windows() -> bool:
    return sys.platform.startswith("win")


def is_macos() -> bool:
    return sys.platform == "darwin"


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def supports_color(no_color_flag: bool = False) -> bool:
    if no_color_flag:
        return False
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    stream = sys.stdout
    return hasattr(stream, "isatty") and stream.isatty()


def supports_unicode() -> bool:
    encoding = (getattr(sys.stdout, "encoding", None) or "").lower()
    return "utf" in encoding
