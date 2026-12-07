# Session: 03 — Consumption Boundary & Source Health

**Date:** YYYY-MM-DD *(filled in by the session when work begins)*  
**Status:** `not-started`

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
- 

### Decisions & Why
- 

### Intentional Weirdness
- 

### Discoveries / Open Questions
- 

### Verification
- 
