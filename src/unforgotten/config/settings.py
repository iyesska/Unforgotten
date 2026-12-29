from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from unforgotten.config.paths import get_paths
from unforgotten.core.errors import ConfigurationError
from unforgotten.version import __version__


@dataclass(slots=True)
class ScanDefaults:
    timeout: float = 10.0
    concurrency: int = 64
    retries: int = 1
    verify_tls: bool = True
    follow_redirects: bool = True
    include_nsfw: bool = False
    max_platforms: int | None = None
    proxy: str | None = None
    user_agent: str = f"Unforgotten/{__version__} (+https://github.com/iyesska/Unforgotten)"
    stealth: bool = False
    delay_ms: int = 0
    jitter_ms: int = 0
    human_pacing: bool = False
    host_concurrency: int = 2
    host_block_limit: int = 0
    warmup_on_challenge: bool = True
    bypass_challenges: bool = False
    challenge_solver: str = "auto"
    challenge_solver_url: str | None = None
    challenge_timeout: float = 45.0


@dataclass(slots=True)
class OutputDefaults:
    color: bool = True
    show_progress: bool = True
    verbose: bool = False
    default_format: str = "table"
    animate: bool = False


@dataclass(slots=True)
class CacheDefaults:
    enabled: bool = True
    ttl_seconds: int = 900


@dataclass(slots=True)
class AppConfig:
    scan: ScanDefaults = field(default_factory=ScanDefaults)
    output: OutputDefaults = field(default_factory=OutputDefaults)
    cache: CacheDefaults = field(default_factory=CacheDefaults)
    favorite_platforms: list[str] = field(default_factory=list)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def default_config() -> AppConfig:
    return AppConfig()


def config_to_dict(config: AppConfig) -> dict[str, Any]:
    return asdict(config)


def load_config(path: Path | None = None) -> AppConfig:
    config_path = path or get_paths().config_file
    defaults = config_to_dict(default_config())
    if not config_path.exists():
        return default_config()

    try:
        raw = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigurationError(f"Could not read config file: {exc}") from exc

    if not raw.strip():
        return default_config()

    try:
        loaded = yaml.safe_load(raw) or {}
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML in config file: {exc}") from exc

    if not isinstance(loaded, dict):
        raise ConfigurationError("Config file must contain a YAML mapping.")

    merged = _deep_merge(defaults, loaded)
    try:
        return AppConfig(
            scan=ScanDefaults(**merged.get("scan", {})),
            output=OutputDefaults(**merged.get("output", {})),
            cache=CacheDefaults(**merged.get("cache", {})),
            favorite_platforms=list(merged.get("favorite_platforms", [])),
        )
    except TypeError as exc:
        raise ConfigurationError(f"Invalid config values: {exc}") from exc


def save_config(config: AppConfig, path: Path | None = None) -> Path:
    config_path = path or get_paths().config_file
    config_path.parent.mkdir(parents=True, exist_ok=True)
    payload = yaml.safe_dump(config_to_dict(config), sort_keys=False, allow_unicode=True)
    try:
        config_path.write_text(payload, encoding="utf-8")
    except OSError as exc:
        raise ConfigurationError(f"Could not write config file: {exc}") from exc
    return config_path


def ensure_config_exists(path: Path | None = None) -> Path:
    config_path = path or get_paths().config_file
    if not config_path.exists():
        save_config(default_config(), config_path)
    return config_path
