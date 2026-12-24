from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from unforgotten.config.settings import AppConfig, load_config
from unforgotten.core.models import Investigation, ScanResult, UsernameScan
from unforgotten.engine.scanner import ScanOptions, SearchEngine
from unforgotten.intelligence.analysis import filter_results, rank_results, summarize_investigation
from unforgotten.providers.registry import ProviderRegistry
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.history import HistoryStore

ProgressCallback = Callable[[int, int, ScanResult], None]


class UnforgottenApp:
    """Application coordinator used by the CLI."""

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or load_config()
        self.registry = ProviderRegistry()
        self.history = HistoryStore()
        self.cache = CacheStore()

    def list_platforms(
        self,
        *,
        category: str | None = None,
        include_nsfw: bool = False,
        search: str | None = None,
    ):
        return self.registry.list(
            category=category, include_nsfw=include_nsfw, search=search
        )

    def scan(
        self,
        usernames: list[str],
        *,
        platforms: list[str] | None = None,
        categories: list[str] | None = None,
        exclude_platforms: list[str] | None = None,
        exclude_categories: list[str] | None = None,
        timeout: float | None = None,
        concurrency: int | None = None,
        retries: int | None = None,
        include_nsfw: bool | None = None,
        proxy: str | None = None,
        user_agent: str | None = None,
        stealth: bool = False,
        delay_ms: int | None = None,
        jitter_ms: int | None = None,
        max_platforms: int | None = None,
        no_cache: bool = False,
        save_history: bool = True,
        only_found: bool = False,
        status: str | None = None,
        min_confidence: str | None = None,
        progress_callback: ProgressCallback | None = None,
    ) -> tuple[Investigation, dict[str, object]]:
        options = ScanOptions.from_defaults(self.config.scan)
        if timeout is not None:
            options.timeout = timeout
        if concurrency is not None:
            options.concurrency = concurrency
        if retries is not None:
            options.retries = retries
        if include_nsfw is not None:
            options.include_nsfw = include_nsfw
        if proxy is not None:
            options.proxy = proxy
        if user_agent is not None:
            options.user_agent = user_agent
        options.stealth = stealth
        if delay_ms is not None:
            options.delay_ms = max(0, delay_ms)
        if jitter_ms is not None:
            options.jitter_ms = max(0, jitter_ms)
        elif stealth:
            options.jitter_ms = 250
        options.use_cache = self.config.cache.enabled and not no_cache
        options.cache_ttl_seconds = self.config.cache.ttl_seconds

        selected = self.registry.list(include_nsfw=options.include_nsfw)
        if platforms:
            wanted = {p.lower() for p in platforms}
            selected = [
                p
                for p in selected
                if p.metadata.id.lower() in wanted or p.metadata.name.lower() in wanted
            ]
        if categories:
            wanted_categories = {c.lower() for c in categories}
            selected = [p for p in selected if p.metadata.category.lower() in wanted_categories]
        if exclude_platforms:
            blocked = {p.lower() for p in exclude_platforms}
            selected = [
                p
                for p in selected
                if p.metadata.id.lower() not in blocked and p.metadata.name.lower() not in blocked
            ]
        if exclude_categories:
            blocked_categories = {c.lower() for c in exclude_categories}
            selected = [p for p in selected if p.metadata.category.lower() not in blocked_categories]
        limit = max_platforms if max_platforms is not None else self.config.scan.max_platforms
        if limit is not None and limit > 0:
            selected = selected[:limit]

        seen: set[str] = set()
        providers = []
        for provider in selected:
            pid = provider.metadata.id
            if pid in seen:
                continue
            seen.add(pid)
            providers.append(provider)

        if not providers:
            from unforgotten.core.errors import ValidationError

            raise ValidationError("No platforms matched the selected filters.")

        started = datetime.now(timezone.utc)
        investigation = Investigation(
            id=uuid.uuid4().hex[:12],
            usernames=list(usernames),
            started_at=started.isoformat(),
            requested_platforms=list(platforms or []),
            requested_categories=list(categories or []),
            options={
                "timeout": options.timeout,
                "concurrency": options.concurrency,
                "retries": options.retries,
                "include_nsfw": options.include_nsfw,
                "use_cache": options.use_cache,
                "stealth": options.stealth,
                "delay_ms": options.delay_ms,
                "jitter_ms": options.jitter_ms,
                "provider_count": len(providers),
            },
        )

        engine = SearchEngine(options=options, cache=self.cache)
        results = asyncio.run(
            engine.scan(usernames, providers, progress_callback=progress_callback)
        )

        by_user: dict[str, list[ScanResult]] = {name: [] for name in usernames}
        for result in results:
            by_user.setdefault(result.username, []).append(result)

        for username in usernames:
            user_results = by_user.get(username, [])
            filtered = filter_results(
                rank_results(user_results),
                status=status,
                found_only=only_found,
                min_confidence=min_confidence,
            )
            investigation.scans.append(UsernameScan(username=username, results=filtered))

        finished = datetime.now(timezone.utc)
        investigation.finished_at = finished.isoformat()
        investigation.duration_ms = int((finished - started).total_seconds() * 1000)

        if save_history:
            self.history.save(investigation)
        summary = summarize_investigation(investigation)
        return investigation, summary
