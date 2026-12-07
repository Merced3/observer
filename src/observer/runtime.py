"""Long-running Observer runtime combining automation-harness polling and HTTP API."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass

import uvicorn
from automation_harness import Harness, ServiceContext
from fastapi import FastAPI

from observer.adapters import (
    SourceConfig,
    SourceRegistry,
    build_default_registry,
    load_sources_config,
)
from observer.api import create_app
from observer.config import ObserverConfig
from observer.poller import ObservationPoller, build_harness
from observer.store import ObservationStore

logger = logging.getLogger("observer.runtime")


@dataclass(slots=True)
class ObserverRuntime:
    """Wired Observer runtime components ready for long-running execution."""

    config: ObserverConfig
    store: ObservationStore
    poller: ObservationPoller
    harness: Harness
    app: FastAPI

    def run(self) -> None:
        """Run the harness (poller jobs + supervised HTTP API) until shutdown."""
        try:
            self.harness.run()
        finally:
            self.store.close()

    async def arun(self) -> None:
        """Async equivalent of `run()` for tests or async hosts."""
        try:
            await self.harness.arun()
        finally:
            self.store.close()


def _make_http_api_service(
    app: FastAPI,
    *,
    host: str,
    port: int,
):
    """Create an automation-harness supervised coroutine serving the FastAPI app."""

    async def _serve_http_api(ctx: ServiceContext) -> None:
        uvicorn_config = uvicorn.Config(
            app,
            host=host,
            port=port,
            log_config=None,
            access_log=False,
        )
        server = uvicorn.Server(uvicorn_config)
        # Let automation-harness own SIGINT/SIGTERM and drive graceful shutdown.
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

        async def _watch_stop() -> None:
            await ctx.stop_event.wait()
            server.should_exit = True

        watcher = asyncio.create_task(_watch_stop())
        logger.info("Starting Observer HTTP API on %s:%d", host, port)
        try:
            await server.serve()
        finally:
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher
            logger.info("Stopped Observer HTTP API on %s:%d", host, port)

    return _serve_http_api


def build_runtime(
    config: ObserverConfig,
    *,
    registry: SourceRegistry | None = None,
    sources: Sequence[SourceConfig] | None = None,
    name: str = "observer",
) -> ObserverRuntime:
    """Build a complete Observer runtime from environment-driven configuration."""
    logging.getLogger("observer").setLevel(config.log_level)

    if sources is None:
        if not config.sources_config_path.is_file():
            raise FileNotFoundError(
                f"Sources config not found at {config.sources_config_path}. "
                "Copy sources.example.json or set OBSERVER_SOURCES_CONFIG."
            )
        loaded_sources: Sequence[SourceConfig] = load_sources_config(
            config.sources_config_path,
            default_poll_interval_s=config.default_poll_interval_s,
        )
    else:
        loaded_sources = list(sources)

    config.data_dir.mkdir(parents=True, exist_ok=True)
    store = ObservationStore(config.db_path)
    effective_registry = build_default_registry() if registry is None else registry
    poller = ObservationPoller(
        store,
        effective_registry,
        loaded_sources,
        max_retries=config.max_retries,
        retry_backoff_s=config.retry_backoff_s,
    )
    harness = build_harness(config, poller, name=name)
    app = create_app(store, harness=harness)

    harness.add_service(
        "http_api",
        _make_http_api_service(app, host=config.api_host, port=config.api_port),
        restart=True,
        backoff_initial_s=1.0,
        backoff_max_s=30.0,
    )

    return ObserverRuntime(
        config=config,
        store=store,
        poller=poller,
        harness=harness,
        app=app,
    )
