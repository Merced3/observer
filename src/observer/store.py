"""SQLite persistence for source-neutral Observations."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from observer.models import (
    IngestResult,
    Location,
    Observation,
    ObservationPage,
    SequencedObservation,
    SourceHealth,
    ensure_utc,
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS observations (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    external_id TEXT,
    dedupe_key TEXT NOT NULL UNIQUE,
    canonical_url TEXT,
    observed_at TEXT NOT NULL,
    last_observed_at TEXT NOT NULL,
    published_at TEXT,
    title TEXT,
    summary TEXT,
    location_json TEXT,
    raw_content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    provenance_json TEXT NOT NULL,
    seen_count INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_observations_source
    ON observations (source_type, source_id);

CREATE INDEX IF NOT EXISTS idx_observations_observed_at
    ON observations (observed_at);

CREATE INDEX IF NOT EXISTS idx_observations_content_hash
    ON observations (content_hash);

CREATE TABLE IF NOT EXISTS source_health (
    source_id TEXT PRIMARY KEY,
    adapter TEXT NOT NULL,
    last_poll_at TEXT,
    last_success_at TEXT,
    last_error_at TEXT,
    last_error TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    total_polls INTEGER NOT NULL DEFAULT 0,
    total_failures INTEGER NOT NULL DEFAULT 0,
    last_fetched INTEGER NOT NULL DEFAULT 0,
    last_created INTEGER NOT NULL DEFAULT 0,
    last_updated INTEGER NOT NULL DEFAULT 0,
    total_items_created INTEGER NOT NULL DEFAULT 0
);
"""


def _format_dt(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)


def _row_to_observation(row: sqlite3.Row) -> Observation:
    raw_location = row["location_json"]
    location = Location.from_dict(json.loads(raw_location)) if raw_location else None
    return Observation(
        id=row["id"],
        source_type=row["source_type"],
        source_id=row["source_id"],
        external_id=row["external_id"],
        canonical_url=row["canonical_url"],
        observed_at=_parse_dt(row["observed_at"]),
        published_at=_parse_dt(row["published_at"]) if row["published_at"] is not None else None,
        title=row["title"],
        summary=row["summary"],
        location=location,
        raw_content=row["raw_content"],
        content_hash=row["content_hash"],
        provenance=json.loads(row["provenance_json"]),
    )


def _row_to_sequenced(row: sqlite3.Row) -> SequencedObservation:
    return SequencedObservation(
        seq=int(row["seq"]),
        observation=_row_to_observation(row),
    )


def _row_to_source_health(row: sqlite3.Row) -> SourceHealth:
    return SourceHealth(
        source_id=row["source_id"],
        adapter=row["adapter"],
        last_poll_at=_parse_dt(row["last_poll_at"]) if row["last_poll_at"] is not None else None,
        last_success_at=(
            _parse_dt(row["last_success_at"]) if row["last_success_at"] is not None else None
        ),
        last_error_at=(
            _parse_dt(row["last_error_at"]) if row["last_error_at"] is not None else None
        ),
        last_error=row["last_error"],
        consecutive_failures=int(row["consecutive_failures"]),
        total_polls=int(row["total_polls"]),
        total_failures=int(row["total_failures"]),
        last_fetched=int(row["last_fetched"]),
        last_created=int(row["last_created"]),
        last_updated=int(row["last_updated"]),
        total_items_created=int(row["total_items_created"]),
    )


