from __future__ import annotations

import logging
from pathlib import Path

from unforgotten.config.paths import get_paths


def configure_logging(*, verbose: bool = False, log_file: Path | None = None) -> logging.Logger:
    """Configure application logging.

    Logging is intentionally quiet by default; verbose mode enables debug output.
    """
    logger = logging.getLogger("unforgotten")
    logger.handlers.clear()
    logger.propagate = False
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)

    level = logging.DEBUG if verbose else logging.WARNING
    formatter = logging.Formatter(
        fmt="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    if log_file is None:
        paths = get_paths()
        paths.data_dir.mkdir(parents=True, exist_ok=True)
        log_file = paths.data_dir / "unforgotten.log"

    try:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
    except OSError:
        # Logging to file is best-effort; the CLI should still function.
        return logger

    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    return logger


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
