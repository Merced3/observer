# Observer Roadmap

This roadmap tracks the milestones to take **observer** from design-only to a
reliable, source-agnostic ingestion service running always-on on a VPS
(co-located with `opportunity-runner` as a shared, neutral service).

Each milestone maps to a dedicated session prompt in `docs/session-prompts/`.
Update this file as capabilities ship and link the completed session logs.

## Phase 1: Foundation & Core Ingestion

- [x] **Session 01 — Repo Bootstrap & Core Contract**
  ([`01-repo-bootstrap-and-core-contract.md`](session-prompts/01-repo-bootstrap-and-core-contract.md))
  - Connect `projects/observer` to `Merced3/observer` (formerly `observer-bot`, clean architectural reboot while keeping repo continuity).
  - Scaffold Python package wired to `automation-harness`.
  - Define the source-neutral `Observation` contract, SQLite persistence, and idempotent deduplication.

- [x] **Session 02 — First Source Adapter (Direct Company Career Pages)**
  ([`02-first-adapter-career-pages.md`](session-prompts/02-first-adapter-career-pages.md))
  - Define the pluggable source adapter interface so future sources (RSS, news, events, freelance, etc.) drop in cleanly.
  - Implement the first adapter for curated direct company career pages with provenance, retry-safe polling, and restart recovery.
  - Prove offline with fixture-based tests and a bounded live smoke check.

- [x] **Session 03 — Consumption Boundary & Source Health**
  ([`03-consumption-boundary-and-health.md`](session-prompts/03-consumption-boundary-and-health.md))
  - Expose the smallest practical consumption boundary (cursor/pull API) for downstream consumers like `opportunity-runner`.
  - Add source health tracking, failure backoff, and status snapshots.

## Phase 2: Always-On Operation (VPS)

- [x] **Session 04 — VPS Runtime & Multi-Consumer Readiness**
  ([`04-vps-runtime-and-multi-consumer.md`](session-prompts/04-vps-runtime-and-multi-consumer.md))
  - Deploy long-running operation on the `opportunity-runner` VPS via `automation-harness` (systemd/Docker).
  - Verify restart recovery, clean shutdown, and neutral multi-consumer API access (not gated to `opportunity-runner`).

- [x] **Session 05 — Rich Observation Fields (Location & Descriptions) & Broader Sources**
  ([`05-rich-sources-location-and-descriptions.md`](session-prompts/05-rich-sources-location-and-descriptions.md))
  - Add structured `location` (`city`, `state`, `country`, `work_mode`) and clean `summary` fields to `Observation` and `GET /v1/observations` with in-place SQLite migration.
  - Add pluggable neutral adapters (`rss`, `reddit`, `hackernews`, `json_feed`) and disable corporate Greenhouse boards by default in live VPS config.

## Future / Deferred (only after Phase 1–2 prove value)

- Additional source adapters (RSS/Atom, market/news feeds, events, freelance/communities).
- Change/removal tracking for updated or closed postings.
- Shared archive storage if raw payloads outgrow local SQLite.
- **Decoupled user-communication boundary:** If Observer ever needs to notify or ask the owner something (e.g., broken source alerts), keep the notification interface channel-agnostic so `discord-hub`, native CLI/local UI, or future channels can plug in independently.
