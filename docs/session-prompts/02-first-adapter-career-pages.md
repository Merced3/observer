# Session: 02 — First Source Adapter (Direct Company Career Pages)

**Date:** 2026-12-07
**Status:** `completed`

## Original Prompt (DO NOT EDIT — preserved for auditability)

> Build Observer's pluggable source adapter interface and implement the first real source adapter for direct company career pages:
>
> 1. Read `AGENTS.md`, `docs/roadmap.md`, and `01-repo-bootstrap-and-core-contract.md`.
> 2. Define a clean, source-neutral `SourceAdapter` protocol/interface and source registry so future adapters (RSS/Atom, news, events, freelance, etc.) can plug in without modifying Observer's core.
> 3. Implement the first adapter for curated direct company career pages (configurable via a simple local config file, not hardcoded). Start with a clean, widely used public career-page format (e.g. Greenhouse/Lever/Ashby public JSON boards or direct HTML) and normalize results strictly into `Observation` records with provenance.
> 4. Wire polling through `automation-harness` scheduling with retry-safe error handling and restart recovery.
> 5. Write offline tests using recorded fixtures proving:
>    - first poll ingests new items;
>    - second poll is idempotent (zero duplicates);
>    - transient HTTP errors do not crash the poller or lose state;
>    - restart resumes cleanly.
> 6. Run one bounded live smoke check against 1–2 real career pages (with user confirmation) and record the outcome.
> 7. Update this session log and `docs/roadmap.md`.

---

## Session Log (Agent-Maintained)

### Status & What Changed
- Defined the pluggable, source-neutral `SourceAdapter` protocol, `SourceConfig`, `SourceRegistry`, `AdapterError` / `TransientAdapterError`, and JSON config loader (`load_sources_config`) in `src/observer/adapters/base.py`.
- Implemented the first real source adapter (`GreenhouseCareerAdapter` in `src/observer/adapters/greenhouse.py`) targeting public Greenhouse JSON career boards, normalizing items strictly into source-neutral `Observation` records with provenance (`adapter`, `board_token`, `board_url`, `fetched_at`) and zero domain-specific fields.
- Added `sources.example.json` and wired `OBSERVER_SOURCES_CONFIG` into `ObserverConfig` (`src/observer/config.py`) and `.env.example`.
- Built `ObservationPoller`, `PollResult`, and `automation-harness` scheduling integration (`register_with_harness`, `build_harness`) in `src/observer/poller.py` with bounded retries on transient errors and crash-safe state preservation.
- Made `ObservationStore` (`src/observer/store.py`) thread-safe (`check_same_thread=False` + `threading.RLock`) after harness integration tests revealed that `automation-harness` runs scheduled jobs on worker threads.
- Added recorded fixture `tests/fixtures/greenhouse_board.json` and offline tests in `tests/test_career_adapter_and_poller.py` proving pluggability, first-poll ingestion, second-poll idempotency, transient HTTP error retry/isolation, and restart recovery via `automation-harness`.

### Decisions & Why
- **Greenhouse public JSON boards first:** Widely used by direct company career pages, requires no auth, exposes stable `id` + `absolute_url` + timestamps, and avoids brittle HTML scraping while keeping the adapter layer pluggable for Lever/Ashby/HTML/RSS later.
- **Stdlib `urllib.request` + injectable `HttpFetcher` + JSON config:** Keeps zero extra third-party runtime dependencies beyond `automation-harness` and makes offline fixture testing deterministic without monkeypatching sockets.
- **Full raw JSON item in `Observation.raw_content`:** Preserves complete source payload (location, departments, description HTML, etc.) for downstream consumers like `opportunity-runner` without leaking job-specific fields into the source-neutral `Observation` contract.

### Intentional Weirdness
- `ObservationStore` uses `sqlite3.connect(..., check_same_thread=False)` guarded by a `threading.RLock()` because `automation-harness` dispatches each scheduled job on a worker thread while the store is constructed on the main thread.

### Discoveries / Open Questions
- Live smoke check against real Greenhouse boards (`stripe` and `anthropic`) confirmed 746 and 674 postings respectively, with exact 0-duplicate idempotency on the second poll (`total_stored=1420`).

### Verification
- `python -m pytest -v` — 14 passed (8 core contract + 6 adapter/poller/harness tests).
- `ruff check src tests` — All checks passed!
- Bounded live smoke check (with user confirmation) against `stripe` and `anthropic` Greenhouse boards into a temp SQLite DB:
  - `stripe`: poll1 (`ok=True, fetched=746, created=746`), poll2 (`ok=True, created=0, updated=746`)
  - `anthropic`: poll1 (`ok=True, fetched=674, created=674`), poll2 (`ok=True, created=0, updated=674`)
  - `total_stored=1420`
