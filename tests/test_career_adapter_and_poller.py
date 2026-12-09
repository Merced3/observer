"""Offline tests for the pluggable adapter interface, Greenhouse adapter, and poller."""

from __future__ import annotations

import json
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from observer import (
    GreenhouseCareerAdapter,
    Observation,
    ObservationPoller,
    ObservationStore,
    ObserverConfig,
    SourceAdapter,
    SourceConfig,
    SourceRegistry,
    TransientAdapterError,
    build_default_registry,
    build_harness,
    load_sources_config,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "greenhouse_board.json"


def _fixture_bytes() -> bytes:
    return FIXTURE_PATH.read_bytes()


def _acme_source(poll_interval_s: float = 60.0) -> SourceConfig:
    return SourceConfig(
        source_id="acme",
        adapter="greenhouse",
        poll_interval_s=poll_interval_s,
        settings={"board_token": "acme"},
    )


def test_source_registry_accepts_pluggable_custom_adapter() -> None:
    class DummyCustomAdapter:
        adapter_type = "custom_feed"

        def fetch(
            self,
            source: SourceConfig,
            *,
            now: datetime | None = None,
        ) -> list[Observation]:
            return [
                Observation.create(
                    source_type="custom_feed",
                    source_id=source.source_id,
                    external_id="entry-1",
                    raw_content="hello",
                    observed_at=now or datetime(2026, 12, 7, tzinfo=UTC),
                )
            ]

    registry = build_default_registry(fetcher=lambda url, timeout: _fixture_bytes())
    custom = DummyCustomAdapter()
    assert isinstance(custom, SourceAdapter)
    registry.register(custom)

    assert "custom_feed" in registry.registered_types()
    assert "greenhouse" in registry.registered_types()
    resolved = registry.resolve(SourceConfig(source_id="feed", adapter="custom_feed"))
    assert resolved is custom


def test_load_sources_config_from_json(tmp_path: Path) -> None:
    cfg_path = tmp_path / "sources.json"
    cfg_path.write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "source_id": "acme",
                        "adapter": "greenhouse",
                        "poll_interval_s": 1200,
                        "enabled": True,
                        "settings": {"board_token": "acme"},
                    },
                    {
                        "source_id": "paused-co",
                        "adapter": "greenhouse",
                        "enabled": False,
                        "settings": {"board_token": "paused"},
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    sources = load_sources_config(cfg_path)
    assert len(sources) == 2
    assert sources[0].source_id == "acme"
    assert sources[0].poll_interval_s == 1200.0
    assert sources[0].enabled is True
    assert sources[1].enabled is False


def test_first_poll_ingests_and_second_poll_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "observer.db"
    requested_urls: list[str] = []

    def fake_fetch(url: str, timeout_s: float) -> bytes:
        requested_urls.append(url)
        return _fixture_bytes()

    registry = build_default_registry(fetcher=fake_fetch)
    source = _acme_source()
    t1 = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 7, 12, 30, tzinfo=UTC)

    with ObservationStore(db_path) as store:
        poller = ObservationPoller(store, registry, [source], sleep_fn=lambda _: None)

        first = poller.poll_source(source, now=t1)
        assert first.ok is True
        assert first.fetched == 2
        assert first.created == 2
        assert first.updated == 0
        assert store.count(source_type="career_page", source_id="acme") == 2

        items = store.list_recent(source_type="career_page", source_id="acme")
        by_ext = {obs.external_id: obs for obs in items}
        assert set(by_ext) == {"700101", "700202"}
        assert by_ext["700101"].title == "Senior Backend Engineer"
        assert by_ext["700101"].canonical_url == "https://boards.greenhouse.io/acme/jobs/700101"
        assert by_ext["700101"].provenance["adapter"] == "greenhouse"
        assert by_ext["700101"].provenance["board_token"] == "acme"
        assert by_ext["700101"].published_at == datetime(2026, 12, 1, 19, 30, tzinfo=UTC)

        second = poller.poll_source(source, now=t2)
        assert second.ok is True
        assert second.fetched == 2
        assert second.created == 0
        assert second.updated == 2
        assert store.count(source_type="career_page", source_id="acme") == 2

    assert len(requested_urls) == 2
    assert requested_urls[0] == "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"


