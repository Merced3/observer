"""Source-neutral Observation data model and deterministic identity helpers."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC.

    Naive datetimes are rejected to avoid silent local-time drift across
    home PC and VPS deployments.
    """
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware (UTC)")
    return dt.astimezone(UTC)


def compute_content_hash(raw_content: str) -> str:
    """Return a stable SHA-256 hex digest of normalized raw content."""
    normalized = raw_content.replace("\r\n", "\n").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def build_dedupe_key(
    source_type: str,
    source_id: str,
    *,
    external_id: str | None,
    content_hash: str,
) -> str:
    """Build a source-neutral deduplication key.

    If the source provides an `external_id`, identity is anchored on
    `(source_type, source_id, external_id)`. Otherwise, identity falls back
    to `(source_type, source_id, content_hash)`.
    """
    clean_type = source_type.strip()
    clean_source = source_id.strip()
    if not clean_type:
        raise ValueError("source_type must be non-empty")
    if not clean_source:
        raise ValueError("source_id must be non-empty")

    clean_ext = external_id.strip() if external_id is not None else ""
    if clean_ext:
        return f"{clean_type}:{clean_source}:ext:{clean_ext}"
    if not content_hash.strip():
        raise ValueError("content_hash must be non-empty when external_id is absent")
    return f"{clean_type}:{clean_source}:hash:{content_hash.strip()}"


def compute_observation_id(dedupe_key: str) -> str:
    """Derive a deterministic, stable Observation ID from its dedupe key."""
    digest = hashlib.sha256(dedupe_key.encode("utf-8")).hexdigest()
    return f"obs_{digest[:32]}"


_VALID_WORK_MODES = frozenset({"remote", "hybrid", "onsite"})