class ObservationStore:
    """Durable SQLite store for Observations with idempotent deduplication."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._conn.executescript(_SCHEMA_SQL)
        self._migrate_schema()
        self._conn.commit()

    def _migrate_schema(self) -> None:
        """Add nullable columns to pre-existing SQLite databases in-place."""
        cols = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(observations)").fetchall()
        }
        if "summary" not in cols:
            self._conn.execute("ALTER TABLE observations ADD COLUMN summary TEXT")
        if "location_json" not in cols:
            self._conn.execute("ALTER TABLE observations ADD COLUMN location_json TEXT")

    def __enter__(self) -> ObservationStore:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self._conn.close()

    def _upsert_in_tx(self, observation: Observation) -> IngestResult:
        dedupe_key = observation.dedupe_key
        obs_at_iso = _format_dt(observation.observed_at)
        pub_at_iso = (
            _format_dt(observation.published_at) if observation.published_at is not None else None
        )
        provenance_json = json.dumps(observation.provenance, sort_keys=True)
        location_json = (
            json.dumps(observation.location.to_dict(), sort_keys=True)
            if observation.location is not None
            else None
        )

        existing = self._conn.execute(
            """
            SELECT * FROM observations WHERE dedupe_key = ?
            """,
            (dedupe_key,),
        ).fetchone()

        if existing is None:
            self._conn.execute(
                """
                INSERT INTO observations (
                    id,
                    source_type,
                    source_id,
                    external_id,
                    dedupe_key,
                    canonical_url,
                    observed_at,
                    last_observed_at,
                    published_at,
                    title,
                    summary,
                    location_json,
                    raw_content,
                    content_hash,
                    provenance_json,
                    seen_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    observation.id,
                    observation.source_type,
                    observation.source_id,
                    observation.external_id,
                    dedupe_key,
                    observation.canonical_url,
                    obs_at_iso,
                    obs_at_iso,
                    pub_at_iso,
                    observation.title,
                    observation.summary,
                    location_json,
                    observation.raw_content,
                    observation.content_hash,
                    provenance_json,
                ),
            )
            return IngestResult(
                observation=observation,
                created=True,
                first_observed_at=observation.observed_at,
                last_observed_at=observation.observed_at,
                seen_count=1,
            )

        existing_last = _parse_dt(existing["last_observed_at"])
        new_last = max(existing_last, observation.observed_at)
        new_seen_count = int(existing["seen_count"]) + 1

        self._conn.execute(
            """
            UPDATE observations
            SET last_observed_at = ?,
                seen_count = ?,
                canonical_url = COALESCE(?, canonical_url),
                published_at = COALESCE(?, published_at),
                title = COALESCE(?, title),
                summary = COALESCE(?, summary),
                location_json = COALESCE(?, location_json),
                raw_content = ?,
                content_hash = ?,
                provenance_json = ?
            WHERE dedupe_key = ?
            """,
            (
                _format_dt(new_last),
                new_seen_count,
                observation.canonical_url,
                pub_at_iso,
                observation.title,
                observation.summary,
                location_json,
                observation.raw_content,
                observation.content_hash,
                provenance_json,
                dedupe_key,
            ),
        )

        updated_row = self._conn.execute(
            "SELECT * FROM observations WHERE dedupe_key = ?",
            (dedupe_key,),
        ).fetchone()
        assert updated_row is not None
        return IngestResult(
            observation=_row_to_observation(updated_row),
            created=False,
            first_observed_at=_parse_dt(updated_row["observed_at"]),
            last_observed_at=_parse_dt(updated_row["last_observed_at"]),
            seen_count=int(updated_row["seen_count"]),
        )

    def upsert(self, observation: Observation) -> IngestResult:
        """Insert a new Observation or idempotently update an existing one."""
        with self._lock, self._conn:
            return self._upsert_in_tx(observation)

    def upsert_many(self, observations: Iterable[Observation]) -> list[IngestResult]:
        """Upsert multiple Observations atomically in a single transaction."""
        with self._lock, self._conn:
            return [self._upsert_in_tx(obs) for obs in observations]

    def get(self, observation_id: str) -> Observation | None:
        """Fetch a single Observation by its stable ID."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM observations WHERE id = ?",
                (observation_id,),
            ).fetchone()
        return _row_to_observation(row) if row is not None else None

    def get_sequenced(self, observation_id: str) -> SequencedObservation | None:
        """Fetch a single Observation with its sequence number by stable ID."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM observations WHERE id = ?",
                (observation_id,),
            ).fetchone()
        return _row_to_sequenced(row) if row is not None else None

    def fetch_after(
        self,
        *,
        after_seq: int | None = None,
        since: datetime | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
        limit: int = 50,
    ) -> ObservationPage:
        """Read-only, strictly ordered cursor/timestamp pull for downstream consumers.

        Returns observations ordered by `seq ASC` without mutating store state.
        """
        if limit < 1:
            raise ValueError("limit must be >= 1")
        if after_seq is not None and after_seq < 0:
            raise ValueError("after_seq must be >= 0")

        clauses: list[str] = []
        params: list[object] = []

        if after_seq is not None:
            clauses.append("seq > ?")
            params.append(after_seq)
        if since is not None:
            clauses.append("observed_at >= ?")
            params.append(_format_dt(ensure_utc(since)))
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)
        if source_id is not None:
            clauses.append("source_id = ?")
            params.append(source_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit + 1)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM observations {where_sql} ORDER BY seq ASC LIMIT ?",
                params,
            ).fetchall()

        has_more = len(rows) > limit
        page_rows = rows[:limit]
        items = tuple(_row_to_sequenced(row) for row in page_rows)
        next_cursor = items[-1].seq if items else after_seq
        return ObservationPage(items=items, next_cursor=next_cursor, has_more=has_more)

    def record_poll_health(
        self,
        *,
        source_id: str,
        adapter: str,
        ok: bool,
        polled_at: datetime,
        fetched: int,
        created: int,
        updated: int,
        error: str | None = None,
    ) -> SourceHealth:
        """Persist per-source health metrics after a poll attempt."""
        polled_iso = _format_dt(ensure_utc(polled_at))
        with self._lock, self._conn:
            existing = self._conn.execute(
                "SELECT * FROM source_health WHERE source_id = ?",
                (source_id,),
            ).fetchone()

            if existing is None:
                last_success_at = polled_iso if ok else None
                last_error_at = None if ok else polled_iso
                last_error = None if ok else error
                consecutive_failures = 0 if ok else 1
                total_polls = 1
                total_failures = 0 if ok else 1
                total_items_created = created if ok else 0
                self._conn.execute(
                    """
                    INSERT INTO source_health (
                        source_id,
                        adapter,
                        last_poll_at,
                        last_success_at,
                        last_error_at,
                        last_error,
                        consecutive_failures,
                        total_polls,
                        total_failures,
                        last_fetched,
                        last_created,
                        last_updated,
                        total_items_created
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_id,
                        adapter,
                        polled_iso,
                        last_success_at,
                        last_error_at,
                        last_error,
                        consecutive_failures,
                        total_polls,
                        total_failures,
                        fetched,
                        created,
                        updated,
                        total_items_created,
                    ),
                )
            else:
                last_success_at = polled_iso if ok else existing["last_success_at"]
                last_error_at = existing["last_error_at"] if ok else polled_iso
                last_error = existing["last_error"] if ok else error
                consecutive_failures = 0 if ok else int(existing["consecutive_failures"]) + 1
                total_polls = int(existing["total_polls"]) + 1
                total_failures = int(existing["total_failures"]) + (0 if ok else 1)
                total_items_created = int(existing["total_items_created"]) + (created if ok else 0)
                self._conn.execute(
                    """
                    UPDATE source_health
                    SET adapter = ?,
                        last_poll_at = ?,
                        last_success_at = ?,
                        last_error_at = ?,
                        last_error = ?,
                        consecutive_failures = ?,
                        total_polls = ?,
                        total_failures = ?,
                        last_fetched = ?,
                        last_created = ?,
                        last_updated = ?,
                        total_items_created = ?
                    WHERE source_id = ?
                    """,
                    (
                        adapter,
                        polled_iso,
                        last_success_at,
                        last_error_at,
                        last_error,
                        consecutive_failures,
                        total_polls,
                        total_failures,
                        fetched,
                        created,
                        updated,
                        total_items_created,
                        source_id,
                    ),
                )

            row = self._conn.execute(
                "SELECT * FROM source_health WHERE source_id = ?",
                (source_id,),
            ).fetchone()
            assert row is not None
            return _row_to_source_health(row)

    def get_source_health(self, source_id: str) -> SourceHealth | None:
        """Fetch persisted health metrics for a single source."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM source_health WHERE source_id = ?",
                (source_id,),
            ).fetchone()
        return _row_to_source_health(row) if row is not None else None

    def list_source_health(self) -> list[SourceHealth]:
        """Return persisted health metrics for all known sources, ordered by source_id."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM source_health ORDER BY source_id ASC"
            ).fetchall()
        return [_row_to_source_health(row) for row in rows]

    def list_recent(
        self,
        limit: int = 50,
        *,
        source_type: str | None = None,
        source_id: str | None = None,
    ) -> list[Observation]:
        """Return the most recently ingested Observations, newest first."""
        clauses: list[str] = []
        params: list[object] = []
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)
        if source_id is not None:
            clauses.append("source_id = ?")
            params.append(source_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM observations {where_sql} ORDER BY seq DESC LIMIT ?",
                params,
            ).fetchall()
        return [_row_to_observation(row) for row in rows]

    def count(
        self,
        *,
        source_type: str | None = None,
        source_id: str | None = None,
    ) -> int:
        """Count stored Observations, optionally filtered by source."""
        clauses: list[str] = []
        params: list[object] = []
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)
        if source_id is not None:
            clauses.append("source_id = ?")
            params.append(source_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            row = self._conn.execute(
                f"SELECT COUNT(*) AS cnt FROM observations {where_sql}",
                params,
            ).fetchone()
        assert row is not None
        return int(row["cnt"])