def test_transient_http_errors_retry_and_never_crash_or_lose_state(tmp_path: Path) -> None:
    db_path = tmp_path / "observer.db"
    calls = 0

    def flaky_fetch(url: str, timeout_s: float) -> bytes:
        nonlocal calls
        calls += 1
        if calls == 1:
            return _fixture_bytes()
        if calls == 2:
            raise TransientAdapterError("HTTP 503 fetching board")
        if calls == 3:
            return _fixture_bytes()
        raise TransientAdapterError("HTTP 502 persistent outage")

    registry = build_default_registry(fetcher=flaky_fetch)
    source = _acme_source()
    sleeps: list[float] = []

    with ObservationStore(db_path) as store:
        poller = ObservationPoller(
            store,
            registry,
            [source],
            max_retries=2,
            retry_backoff_s=0.1,
            sleep_fn=sleeps.append,
        )

        # Poll 1: clean ingest
        r1 = poller.poll_source(source, now=datetime(2026, 12, 7, 12, 0, tzinfo=UTC))
        assert r1.ok is True
        assert store.count() == 2

        # Poll 2: transient 503 on attempt 1, succeeds on attempt 2
        r2 = poller.poll_source(source, now=datetime(2026, 12, 7, 12, 10, tzinfo=UTC))
        assert r2.ok is True
        assert r2.attempts == 2
        assert r2.created == 0
        assert store.count() == 2
        assert sleeps == [0.1]

        # Poll 3: all attempts fail with transient 502; poller stays alive & state intact
        r3 = poller.poll_source(source, now=datetime(2026, 12, 7, 12, 20, tzinfo=UTC))
        assert r3.ok is False
        assert r3.attempts == 3
        assert r3.error is not None and "502" in r3.error
        assert store.count() == 2


def test_harness_restart_recovery_resumes_cleanly_without_duplicates(tmp_path: Path) -> None:
    data_dir = tmp_path / "runtime"
    config = ObserverConfig(data_dir=data_dir, db_path=data_dir / "observer.db")
    source = _acme_source(poll_interval_s=3600.0)

    def _run_harness_briefly(harness: object) -> dict | None:
        thread = threading.Thread(target=harness.run, daemon=True)  # type: ignore[attr-defined]
        thread.start()
        deadline = time.monotonic() + 5.0
        last_poll = None
        while time.monotonic() < deadline:
            last_poll = harness.store.get_state("job.poll:acme.last_poll")  # type: ignore[attr-defined]
            if last_poll is not None:
                break
            time.sleep(0.05)
        harness.stop()  # type: ignore[attr-defined]
        thread.join(timeout=5.0)
        assert not thread.is_alive()
        return last_poll

    # First process run
    registry1 = SourceRegistry()
    registry1.register(GreenhouseCareerAdapter(fetcher=lambda url, timeout: _fixture_bytes()))
    with ObservationStore(config.db_path) as store1:
        poller1 = ObservationPoller(store1, registry1, [source], sleep_fn=lambda _: None)
        harness1 = build_harness(config, poller1, name="observer-test", run_immediately=True)
        last_poll_1 = _run_harness_briefly(harness1)
        assert last_poll_1 is not None
        assert last_poll_1["ok"] is True
        assert last_poll_1["created"] == 2
        assert store1.count() == 2

    # Simulated restart: fresh store + fresh harness pointing at the same data_dir
    registry2 = SourceRegistry()
    registry2.register(GreenhouseCareerAdapter(fetcher=lambda url, timeout: _fixture_bytes()))
    with ObservationStore(config.db_path) as store2:
        poller2 = ObservationPoller(store2, registry2, [source], sleep_fn=lambda _: None)
        harness2 = build_harness(config, poller2, name="observer-test", run_immediately=True)
        # Verify state persisted across restart before even running again
        persisted = harness2.store.get_state("job.poll:acme.last_poll")
        assert persisted is not None
        assert persisted["source_id"] == "acme"

        # Force an immediate poll after restart and verify zero duplicates
        r_after = poller2.poll_source(source)
        assert r_after.ok is True
        assert r_after.created == 0
        assert r_after.updated == 2
        assert store2.count() == 2


def test_greenhouse_adapter_rejects_missing_board_token() -> None:
    adapter = GreenhouseCareerAdapter(fetcher=lambda url, timeout: _fixture_bytes())
    bad_source = SourceConfig(source_id="broken", adapter="greenhouse", settings={})
    with pytest.raises(Exception, match="board_token"):
        adapter.fetch(bad_source)
