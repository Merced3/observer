# Session: 01 — Repo Bootstrap & Core Contract

**Date:** 2026-12-07
**Status:** `completed`

## Original Prompt (DO NOT EDIT — preserved for auditability)

> Bootstrap the `observer` repository and build its source-neutral core:
>
> 1. Read `README.md`, `README-wrote-by-human.md`, `AGENTS.md`, and `docs/roadmap.md`.
> 2. Connect `projects/observer` to the existing GitHub repo `https://github.com/Merced3/observer-bot`. Inspect what is currently in `observer-bot`, and propose a clean-slate architectural reboot (e.g., archiving or tagging the legacy code before clearing it, while preserving our planning docs and `AGENTS.md`). Ask for approval before rewriting or deleting anything in git.
> 3. Scaffold the Python project (`pyproject.toml`, `src/observer/`, `tests/`, `.env.example`, `.gitignore`) wired to the sibling `automation-harness` package.
> 4. Implement the source-neutral `Observation` data model (no job/stock/scoring fields) and SQLite persistence with:
>    - stable identity & deduplication (`source_type`, `source_id`, `external_id` / `content_hash`);
>    - publication and retrieval timestamps + provenance;
>    - idempotent upsert/insert behavior on repeated ingestion.
> 5. Add offline unit tests proving persistence, deduplication, and idempotency across simulated restarts.
> 6. Update this session log and `docs/roadmap.md` when complete.

---

## Session Log (Agent-Maintained)

### Status & What Changed
- Connected `projects/observer` to `https://github.com/Merced3/observer.git` (renamed from `observer-bot`) as a standalone git repo.
- Tagged the legacy Discord-bot prototype (`880abf4`) as `legacy/v1.4-discord-bot` and pushed the tag to GitHub, then prepared a clean-slate architectural reboot on `main` preserving `README.md`, `docs/owner-notes.md` (originally `README-wrote-by-human.md`), `AGENTS.md`, and `docs/`.
- Scaffolded the Python package (`pyproject.toml`, `.gitignore`, `.env.example`, `src/observer/`, `tests/`) wired to the sibling `automation-harness` package.
- Implemented the source-neutral `Observation` contract (`src/observer/models.py`), env-driven config (`src/observer/config.py`), and SQLite persistence (`src/observer/store.py`) with deterministic identity, deduplication, provenance, and idempotent upsert behavior.
- Added offline unit tests (`tests/test_core_contract.py`) proving deterministic identity, UTC enforcement, deduplication, and idempotent persistence across simulated restarts.

### Decisions & Why
- **Clean-slate reboot via tag + normal commit on `main`:** Tagging `880abf4` as `legacy/v1.4-discord-bot` keeps the old fetchers and history easily accessible on GitHub without force-pushing or cluttering the new `main` tree.
- **Deterministic `dedupe_key` and `id`:** Anchors identity on `(source_type, source_id, external_id)` when `external_id` is present, falling back to `(source_type, source_id, content_hash)` otherwise. Deriving `id` (`obs_<32-hex>`) from `dedupe_key` guarantees stable identity across restarts before even hitting SQLite.
- **`seq INTEGER PRIMARY KEY AUTOINCREMENT` in SQLite:** Added alongside the unique `id` column so Session 03's cursor/pull consumption boundary can paginate cleanly without a schema rewrite.
- **Strict timezone-aware UTC datetimes:** `ensure_utc` rejects naive datetimes to prevent silent local-time drift when moving between home PC and VPS.

### Intentional Weirdness
- None yet.

### Discoveries / Open Questions
- `automation-harness` is already installed editable in the Python 3.13 environment and imports cleanly alongside `observer`.
- Change/removal tracking (when an existing `external_id` changes content) is currently handled by refreshing mutable fields while preserving `id` and `first_observed_at`; full change-history tracking remains deferred to Phase 2+.

### Verification
- `python -m pip install -e . --no-deps` — succeeded.
- `python -m pytest -v` — 8 passed in 0.15s.
- `ruff check src tests` — All checks passed!
