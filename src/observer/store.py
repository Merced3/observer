"""SQLite persistence for source-neutral Observations."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from observer.models import IngestResult, Observation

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
"""


def _format_dt(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)


def _row_to_observation(row: sqlite3.Row) -> Observation:
    return Observation(
        id=row["id"],
        source_type=row["source_type"],
        source_id=row["source_id"],
        external_id=row["external_id"],
        canonical_url=row["canonical_url"],
        observed_at=_parse_dt(row["observed_at"]),
        published_at=_parse_dt(row["published_at"]) if row["published_at"] is not None else None,
        title=row["title"],
        raw_content=row["raw_content"],
        content_hash=row["content_hash"],
        provenance=json.loads(row["provenance_json"]),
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
        self._conn.commit()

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
                    raw_content,
                    content_hash,
                    provenance_json,
                    seen_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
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
