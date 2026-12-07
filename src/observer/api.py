"""Local read-only HTTP consumption boundary and health endpoint for Observer."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from automation_harness import Harness
from fastapi import FastAPI, HTTPException, Query

from observer.models import ensure_utc
from observer.poller import build_status_snapshot
from observer.store import ObservationStore

MAX_PAGE_LIMIT = 500


def _parse_since_param(value: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp query parameter."""
    normalized = value.strip()
    if not normalized:
        raise HTTPException(
            status_code=400,
            detail="'since' must be a non-empty ISO-8601 timestamp",
        )
    try:
        dt = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid ISO-8601 timestamp for 'since': {value!r}",
        ) from exc
    try:
        return ensure_utc(dt)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="'since' must include a timezone offset (e.g. 'Z' or '+00:00')",
        ) from exc


def create_app(
    store: ObservationStore,
    *,
    harness: Harness | None = None,
) -> FastAPI:
    """Create the read-only FastAPI consumption boundary for Observer."""
    app = FastAPI(
        title="Observer API",
        version="0.1.0",
        description="Read-only cursor/pull consumption boundary and source health API.",
    )

    @app.get("/v1/observations")
    def list_observations(
        after_seq: int | None = Query(
            default=None,
            ge=0,
            description="Return observations with seq strictly greater than this cursor.",
        ),
        since: str | None = Query(
            default=None,
            description="Return observations with observed_at >= this ISO-8601 UTC timestamp.",
        ),
        source_type: str | None = Query(
            default=None,
            description="Optional exact filter on Observation.source_type.",
        ),
        source_id: str | None = Query(
            default=None,
            description="Optional exact filter on Observation.source_id.",
        ),
        limit: int = Query(
            default=50,
            ge=1,
            le=MAX_PAGE_LIMIT,
            description="Maximum number of observations to return (1..500).",
        ),
    ) -> dict[str, Any]:
        since_dt = _parse_since_param(since) if since is not None else None
        page = store.fetch_after(
            after_seq=after_seq,
            since=since_dt,
            source_type=source_type,
            source_id=source_id,
            limit=limit,
        )
        return page.to_dict()

    @app.get("/v1/observations/{observation_id}")
    def get_observation(observation_id: str) -> dict[str, Any]:
        item = store.get_sequenced(observation_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Observation not found")
        return item.to_dict()

    @app.get("/health")
    def health() -> dict[str, Any]:
        return build_status_snapshot(store, harness=harness)

    return app
