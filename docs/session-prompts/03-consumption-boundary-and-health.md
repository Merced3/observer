# Session: 03 — Consumption Boundary & Source Health

**Date:** 2026-12-07  
**Status:** `completed`

## Original Prompt (DO NOT EDIT — preserved for auditability)

> Expose Observer's consumption boundary for downstream consumers (starting with `opportunity-runner`) and add source health visibility:
>
> 1. Read `AGENTS.md`, `docs/roadmap.md`, and prior session logs.
> 2. Design and implement the smallest practical consumption boundary (e.g., a local FastAPI pull/cursor HTTP API or documented read interface — choose the simplest durable option and record an ADR in `docs/decisions/` if warranted) that lets consumers:
>    - fetch observations strictly in order after a cursor/timestamp;
>    - filter by `source_type` or `source_id` without baking in domain semantics;
>    - replay from a cursor safely without mutating Observer's state.
> 3. Document the consumer contract in `docs/api.md` so `opportunity-runner` can integrate against it without touching Observer's SQLite database directly.
> 4. Add source health tracking (last success, last error, consecutive failures, item counts) surfaced through `automation-harness` status snapshots and a `/health` endpoint.
> 5. Add offline tests covering cursor pagination, filtering, empty/error states, and health reporting.
> 6. Update this session log and `docs/roadmap.md`.

---

## Session Log (Agent-Maintained)

### Status & What Changed
- Added read-only cursor/timestamp pagination (`ObservationStore.fetch_after`, `get_sequenced`) and persistent per-source health tracking (`source_health` SQLite table, `record_poll_health`, `get_source_health`, `list_source_health`) in `src/observer/store.py` and `src/observer/models.py` (`SequencedObservation`, `ObservationPage`, `SourceHealth`).
- Wired `ObservationPoller.poll_source()` to persist per-source health metrics on every poll attempt (success or failure), registered a `sources` health check with `automation-harness`, and added `build_status_snapshot()` in `src/observer/poller.py`.
- Implemented the local read-only FastAPI consumption boundary (`src/observer/api.py`) exposing `GET /v1/observations`, `GET /v1/observations/{observation_id}`, and `GET /health`.
- Added `OBSERVER_API_HOST` / `OBSERVER_API_PORT` to `ObserverConfig` (`src/observer/config.py`) and `.env.example`, and declared `fastapi` + `uvicorn` in `pyproject.toml`.
- Recorded ADR `docs/decisions/0001-http-cursor-consumption-boundary.md` and documented the consumer contract in `docs/api.md`.
- Added offline tests in `tests/test_consumption_api_and_health.py` covering cursor pagination, safe replay, `since` / `source_type` / `source_id` filtering, empty & error states, persistent source health transitions, and `automation-harness` status snapshots.

### Decisions & Why
- **Local FastAPI HTTP pull/cursor API over direct SQLite reads (ADR 0001):** Keeps consumers decoupled from Observer's internal SQLite schema and WAL files, lets each consumer own its own `after_seq` cursor for zero-mutation replay, and stays VPS-portable.
- **Persistent `source_health` table in SQLite:** Storing per-source health metrics alongside `observations` ensures failure counts, `last_success_at`, `last_error`, and item totals survive process restarts and are immediately visible to both `/health` and `automation-harness` health checks.
- **HTTP 200 on `/health` for both `"ok"` and `"degraded"`:** Allows monitoring and consumers to inspect per-source degradation without mistaking a single failing external source for a crashed Observer process.

### Intentional Weirdness
- None.

### Discoveries / Open Questions
- `fastapi`, `uvicorn`, and `httpx` were already available in the Python 3.13 environment, so `TestClient` works offline with zero extra network setup.

### Verification
- `python -m pytest -v` — 19 passed (8 core contract + 6 adapter/poller + 5 consumption API & health tests).
- `ruff check src tests` — All checks passed!
- `git diff --check` — clean. 
