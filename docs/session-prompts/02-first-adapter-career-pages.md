# Session: 02 — First Source Adapter (Direct Company Career Pages)

**Date:** YYYY-MM-DD *(filled in by the session when work begins)*  
**Status:** `not-started`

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
- 

### Decisions & Why
- 

### Intentional Weirdness
- 

### Discoveries / Open Questions
- 

### Verification
- 
