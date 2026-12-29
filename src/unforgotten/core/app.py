from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from unforgotten.config.settings import AppConfig, load_config
from unforgotten.core.errors import ValidationError
from unforgotten.core.graph_projection import GraphProjection
from unforgotten.core.models import Investigation, ScanResult, UsernameScan
from unforgotten.core.selection import select_providers
from unforgotten.engine.scanner import ScanOptions, SearchEngine
from unforgotten.intelligence.analysis import filter_results, rank_results, summarize_investigation
from unforgotten.providers.registry import ProviderRegistry
from unforgotten.storage.cache import CacheStore
from unforgotten.storage.graph import GraphStore
from unforgotten.storage.history import HistoryStore
from unforgotten.storage.watchlist import WatchStore

ProgressCallback = Callable[[int, int, ScanResult], None]


class UnforgottenApp:
    """Application coordinator used by the CLI."""

    def __init__(
        self,
        config: AppConfig | None = None,
        *,
        history: HistoryStore | None = None,
        cache: CacheStore | None = None,
        graph: GraphStore | None = None,
        watchlist: WatchStore | None = None,
    ) -> None:
        self.config = config or load_config()
        self.registry = ProviderRegistry()
        self.history = history or HistoryStore()
        self.cache = cache or CacheStore()
        self.graph = graph or GraphStore()
        self.watchlist = watchlist or WatchStore()
        self.graph_projection = GraphProjection(store=self.graph)
        self.last_investigation: Investigation | None = None

    def list_platforms(
        self,
        *,
        category: str | None = None,
        include_nsfw: bool = False,
        search: str | None = None,
    ):
        return self.registry.list(category=category, include_nsfw=include_nsfw, search=search)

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
        stealth: bool | None = None,
        delay_ms: int | None = None,
        jitter_ms: int | None = None,
        ghost: bool | None = None,
        human_pacing: bool | None = None,
        host_concurrency: int | None = None,
        host_block_limit: int | None = None,
        bypass_challenges: bool | None = None,
        challenge_solver: str | None = None,
        challenge_solver_url: str | None = None,
        challenge_timeout: float | None = None,
        max_platforms: int | None = None,
        no_cache: bool = False,
        save_history: bool = True,
        case_id: str | None = None,
        only_found: bool = False,
        status: str | None = None,
        min_confidence: str | None = None,
        progress_callback: ProgressCallback | None = None,
        enrich: bool = False,
        enrich_limit: int = 3,
        enrich_connectors: list[str] | None = None,
    ) -> tuple[Investigation, dict[str, object]]:
        options = ScanOptions.from_defaults(self.config.scan)
        if timeout is not None:
            options.timeout = timeout
        if concurrency is not None:
            options.concurrency = max(1, int(concurrency))
        if retries is not None:
            options.retries = retries
        if include_nsfw is not None:
            options.include_nsfw = include_nsfw
        if proxy is not None:
            options.proxy = proxy
        if user_agent is not None:
            options.user_agent = user_agent
        explicit_stealth = stealth is True
        if stealth is not None:
            options.stealth = stealth
        if delay_ms is not None:
            options.delay_ms = max(0, delay_ms)
        jitter_explicit = jitter_ms is not None
        if jitter_ms is not None:
            options.jitter_ms = max(0, jitter_ms)
        if human_pacing is not None:
            options.human_pacing = human_pacing
        if host_concurrency is not None:
            options.host_concurrency = max(1, host_concurrency)
        if host_block_limit is not None:
            options.host_block_limit = max(0, host_block_limit)
        if bypass_challenges is not None:
            options.bypass_challenges = bypass_challenges
        if challenge_solver is not None:
            options.challenge_solver = challenge_solver
        if challenge_solver_url is not None:
            options.challenge_solver_url = challenge_solver_url
        if challenge_timeout is not None:
            options.challenge_timeout = max(1.0, float(challenge_timeout))
        ghost_mode = ghost is True
        if ghost_mode:
            # Ghost preset: every evasion knob on at once. Individual flags still
            # win when given explicitly alongside --ghost.
            options.stealth = True
            options.human_pacing = True if human_pacing is None else options.human_pacing
            options.host_concurrency = 1 if host_concurrency is None else options.host_concurrency
            if host_block_limit is None and options.host_block_limit <= 0:
                options.host_block_limit = 3
            if bypass_challenges is None:
                options.bypass_challenges = True
            if not jitter_explicit and delay_ms is None and options.jitter_ms == 0:
                options.jitter_ms = 400
        elif explicit_stealth and options.jitter_ms == 0 and delay_ms is None:
            # CLI --stealth with no explicit pacing gets a sane default jitter.
            options.jitter_ms = 250
        options.use_cache = self.config.cache.enabled and not no_cache
        options.cache_ttl_seconds = self.config.cache.ttl_seconds

        providers = select_providers(
            self.registry,
            platforms=platforms,
            categories=categories,
            exclude_platforms=exclude_platforms,
            exclude_categories=exclude_categories,
            include_nsfw=options.include_nsfw,
            max_platforms=max_platforms
            if max_platforms is not None
            else self.config.scan.max_platforms,
            favorites=self.config.favorite_platforms,
        )
        if not providers:
            raise ValidationError("No platforms matched the selected filters.")

        clean_case_id = (case_id or "").strip() or None
        if clean_case_id and self.graph.get_case(clean_case_id) is None:
            raise ValidationError(f"Unknown case id: {clean_case_id}")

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
                "human_pacing": options.human_pacing,
                "host_concurrency": options.host_concurrency,
                "host_block_limit": options.host_block_limit,
                "bypass_challenges": options.bypass_challenges,
                "challenge_solver": options.challenge_solver,
                "ghost": ghost_mode,
                "provider_count": len(providers),
                "case_id": clean_case_id,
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

        try:
            self.graph_projection.project_investigation(investigation)
        except Exception:
            # Graph projection is additive; scan result remains the source of truth.
            pass
        if enrich:
            from unforgotten.intelligence.enrichment import enrich_investigation

            try:
                investigation.options["enrichment"] = enrich_investigation(
                    self,
                    investigation,
                    limit=max(0, enrich_limit),
                    connectors=enrich_connectors,
                )
            except Exception:
                # Enrichment is supplementary; never fail the scan because of it.
                investigation.options["enrichment"] = []
        if save_history:
            self.history.save(investigation)
        summary = summarize_investigation(investigation)
        self.last_investigation = investigation
        return investigation, summary

    def audit_platforms(
        self,
        username: str,
        *,
        platforms: list[str] | None = None,
        categories: list[str] | None = None,
        include_nsfw: bool = False,
        limit: int = 0,
        timeout: float = 15.0,
        concurrency: int = 32,
        retries: int = 0,
    ) -> list[ScanResult]:
        """Probe selected providers with a nonexistent username.

        A healthy catalog row returns ``not_found``. A ``found`` outcome for a
        name that cannot exist flags a false-positive rule; ``error`` flags a
        broken request. Results are intentionally not saved to history or cache.
        """
        options = ScanOptions.from_defaults(self.config.scan)
        options.timeout = max(1.0, float(timeout))
        options.concurrency = max(1, int(concurrency))
        options.retries = max(0, int(retries))
        options.include_nsfw = include_nsfw
        options.use_cache = False
        options.delay_ms = 0
        options.jitter_ms = 0
        options.stealth = False
        options.human_pacing = False
        options.host_concurrency = max(4, options.concurrency)
        options.host_block_limit = 0
        options.bypass_challenges = False
        providers = select_providers(
            self.registry,
            platforms=platforms,
            categories=categories,
            include_nsfw=include_nsfw,
            max_platforms=limit if limit and limit > 0 else None,
        )
        if not providers:
            raise ValidationError("No platforms matched the selected filters.")
        engine = SearchEngine(options=options)
        return asyncio.run(engine.scan([username], providers))
