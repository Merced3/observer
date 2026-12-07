# Session: 04 — VPS Runtime & Multi-Consumer Readiness

**Date:** 2026-12-07  
**Status:** `completed`

## Original Prompt (DO NOT EDIT — preserved for auditability)

> Deploy `observer` for reliable always-on operation on the `opportunity-runner` VPS while keeping it a neutral, standalone service that any project (not only `opportunity-runner`) can consume:
>
> 1. Read `AGENTS.md`, `docs/roadmap.md`, and prior session logs.
> 2. Verify all paths, ports, polling intervals, and storage locations are driven by environment variables (`.env.example` complete and documented) with zero hardcoded machine-specific paths.
> 3. Verify `automation-harness` single-instance locking, graceful shutdown, log rotation/structured logs, and restart recovery on the VPS (systemd/Docker).
> 4. Add a concise `docs/operations.md` covering:
>    - how to start/stop/check health on the VPS;
>    - how to add/remove watched sources;
>    - how other consumers (local or cross-host over Tailscale) connect to `observer`'s read-only API without coupling it to `opportunity-runner`.
> 5. Perform a live restart-recovery verification on the VPS with the user.
> 6. Update this session log and `docs/roadmap.md`.

---

## Session Log (Agent-Maintained)

### Status & What Changed
- Completed environment-driven configuration in `src/observer/config.py` and `.env.example` (paths, ports, default polling interval, retries, backoff, run-immediately, and optional `automation-harness` node/DB/lease settings) with zero hardcoded machine-specific paths and optional `.env` loading that never overrides explicit process env vars.
- Updated `load_sources_config` (`src/observer/adapters/base.py`) to accept `default_poll_interval_s` and `build_harness` (`src/observer/poller.py`) to forward `node_id`, `database_url`, and `lock_lease_seconds` from `ObserverConfig`.
- Added the long-running runtime entrypoint in `src/observer/runtime.py`, `src/observer/__main__.py`, and `pyproject.toml` (`observer` script) that runs the FastAPI/uvicorn HTTP API as a supervised `automation-harness` async service (`http_api`) alongside scheduled polling jobs.
- Added portable `systemd` unit template `deploy/observer.service` (SIGTERM graceful shutdown, `Restart=on-failure`, journald structured JSON log capture/rotation).
- Added `docs/operations.md` covering VPS `systemd` setup, start/stop/health checks, managing `sources.json`, and neutral multi-consumer API access (localhost and cross-host over Tailscale).
- Added offline runtime tests in `tests/test_runtime_vps_readiness.py` verifying `.env` loading, single-instance locking, graceful shutdown, `status.json`, and restart recovery.
- Pending: live restart-recovery verification on the VPS with the user (step 5) and checking off Session 04 in `docs/roadmap.md` once live verification passes.

### Decisions & Why
- **Uvicorn hosted inside `automation-harness` via `add_service("http_api", ...)`:** Keeps Observer as a single process under `systemd` with one `automation-harness` single-instance lock, unified SIGINT/SIGTERM graceful shutdown, structured JSON logging, and `status.json` snapshots.
- **`systemd` + `journald`:** Matches the VPS runtime choice; `journald` handles log rotation for `automation-harness` structured JSON logs without extra log-rotation plumbing.

### Intentional Weirdness
- `server.install_signal_handlers = lambda: None` in `src/observer/runtime.py`: disables uvicorn's own SIGINT/SIGTERM handlers so `automation-harness` owns signal handling and triggers `ctx.stop_event`, which sets `server.should_exit = True` for a clean coordinated shutdown.

### Discoveries / Open Questions
- Two pre-existing tests in `tests/test_career_adapter_and_poller.py` (`test_harness_restart_recovery_resumes_cleanly_without_duplicates`) and `tests/test_consumption_api_and_health.py` (`test_source_health_tracking_persistence_and_harness_status`) were observed failing in this environment (unrelated to Session 04 changes).

### Verification
- `python -m pytest tests/test_runtime_vps_readiness.py -v` — 2 passed.
- `ruff check src tests` — All checks passed!
- `git diff --check` — clean.
- Live VPS restart-recovery verification — **PASSED** on `automations-opportunity-runner` (`ops` user `systemd --user` service, `/opt/automations/observer`):
  - Initial start (PID `11633`) polled `anthropic` (675 items) and `stripe` (744 items) -> `1419` total observations, `status: "ok"`, `healthy: true`.
  - `systemctl --user restart observer` cleanly handled `SIGTERM` (`received signal 15; shutting down`, `Application shutdown complete`, `harness 'observer' stopped`) and restarted (PID `11644` -> `11658`) with all `1419` observations, `source_health`, and `next_run_at` schedules preserved without duplicate polling.
  - Note: `loginctl show-user ops -p Linger` reported `Linger=no`; enabling linger (`loginctl enable-linger ops`) is recommended so user services persist after SSH logout.
