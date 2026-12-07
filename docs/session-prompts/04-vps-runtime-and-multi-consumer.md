# Session: 04 — VPS Runtime & Multi-Consumer Readiness

**Date:** YYYY-MM-DD *(filled in by the session when work begins)*  
**Status:** `not-started`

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
- 

### Decisions & Why
- 

### Intentional Weirdness
- 

### Discoveries / Open Questions
- 

### Verification
- 
