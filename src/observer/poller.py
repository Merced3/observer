"""Retry-safe poller and automation-harness scheduling integration."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from automation_harness import Harness, HarnessConfig, JobContext

from observer.adapters.base import (
    AdapterError,
    SourceConfig,
    SourceRegistry,
    TransientAdapterError,
)
from observer.config import ObserverConfig
from observer.models import ensure_utc
from observer.store import ObservationStore

logger = logging.getLogger("observer.poller")


@dataclass(frozen=True, slots=True)
class PollResult:
    """Summary of a single poll execution for one source."""

    source_id: str
    adapter: str
    ok: bool
    fetched: int
    created: int
    updated: int
    attempts: int
    polled_at: datetime
    error: str | None = None

    def to_state_dict(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "adapter": self.adapter,
            "ok": self.ok,
            "fetched": self.fetched,
            "created": self.created,
            "updated": self.updated,
            "attempts": self.attempts,
            "polled_at": self.polled_at.astimezone(UTC).isoformat(),
            "error": self.error,
        }


class ObservationPoller:
    """Polls configured sources through registered adapters into ObservationStore."""

    def __init__(
        self,
        store: ObservationStore,
        registry: SourceRegistry,
        sources: Sequence[SourceConfig],
        *,
        max_retries: int = 2,
        retry_backoff_s: float = 0.5,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        if retry_backoff_s < 0:
            raise ValueError("retry_backoff_s must be >= 0")
        self._store = store
        self._registry = registry
        self._sources = list(sources)
        self._max_retries = max_retries
        self._retry_backoff_s = retry_backoff_s
        self._sleep = sleep_fn

    @property
    def sources(self) -> tuple[SourceConfig, ...]:
        return tuple(self._sources)

    def _finalize(self, result: PollResult) -> PollResult:
        self._store.record_poll_health(
            source_id=result.source_id,
            adapter=result.adapter,
            ok=result.ok,
            polled_at=result.polled_at,
            fetched=result.fetched,
            created=result.created,
            updated=result.updated,
            error=result.error,
        )
        return result

    def poll_source(
        self,
        source: SourceConfig,
        *,
        now: datetime | None = None,
    ) -> PollResult:
        """Poll a single source with bounded retries on transient errors.

        Never raises adapter/network errors; returns a `PollResult` with
        `ok=False` and `error` populated so scheduled runs never crash or lose
        previously persisted state.
        """
        polled_at = ensure_utc(now) if now is not None else datetime.now(UTC)
        try:
            adapter = self._registry.resolve(source)
        except KeyError as exc:
            logger.error("Unknown adapter for source %s: %s", source.source_id, exc)
            return self._finalize(
                PollResult(
                    source_id=source.source_id,
                    adapter=source.adapter,
                    ok=False,
                    fetched=0,
                    created=0,
                    updated=0,
                    attempts=1,
                    polled_at=polled_at,
                    error=str(exc),
                )
            )

        max_attempts = self._max_retries + 1
        last_error: str | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                observations = adapter.fetch(source, now=polled_at)
                results = self._store.upsert_many(observations)
                created = sum(1 for r in results if r.created)
                updated = len(results) - created
                logger.info(
                    "Polled %s (%s): fetched=%d created=%d updated=%d",
                    source.source_id,
                    source.adapter,
                    len(observations),
                    created,
                    updated,
                )
                return self._finalize(
                    PollResult(
                        source_id=source.source_id,
                        adapter=source.adapter,
                        ok=True,
                        fetched=len(observations),
                        created=created,
                        updated=updated,
                        attempts=attempt,
                        polled_at=polled_at,
                    )
                )
            except TransientAdapterError as exc:
                last_error = str(exc)
                logger.warning(
                    "Transient error polling %s (attempt %d/%d): %s",
                    source.source_id,
                    attempt,
                    max_attempts,
                    exc,
                )
                if attempt < max_attempts and self._retry_backoff_s > 0:
                    self._sleep(self._retry_backoff_s * (2 ** (attempt - 1)))
            except AdapterError as exc:
                last_error = str(exc)
                logger.error("Adapter error polling %s: %s", source.source_id, exc)
                return self._finalize(
                    PollResult(
                        source_id=source.source_id,
                        adapter=source.adapter,
                        ok=False,
                        fetched=0,
                        created=0,
                        updated=0,
                        attempts=attempt,
                        polled_at=polled_at,
                        error=last_error,
                    )
                )
            except Exception as exc:  # noqa: BLE001 — isolate unexpected adapter failures
                last_error = f"{type(exc).__name__}: {exc}"
                logger.exception("Unexpected error polling %s", source.source_id)
                return self._finalize(
                    PollResult(
                        source_id=source.source_id,
                        adapter=source.adapter,
                        ok=False,
                        fetched=0,
                        created=0,
                        updated=0,
                        attempts=attempt,
                        polled_at=polled_at,
                        error=last_error,
                    )
                )

        return self._finalize(
            PollResult(
                source_id=source.source_id,
                adapter=source.adapter,
                ok=False,
                fetched=0,
                created=0,
                updated=0,
                attempts=max_attempts,
                polled_at=polled_at,
                error=last_error,
            )
        )

    def poll_all(self, *, now: datetime | None = None) -> list[PollResult]:
        """Poll all enabled sources once and return their results."""
        return [
            self.poll_source(source, now=now)
            for source in self._sources
            if source.enabled
        ]

    def register_with_harness(
        self,
        harness: Harness,
        *,
        run_immediately: bool = True,
    ) -> list[str]:
        """Register one automation-harness scheduled job per enabled source."""
        registered: list[str] = []
        for source in self._sources:
            if not source.enabled:
                continue
            job_name = f"poll:{source.source_id}"

            def _make_job(src: SourceConfig) -> Callable[[JobContext], None]:
                def _job(ctx: JobContext) -> None:
                    result = self.poll_source(src)
                    ctx.set_state("last_poll", result.to_state_dict())
                    if result.ok:
                        ctx.set_state("last_success_at", result.polled_at.isoformat())
                        ctx.set_state("consecutive_failures", 0)
                    else:
                        prev = int(ctx.get_state("consecutive_failures", 0) or 0)
                        ctx.set_state("consecutive_failures", prev + 1)

                return _job

            harness.add_job(
                job_name,
                _make_job(source),
                every_s=source.poll_interval_s,
                run_immediately=run_immediately,
            )
            registered.append(job_name)

        harness.add_health_check(
            "sources",
            lambda: all(h.healthy for h in self._store.list_source_health()),
        )
        return registered


def build_status_snapshot(
    store: ObservationStore,
    *,
    harness: Harness | None = None,
) -> dict[str, object]:
    """Build an operational status snapshot combining source health and harness status."""
    source_health = store.list_source_health()
    sources_ok = all(h.healthy for h in source_health)
    harness_status = harness.status() if harness is not None else None
    harness_ok = bool(harness_status["healthy"]) if harness_status is not None else True
    overall_ok = sources_ok and harness_ok

    snapshot: dict[str, object] = {
        "status": "ok" if overall_ok else "degraded",
        "healthy": overall_ok,
        "total_observations": store.count(),
        "sources": {h.source_id: h.to_dict() for h in source_health},
    }
    if harness_status is not None:
        snapshot["harness"] = harness_status
    return snapshot


def build_harness(
    config: ObserverConfig,
    poller: ObservationPoller,
    *,
    name: str = "observer",
    run_immediately: bool | None = None,
) -> Harness:
    """Create an automation-harness `Harness` wired with all enabled poll jobs."""
    harness_config = HarnessConfig(
        data_dir=config.data_dir,
        node_id=config.node_id,
        database_url=config.harness_database_url,
        lock_lease_seconds=config.harness_lock_lease_seconds,
    )
    harness = Harness(harness_config, name=name)
    effective_run_immediately = (
        config.run_immediately if run_immediately is None else run_immediately
    )
    poller.register_with_harness(harness, run_immediately=effective_run_immediately)
    return harness
