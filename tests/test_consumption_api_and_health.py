"""Offline tests for Observer's consumption API and source health tracking."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from observer.adapters.base import (
    AdapterError,
    SourceConfig,
    SourceRegistry,
)
from observer.api import create_app
from observer.config import ObserverConfig
from observer.models import Observation
from observer.poller import ObservationPoller, build_harness
from observer.store import ObservationStore


def _seed_observations(store: ObservationStore) -> list[Observation]:
    base = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
    items = [
        Observation.create(
            source_type="career_page",
            source_id="acme",
            external_id="1",
            canonical_url="https://acme.example/jobs/1",
            observed_at=base,
            title="Role 1",
            raw_content='{"id": 1}',
            provenance={"adapter": "greenhouse"},
        ),
        Observation.create(
            source_type="career_page",
            source_id="beta",
            external_id="2",
            canonical_url="https://beta.example/jobs/2",
            observed_at=base + timedelta(minutes=5),
            title="Role 2",
            raw_content='{"id": 2}',
            provenance={"adapter": "greenhouse"},
        ),
        Observation.create(
            source_type="rss_feed",
            source_id="technews",
            external_id="post-3",
            canonical_url="https://news.example/3",
            observed_at=base + timedelta(minutes=10),
            title="Post 3",
            raw_content="<item>3</item>",
            provenance={"adapter": "rss"},
        ),
        Observation.create(
            source_type="career_page",
            source_id="acme",
            external_id="4",
            canonical_url="https://acme.example/jobs/4",
            observed_at=base + timedelta(minutes=15),
            title="Role 4",
            raw_content='{"id": 4}',
            provenance={"adapter": "greenhouse"},
        ),
    ]
    store.upsert_many(items)
    return items


def test_empty_store_and_initial_health() -> None:
    with ObservationStore(":memory:") as store:
        client = TestClient(create_app(store))

        resp = client.get("/v1/observations")
        assert resp.status_code == 200
        assert resp.json() == {"items": [], "next_cursor": None, "has_more": False}

        health = client.get("/health")
        assert health.status_code == 200
        payload = health.json()
        assert payload["status"] == "ok"
        assert payload["healthy"] is True
        assert payload["total_observations"] == 0
        assert payload["sources"] == {}


def test_cursor_pagination_ordering_and_safe_replay() -> None:
    with ObservationStore(":memory:") as store:
        seeded = _seed_observations(store)
        client = TestClient(create_app(store))

        # Page 1: first 2 items strictly ordered by seq ASC
        p1 = client.get("/v1/observations", params={"limit": 2})
        assert p1.status_code == 200
        d1 = p1.json()
        assert len(d1["items"]) == 2
        assert [i["seq"] for i in d1["items"]] == [1, 2]
        assert [i["id"] for i in d1["items"]] == [seeded[0].id, seeded[1].id]
        assert d1["next_cursor"] == 2
        assert d1["has_more"] is True

        # Page 2: strictly after cursor 2
        p2 = client.get("/v1/observations", params={"after_seq": d1["next_cursor"], "limit": 2})
        assert p2.status_code == 200
        d2 = p2.json()
        assert [i["seq"] for i in d2["items"]] == [3, 4]
        assert d2["next_cursor"] == 4
        assert d2["has_more"] is False

        # Page 3: beyond end returns empty and preserves cursor
        p3 = client.get("/v1/observations", params={"after_seq": d2["next_cursor"], "limit": 2})
        assert p3.status_code == 200
        assert p3.json() == {"items": [], "next_cursor": 4, "has_more": False}

        # Replay from cursor 0 returns the exact same items without mutating store
        replay = client.get("/v1/observations", params={"after_seq": 0, "limit": 10})
        assert replay.status_code == 200
        assert [i["seq"] for i in replay.json()["items"]] == [1, 2, 3, 4]
        assert store.count() == 4


def test_filtering_by_source_type_source_id_and_since() -> None:
    with ObservationStore(":memory:") as store:
        _seed_observations(store)
        client = TestClient(create_app(store))

        by_type = client.get("/v1/observations", params={"source_type": "career_page"})
        assert by_type.status_code == 200
        assert [i["seq"] for i in by_type.json()["items"]] == [1, 2, 4]

        by_source = client.get(
            "/v1/observations",
            params={"source_type": "career_page", "source_id": "acme"},
        )
        assert by_source.status_code == 200
        assert [i["seq"] for i in by_source.json()["items"]] == [1, 4]

        by_since = client.get(
            "/v1/observations",
            params={"since": "2026-12-07T10:10:00Z"},
        )
        assert by_since.status_code == 200
        assert [i["seq"] for i in by_since.json()["items"]] == [3, 4]

        by_since_and_cursor = client.get(
            "/v1/observations",
            params={"since": "2026-12-07T10:05:00+00:00", "after_seq": 2},
        )
        assert by_since_and_cursor.status_code == 200
        assert [i["seq"] for i in by_since_and_cursor.json()["items"]] == [3, 4]


def test_get_single_observation_and_error_states() -> None:
    with ObservationStore(":memory:") as store:
        seeded = _seed_observations(store)
        client = TestClient(create_app(store))

        found = client.get(f"/v1/observations/{seeded[0].id}")
        assert found.status_code == 200
        assert found.json()["seq"] == 1
        assert found.json()["id"] == seeded[0].id

        missing = client.get("/v1/observations/obs_does_not_exist")
        assert missing.status_code == 404

        bad_since = client.get("/v1/observations", params={"since": "not-a-date"})
        assert bad_since.status_code == 400

        naive_since = client.get("/v1/observations", params={"since": "2026-12-07T10:00:00"})
        assert naive_since.status_code == 400

        neg_cursor = client.get("/v1/observations", params={"after_seq": -1})
        assert neg_cursor.status_code == 422

        bad_limit = client.get("/v1/observations", params={"limit": 501})
        assert bad_limit.status_code == 422


class _ToggleAdapter:
    adapter_name = "toggle"

    def __init__(self) -> None:
        self.should_fail = False

    def fetch(self, source: SourceConfig, *, now: datetime | None = None) -> list[Observation]:
        if self.should_fail:
            raise AdapterError("simulated upstream failure")
        return [
            Observation.create(
                source_type=source.source_type,
                source_id=source.source_id,
                external_id="item-1",
                observed_at=now or datetime.now(UTC),
                raw_content="payload-1",
            )
        ]


def test_source_health_tracking_persistence_and_harness_status(tmp_path: Path) -> None:
    db_path = tmp_path / "observer.db"
    source = SourceConfig(
        source_id="toggle-src",
        source_type="custom",
        adapter="toggle",
        poll_interval_s=60,
    )
    adapter = _ToggleAdapter()
    registry = SourceRegistry()
    registry.register(adapter)

    t1 = datetime(2026, 12, 7, 11, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 7, 11, 5, tzinfo=UTC)
    t3 = datetime(2026, 12, 7, 11, 10, tzinfo=UTC)

    with ObservationStore(db_path) as store:
        poller = ObservationPoller(store, registry, [source], max_retries=0)
        cfg = ObserverConfig(data_dir=tmp_path / "harness", db_path=db_path)
        harness = build_harness(cfg, poller, name="observer-health-test", run_immediately=False)
        client = TestClient(create_app(store, harness=harness))

        # 1. Successful poll
        res1 = poller.poll_source(source, now=t1)
        assert res1.ok is True
        h1 = client.get("/health").json()
        assert h1["status"] == "ok"
        assert h1["healthy"] is True
        assert h1["total_observations"] == 1
        assert h1["harness"]["healthy"] is True
        assert h1["harness"]["health_checks"]["sources"] is True
        s1 = h1["sources"]["toggle-src"]
        assert s1["consecutive_failures"] == 0
        assert s1["total_polls"] == 1
        assert s1["total_items_created"] == 1
        assert s1["last_success_at"] == t1.isoformat()
        assert s1["last_error"] is None

        # 2. Failing poll degrades health while preserving last_success_at
        adapter.should_fail = True
        res2 = poller.poll_source(source, now=t2)
        assert res2.ok is False
        h2 = client.get("/health").json()
        assert h2["status"] == "degraded"
        assert h2["healthy"] is False
        assert h2["harness"]["healthy"] is False
        assert h2["harness"]["health_checks"]["sources"] is False
        s2 = h2["sources"]["toggle-src"]
        assert s2["consecutive_failures"] == 1
        assert s2["total_failures"] == 1
        assert s2["last_success_at"] == t1.isoformat()
        assert s2["last_error_at"] == t2.isoformat()
        assert "simulated upstream failure" in s2["last_error"]

        # 3. Recovery resets consecutive_failures and restores healthy status
        adapter.should_fail = False
        res3 = poller.poll_source(source, now=t3)
        assert res3.ok is True
        h3 = client.get("/health").json()
        assert h3["status"] == "ok"
        assert h3["healthy"] is True
        assert h3["sources"]["toggle-src"]["consecutive_failures"] == 0
        assert h3["sources"]["toggle-src"]["total_polls"] == 3
        assert h3["sources"]["toggle-src"]["total_failures"] == 1

    # 4. Restart persistence: reopen SQLite DB and verify health history survived
    with ObservationStore(db_path) as reopened:
        persisted = reopened.get_source_health("toggle-src")
        assert persisted is not None
        assert persisted.total_polls == 3
        assert persisted.total_failures == 1
        assert persisted.consecutive_failures == 0
        assert persisted.total_items_created == 1
