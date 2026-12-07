"""Offline tests for VPS runtime readiness: env config, locking, shutdown, restart recovery."""

from __future__ import annotations

import asyncio
import json
import socket
from pathlib import Path

import httpx
import pytest

from observer.adapters import GreenhouseCareerAdapter, SourceConfig, SourceRegistry
from observer.config import ObserverConfig
from observer.runtime import build_runtime

SAMPLE_GREENHOUSE_PAYLOAD = {
    "jobs": [
        {
            "id": 1001,
            "title": "Backend Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/1001",
            "updated_at": "2026-12-07T10:00:00Z",
            "location": {"name": "Remote"},
            "content": "<p>Build reliable systems.</p>",
        }
    ]
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _make_fake_registry() -> SourceRegistry:
    def _fake_fetch(_url: str, _timeout: float) -> bytes:
        return json.dumps(SAMPLE_GREENHOUSE_PAYLOAD).encode("utf-8")

    registry = SourceRegistry()
    registry.register(GreenhouseCareerAdapter(fetcher=_fake_fetch))
    return registry


def test_config_from_env_and_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "OBSERVER_DATA_DIR=custom_data",
                "OBSERVER_SOURCES_CONFIG=custom_sources.json",
                "OBSERVER_LOG_LEVEL=debug",
                "OBSERVER_API_HOST=100.64.0.10",
                "OBSERVER_API_PORT=9123",
                "OBSERVER_DEFAULT_POLL_INTERVAL_S=1200",
                "OBSERVER_MAX_RETRIES=4",
                "OBSERVER_RETRY_BACKOFF_S=1.5",
                "OBSERVER_RUN_IMMEDIATELY=false",
                "OBSERVER_NODE_ID=vps-node-1",
                "HARNESS_LOCK_LEASE_SECONDS=45",
            ]
        ),
        encoding="utf-8",
    )

    for key in (
        "OBSERVER_DATA_DIR",
        "OBSERVER_DB_PATH",
        "OBSERVER_SOURCES_CONFIG",
        "OBSERVER_LOG_LEVEL",
        "OBSERVER_API_HOST",
        "OBSERVER_API_PORT",
        "OBSERVER_DEFAULT_POLL_INTERVAL_S",
        "OBSERVER_MAX_RETRIES",
        "OBSERVER_RETRY_BACKOFF_S",
        "OBSERVER_RUN_IMMEDIATELY",
        "OBSERVER_NODE_ID",
        "HARNESS_DATABASE_URL",
        "HARNESS_LOCK_LEASE_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)

    # Explicit process env must win over .env
    monkeypatch.setenv("OBSERVER_API_PORT", "9999")

    cfg = ObserverConfig.from_env(env_file=env_file)
    assert cfg.data_dir == Path("custom_data")
    assert cfg.db_path == Path("custom_data/observer.db")
    assert cfg.sources_config_path == Path("custom_sources.json")
    assert cfg.log_level == "DEBUG"
    assert cfg.api_host == "100.64.0.10"
    assert cfg.api_port == 9999
    assert cfg.default_poll_interval_s == 1200.0
    assert cfg.max_retries == 4
    assert cfg.retry_backoff_s == 1.5
    assert cfg.run_immediately is False
    assert cfg.node_id == "vps-node-1"
    assert cfg.harness_lock_lease_seconds == 45.0


def test_runtime_graceful_shutdown_single_instance_and_restart_recovery(
    tmp_path: Path,
) -> None:
    async def _run_scenario() -> None:
        port = _find_free_port()
        data_dir = tmp_path / "data"
        sources = [
            SourceConfig(
                source_id="acme-careers",
                adapter="greenhouse",
                poll_interval_s=3600.0,
                settings={"board_token": "acme"},
            )
        ]
        config = ObserverConfig(
            data_dir=data_dir,
            db_path=data_dir / "observer.db",
            api_host="127.0.0.1",
            api_port=port,
            run_immediately=True,
        )

        # --- Run 1: start, verify HTTP API + single-instance lock, then shut down cleanly ---
        runtime1 = build_runtime(
            config,
            registry=_make_fake_registry(),
            sources=sources,
            name="observer-run-1",
        )
        task1 = asyncio.create_task(runtime1.arun())

        base_url = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(base_url=base_url, timeout=2.0) as client:
            # Wait for HTTP API to come up and initial poll to complete
            health_data = None
            for _ in range(40):
                try:
                    resp = await client.get("/health")
                    if resp.status_code == 200:
                        data = resp.json()
                        if data["total_observations"] == 1:
                            health_data = data
                            break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.05)

            assert health_data is not None, "Observer HTTP API did not serve polled observation"
            assert health_data["healthy"] is True
            assert health_data["sources"]["acme-careers"]["healthy"] is True

            # Verify single-instance lock rejects a second concurrent instance
            runtime_dup = build_runtime(
                ObserverConfig(
                    data_dir=data_dir,
                    db_path=data_dir / "observer.db",
                    api_host="127.0.0.1",
                    api_port=_find_free_port(),
                    run_immediately=False,
                ),
                registry=_make_fake_registry(),
                sources=sources,
                name="observer-dup",
            )
            with pytest.raises(RuntimeError):
                await runtime_dup.arun()

            # Trigger graceful shutdown
            runtime1.harness.stop()
            await asyncio.wait_for(task1, timeout=5.0)

        assert (data_dir / "status.json").is_file()

        # --- Run 2: restart recovery without immediate re-poll ---
        port2 = _find_free_port()
        config2 = ObserverConfig(
            data_dir=data_dir,
            db_path=data_dir / "observer.db",
            api_host="127.0.0.1",
            api_port=port2,
            run_immediately=False,
        )
        runtime2 = build_runtime(
            config2,
            registry=_make_fake_registry(),
            sources=sources,
            name="observer-run-2",
        )
        task2 = asyncio.create_task(runtime2.arun())

        try:
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port2}",
                timeout=2.0,
            ) as client:
                obs_page = None
                for _ in range(40):
                    try:
                        resp = await client.get("/v1/observations", params={"after_seq": 0})
                        if resp.status_code == 200:
                            obs_page = resp.json()
                            break
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.05)

                assert obs_page is not None
                assert len(obs_page["items"]) == 1
                assert obs_page["items"][0]["seq"] == 1
                assert obs_page["items"][0]["title"] == "Backend Engineer"

                health2 = (await client.get("/health")).json()
                assert health2["healthy"] is True
                assert health2["total_observations"] == 1
                assert health2["sources"]["acme-careers"]["total_items_created"] == 1
        finally:
            runtime2.harness.stop()
            await asyncio.wait_for(task2, timeout=5.0)

    asyncio.run(_run_scenario())
