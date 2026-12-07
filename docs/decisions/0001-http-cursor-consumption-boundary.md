# ADR 0001: Local Read-Only HTTP Cursor/Pull Consumption Boundary

**Date:** 2026-12-07  
**Status:** Accepted

## Context

Downstream consumers (starting with `opportunity-runner`) need to read normalized `Observation` records from Observer reliably, in order, and with safe replay after restarts.

Two options were considered:
1. **Direct SQLite reads:** Consumers open Observer's SQLite database file directly.
2. **Local read-only HTTP pull/cursor API:** Observer exposes a minimal FastAPI HTTP API (`GET /v1/observations`, `GET /v1/observations/{id}`, `GET /health`) bound to `127.0.0.1` by default.

## Decision

Expose a **local, read-only FastAPI HTTP pull/cursor API** backed by `ObservationStore`'s monotonic `seq` column.

## Rationale

- **Clean ownership boundary:** Consumers never couple to Observer's internal SQLite schema, WAL files, or file paths. Observer can evolve its storage (or migrate to a shared archive on a VPS) without breaking consumers.
- **Zero-mutation replay:** Consumers own their own cursor (`after_seq`). Observer remains stateless with respect to consumers, so multiple independent consumers can read and replay at their own pace without interfering with each other.
- **VPS portability:** Works identically on localhost on the home PC and behind a loopback/reverse-proxy setup on a VPS.
- **Minimal footprint:** FastAPI + uvicorn are lightweight, standard Python tools with first-class offline testing via `TestClient`.

## Consequences

- Downstream consumers integrate against the HTTP contract documented in `docs/api.md` rather than importing `observer.store` or reading `observer.db`.
- Push/webhook delivery and consumer-side cursor storage inside Observer are intentionally out of scope.