@dataclass(frozen=True, slots=True)
class Location:
    """Structured, source-neutral geographic and work-mode metadata."""

    raw: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    work_mode: str | None = None

    def __post_init__(self) -> None:
        if self.work_mode is not None:
            normalized = self.work_mode.strip().lower()
            if normalized not in _VALID_WORK_MODES:
                raise ValueError(
                    f"work_mode must be one of {sorted(_VALID_WORK_MODES)}, got {self.work_mode!r}"
                )
            object.__setattr__(self, "work_mode", normalized)

    def to_dict(self) -> dict[str, str | None]:
        return {
            "raw": self.raw,
            "city": self.city,
            "state": self.state,
            "country": self.country,
            "work_mode": self.work_mode,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Location | None:
        if not data or not isinstance(data, dict):
            return None
        raw = str(data["raw"]).strip() if data.get("raw") else None
        city = str(data["city"]).strip() if data.get("city") else None
        state = str(data["state"]).strip() if data.get("state") else None
        country = str(data["country"]).strip() if data.get("country") else None
        work_mode = str(data["work_mode"]).strip().lower() if data.get("work_mode") else None
        if not any((raw, city, state, country, work_mode)):
            return None
        return cls(
            raw=raw,
            city=city,
            state=state,
            country=country,
            work_mode=work_mode,
        )


@dataclass(frozen=True, slots=True)
class Observation:
    """A source-neutral record of something Observer saw at a point in time.

    Intentionally contains no domain-specific fields (no job, stock, or
    relevance/scoring fields).
    """

    id: str
    source_type: str
    source_id: str
    external_id: str | None
    canonical_url: str | None
    observed_at: datetime
    published_at: datetime | None
    title: str | None
    raw_content: str
    content_hash: str
    provenance: dict[str, Any] = field(default_factory=dict)
    summary: str | None = None
    location: Location | None = None

    def __post_init__(self) -> None:
        if not self.source_type.strip():
            raise ValueError("source_type must be non-empty")
        if not self.source_id.strip():
            raise ValueError("source_id must be non-empty")
        if not self.id.strip():
            raise ValueError("id must be non-empty")
        if not self.content_hash.strip():
            raise ValueError("content_hash must be non-empty")
        object.__setattr__(self, "observed_at", ensure_utc(self.observed_at))
        if self.published_at is not None:
            object.__setattr__(self, "published_at", ensure_utc(self.published_at))

    @property
    def dedupe_key(self) -> str:
        """Stable deduplication key for this observation."""
        return build_dedupe_key(
            self.source_type,
            self.source_id,
            external_id=self.external_id,
            content_hash=self.content_hash,
        )

    @classmethod
    def create(
        cls,
        *,
        source_type: str,
        source_id: str,
        raw_content: str,
        external_id: str | None = None,
        canonical_url: str | None = None,
        observed_at: datetime | None = None,
        published_at: datetime | None = None,
        title: str | None = None,
        summary: str | None = None,
        location: Location | None = None,
        provenance: dict[str, Any] | None = None,
    ) -> Observation:
        """Construct an Observation with deterministic `content_hash` and `id`."""
        clean_type = source_type.strip()
        clean_source = source_id.strip()
        clean_ext = external_id.strip() if external_id and external_id.strip() else None
        clean_url = canonical_url.strip() if canonical_url and canonical_url.strip() else None
        clean_title = title.strip() if title and title.strip() else None
        clean_summary = summary.strip() if summary and summary.strip() else None

        obs_time = ensure_utc(observed_at) if observed_at is not None else datetime.now(UTC)
        pub_time = ensure_utc(published_at) if published_at is not None else None
        content_hash = compute_content_hash(raw_content)
        dedupe_key = build_dedupe_key(
            clean_type,
            clean_source,
            external_id=clean_ext,
            content_hash=content_hash,
        )
        obs_id = compute_observation_id(dedupe_key)

        return cls(
            id=obs_id,
            source_type=clean_type,
            source_id=clean_source,
            external_id=clean_ext,
            canonical_url=clean_url,
            observed_at=obs_time,
            published_at=pub_time,
            title=clean_title,
            raw_content=raw_content,
            content_hash=content_hash,
            provenance=dict(provenance) if provenance is not None else {},
            summary=clean_summary,
            location=location,
        )


@dataclass(frozen=True, slots=True)
class IngestResult:
    """Outcome of persisting an Observation into the store."""

    observation: Observation
    created: bool
    first_observed_at: datetime
    last_observed_at: datetime
    seen_count: int


@dataclass(frozen=True, slots=True)
class SequencedObservation:
    """An Observation paired with its monotonic store sequence number (`seq`)."""

    seq: int
    observation: Observation

    def to_dict(self) -> dict[str, Any]:
        obs = self.observation
        return {
            "seq": self.seq,
            "id": obs.id,
            "source_type": obs.source_type,
            "source_id": obs.source_id,
            "external_id": obs.external_id,
            "canonical_url": obs.canonical_url,
            "observed_at": obs.observed_at.astimezone(UTC).isoformat(),
            "published_at": (
                obs.published_at.astimezone(UTC).isoformat()
                if obs.published_at is not None
                else None
            ),
            "title": obs.title,
            "summary": obs.summary,
            "location": obs.location.to_dict() if obs.location is not None else None,
            "raw_content": obs.raw_content,
            "content_hash": obs.content_hash,
            "provenance": obs.provenance,
        }


@dataclass(frozen=True, slots=True)
class ObservationPage:
    """A single ordered page of Observations for cursor-based consumption."""

    items: tuple[SequencedObservation, ...]
    next_cursor: int | None
    has_more: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": [item.to_dict() for item in self.items],
            "next_cursor": self.next_cursor,
            "has_more": self.has_more,
        }


@dataclass(frozen=True, slots=True)
class SourceHealth:
    """Persisted health and ingestion metrics for a single configured source."""

    source_id: str
    adapter: str
    last_poll_at: datetime | None
    last_success_at: datetime | None
    last_error_at: datetime | None
    last_error: str | None
    consecutive_failures: int
    total_polls: int
    total_failures: int
    last_fetched: int
    last_created: int
    last_updated: int
    total_items_created: int

    @property
    def healthy(self) -> bool:
        return self.consecutive_failures == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "adapter": self.adapter,
            "healthy": self.healthy,
            "last_poll_at": (
                self.last_poll_at.astimezone(UTC).isoformat()
                if self.last_poll_at is not None
                else None
            ),
            "last_success_at": (
                self.last_success_at.astimezone(UTC).isoformat()
                if self.last_success_at is not None
                else None
            ),
            "last_error_at": (
                self.last_error_at.astimezone(UTC).isoformat()
                if self.last_error_at is not None
                else None
            ),
            "last_error": self.last_error,
            "consecutive_failures": self.consecutive_failures,
            "total_polls": self.total_polls,
            "total_failures": self.total_failures,
            "last_fetched": self.last_fetched,
            "last_created": self.last_created,
            "last_updated": self.last_updated,
            "total_items_created": self.total_items_created,
        }
