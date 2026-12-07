# AGENTS.md — orientation for AI sessions

You are working on **observer**, the neutral sensory and ingestion layer for
external information. Observer watches external sources, normalizes what it
sees into a source-neutral `Observation` contract, persists it with provenance,
and exposes it to downstream consumers (such as `opportunity-runner`).

Read `README.md`, `docs/owner-notes.md` (human-maintained notes), `docs/roadmap.md`, and any active doc in
`docs/session-prompts/` before planning changes.

## Approval boundary

When the user asks for a plan, says "before creating/changing anything," or
instructs you to present a plan first:

1. Inspect read-only information needed for the plan.
2. Present the complete plan.
3. Stop and wait for explicit approval.
4. Do not treat presenting the plan as approval to implement it.

## Non-negotiable design principles

1. **Neutral ingestion, not intelligence.** Observer sees and preserves what
   happened. It never decides whether an observation is relevant to the user,
   never scores opportunities, and never encodes job, trading, or personal
   policy.
2. **Source-agnostic core.** The core `Observation` contract, storage, and
   consumption boundary must stay source-neutral. Source-specific logic lives
   strictly inside pluggable adapters so new source types can be added without
   changing the core.
3. **Reliability before volume.** Prove idempotent polling, deduplication,
   provenance, and restart recovery before adding more sources. Do not rebuild
   an unfiltered Discord firehose.
4. **Harness-embedded, not harness-supervised.** Use `automation-harness`
   (sibling repo) for lifecycle, single-instance locking, scheduling,
   structured logs, and status snapshots. Do not re-implement those mechanics.
5. **No Discord code here.** Observer does not import `discord` or own a bot
   token. If any operational alert ever needs Discord, route it through
   `discord-hub`.
6. **VPS-portable by design.** Observer will run on the owner's home PC first
   and move to a shared or dedicated VPS later. Keep all paths, state, and
   credentials configurable via environment variables with no machine-specific
   assumptions.

## Safety and privacy

- Never read or print `.env`.
- Never commit secrets, tokens, logs, or runtime SQLite databases.
- Respect source terms, rate limits, and polite polling intervals.
- Only edit `observer` in this session. Sibling repos (`automation-harness`,
  `discord-hub`, `opportunity-runner`, `personal-context`, etc.) are read-only
  references.

## Living documentation & session logs (always do this)

Documentation is built *as the project evolves*, not as an afterthought.

1. **Know your destination doc:** While working, if you know which Markdown file
   should record your work (e.g., an active file in `docs/session-prompts/`),
   keep it **updated as you go**.
2. **If you don't know where to log, ask:** If no destination MD file is clear,
   ask the user where to record updates. If the user says "none", skip logging.
3. **Never edit the original prompt:** In `docs/session-prompts/*.md`, the
   session title and prompt form the top half of the file and are preserved
   verbatim for auditability. Only write in the updates section below it.
   Use `docs/session-prompts/_template.md` when creating a new session prompt.
   When a dedicated session actually begins executing a prompt, that session is
   responsible for filling in the current date (`YYYY-MM-DD`) in `**Date:**`
   and updating `**Status:**`.
4. **Update `docs/roadmap.md` when capabilities ship:** When a planned item is
   implemented and verified, check it off in `docs/roadmap.md` and link to the
   session prompt(s) that built it.
5. **Create ADRs only when warranted (`docs/decisions/`):** Don't create an ADR
   folder preemptively. When a durable architectural choice or contract-level
   trade-off comes up, create `docs/decisions/` and record it as
   `0001-<slug>.md`.
6. **Write the *why*, not just the *what*:** Assume the reader does not have
   this session's context. Record:
   - current status and what changed;
   - discoveries, forks in the road, and decisions made;
   - **intentional weirdness** — anything that looks unusual on purpose, and
     *why* it's that way, so future sessions don't mistake it for a bug.

## Testing and verification

- Keep the default test suite offline using recorded fixtures / fake HTTP
  responses. Never hit live external sites in automated unit tests.
- Run tests, linter, and `git diff --check` before committing.
- Commit and push only after the milestone's acceptance check passes.
