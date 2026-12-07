"""Offline unit tests for Observer's source-neutral core contract and SQLite store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from observer import (
    Observation,
    ObservationStore,
    ObserverConfig,
    compute_content_hash,
)


def _utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def test_observation_deterministic_identity_with_external_id() -> None:
    t1 = _utc(2026, 4, 1, 10, 0)
    t2 = _utc(2026, 4, 1, 11, 0)

    obs1 = Observation.create(
        source_type="career_page",
        source_id="acme-careers",
        external_id="req-42",
        canonical_url="https://example.com/careers/req-42",
        observed_at=t1,
        published_at=_utc(2026, 3, 30, 9, 0),
        title="Software Engineer",
        raw_content="Build reliable systems.",
        provenance={"http_status": 200, "adapter": "html-v1"},
    )
    obs2 = Observation.create(
        source_type="career_page",
        source_id="acme-careers",
        external_id="req-42",
        observed_at=t2,
        raw_content="Build reliable systems (updated description).",
    )

    assert obs1.id == obs2.id
    assert obs1.dedupe_key == obs2.dedupe_key
    assert obs1.content_hash != obs2.content_hash


def test_observation_deterministic_identity_without_external_id() -> None:
    obs1 = Observation.create(
        source_type="rss",
        source_id="example-feed",
        raw_content="Line 1\r\nLine 2  ",
        observed_at=_utc(2026, 4, 1, 10, 0),
    )
    obs2 = Observation.create(
        source_type="rss",
        source_id="example-feed",
        raw_content="  Line 1\nLine 2",
        observed_at=_utc(2026, 4, 1, 12, 0),
    )

    assert obs1.content_hash == compute_content_hash("Line 1\nLine 2")
    assert obs1.content_hash == obs2.content_hash
    assert obs1.id == obs2.id


def test_observation_distinct_across_sources() -> None:
    obs_a = Observation.create(
        source_type="rss",
        source_id="feed-a",
        external_id="item-1",
        raw_content="Same content",
        observed_at=_utc(2026, 4, 1, 10, 0),
    )
    obs_b = Observation.create(
        source_type="rss",
        source_id="feed-b",
        external_id="item-1",
        raw_content="Same content",
        observed_at=_utc(2026, 4, 1, 10, 0),
    )

    assert obs_a.id != obs_b.id


def test_observation_normalizes_and_requires_timezone_aware_datetimes() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        Observation.create(
            source_type="rss",
            source_id="feed-a",
            raw_content="hello",
            observed_at=datetime(2026, 4, 1, 10, 0),  # naive
        )

    plus_two = timezone(timedelta(hours=2))
    obs = Observation.create(
        source_type="rss",
        source_id="feed-a",
        raw_content="hello",
        observed_at=datetime(2026, 4, 1, 12, 0, tzinfo=plus_two),
        published_at=datetime(2026, 4, 1, 11, 0, tzinfo=plus_two),
    )
    assert obs.observed_at == _utc(2026, 4, 1, 10, 0)
    assert obs.published_at == _utc(2026, 4, 1, 9, 0)


def test_store_upsert_deduplication_and_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / "observer.db"
    t1 = _utc(2026, 4, 1, 10, 0)
    t2 = _utc(2026, 4, 1, 10, 15)

    first = Observation.create(
        source_type="career_page",
        source_id="acme",
        external_id="role-101",
        canonical_url="https://acme.example/roles/101",
        observed_at=t1,
        published_at=_utc(2026, 3, 28, 8, 0),
        title="Backend Engineer",
        raw_content="Raw payload v1",
        provenance={"etag": "abc", "status": 200},
    )
    second = Observation.create(
        source_type="career_page",
        source_id="acme",
        external_id="role-101",
        canonical_url="https://acme.example/roles/101",
        observed_at=t2,
        title="Backend Engineer",
        raw_content="Raw payload v1",
        provenance={"etag": "abc", "status": 200},
    )

    with ObservationStore(db_path) as store:
        r1 = store.upsert(first)
        assert r1.created is True
        assert r1.seen_count == 1
        assert r1.first_observed_at == t1
        assert r1.last_observed_at == t1

        r2 = store.upsert(second)
        assert r2.created is False
        assert r2.seen_count == 2
        assert r2.first_observed_at == t1
        assert r2.last_observed_at == t2
        assert r2.observation.id == first.id
        assert r2.observation.published_at == _utc(2026, 3, 28, 8, 0)
        assert r2.observation.provenance == {"etag": "abc", "status": 200}

        assert store.count() == 1
        fetched = store.get(first.id)
        assert fetched is not None
        assert fetched.id == first.id
        assert fetched.observed_at == t1


def test_store_persistence_and_idempotency_across_restarts(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "observer.db"
    t1 = _utc(2026, 4, 1, 10, 0)
    t2 = _utc(2026, 4, 1, 12, 0)

    batch_run_1 = [
        Observation.create(
            source_type="rss",
            source_id="news-a",
            external_id="guid-1",
            observed_at=t1,
            title="Item 1",
            raw_content="Body 1",
            provenance={"feed": "https://news-a.example/rss"},
        ),
        Observation.create(
            source_type="rss",
            source_id="news-a",
            observed_at=t1,
            title="Item 2 (no external_id)",
            raw_content="Body 2",
            provenance={"feed": "https://news-a.example/rss"},
        ),
    ]

    # Process run 1
    with ObservationStore(db_path) as store:
        results_1 = store.upsert_many(batch_run_1)
        assert [r.created for r in results_1] == [True, True]
        assert store.count() == 2

    # Simulated restart: new ObservationStore pointing at the same SQLite file
    batch_run_2 = [
        Observation.create(
            source_type="rss",
            source_id="news-a",
            external_id="guid-1",
            observed_at=t2,
            title="Item 1",
            raw_content="Body 1",
            provenance={"feed": "https://news-a.example/rss"},
        ),
        Observation.create(
            source_type="rss",
            source_id="news-a",
            observed_at=t2,
            title="Item 2 (no external_id)",
            raw_content="Body 2",
            provenance={"feed": "https://news-a.example/rss"},
        ),
        Observation.create(
            source_type="career_page",
            source_id="acme",
            external_id="req-9",
            observed_at=t2,
            title="New Item 3",
            raw_content="Body 3",
            provenance={"url": "https://acme.example/careers"},
        ),
    ]

    with ObservationStore(db_path) as store:
        assert store.count() == 2
        results_2 = store.upsert_many(batch_run_2)
        assert [r.created for r in results_2] == [False, False, True]
        assert [r.seen_count for r in results_2] == [2, 2, 1]
        assert results_2[0].first_observed_at == t1
        assert results_2[0].last_observed_at == t2
        assert store.count() == 3
        assert store.count(source_type="rss") == 2
        assert store.count(source_type="career_page", source_id="acme") == 1

        recent = store.list_recent(limit=10)
        assert len(recent) == 3
        assert recent[0].id == batch_run_2[2].id


def test_config_from_env() -> None:
    default_cfg = ObserverConfig.from_env({})
    assert default_cfg.data_dir == Path("data")
    assert default_cfg.db_path == Path("data/observer.db")
    assert default_cfg.log_level == "INFO"

    custom_cfg = ObserverConfig.from_env(
        {
            "OBSERVER_DATA_DIR": "/var/lib/observer",
            "OBSERVER_DB_PATH": "/tmp/custom.db",
            "OBSERVER_LOG_LEVEL": "debug",
        }
    )
    assert custom_cfg.data_dir == Path("/var/lib/observer")
    assert custom_cfg.db_path == Path("/tmp/custom.db")
    assert custom_cfg.log_level == "DEBUG"


def test_automation_harness_is_importable() -> None:
    import automation_harness

    assert automation_harness is not None
