# Observer

**Status:** proposed future project; architecture only. No implementation or deployment is approved by this document.

**Working name:** `observer`. The name is useful and currently worth keeping, but neither the name nor any design in this folder is set in stone. Most boundaries here are working hypotheses. If research, an existing project, operational evidence, or a better idea improves the long-term fit, change the design rather than preserving this document.

The original stream-of-thought notes are preserved in [`README-human-wrote.md`](README-human-wrote.md). This README is the current organized interpretation, not a replacement for that source material. The ecosystem-wide rationale is in [`Automations/OVERVIEW.md`](../../../OVERVIEW.md).

## Purpose

Observer is the neutral sensory and ingestion layer for external information. It sees and preserves what happened so that other systems can decide what it means and what, if anything, to do.

It may observe job postings, company career pages, market news, events, freelance work, or sources not yet imagined. An item observed by Observer is not automatically an opportunity, a recommendation, or a command to act.

```text
Sources -> Observer -> Observations -> evaluation -> human/domain execution
```

## Ownership

Observer owns:

- source adapters, polling, and source-specific retrieval;
- normalization into a source-neutral `Observation` contract;
- deduplication and stable identity across repeated ingestion;
- publication/retrieval timestamps and source provenance;
- durable raw content or a deliberate reference to it;
- retry-safe ingestion, restart recovery, and source health;
- delivery of observations to downstream consumers through a documented boundary.

Observer does not own:

- deciding whether an observation is relevant to the user;
- classifying something as worth pursuing;
- personal goals, the personal context model, or an “avatar”;
- job, trading, event, or other domain-specific policy;
- choosing an execution adapter;
- resumes, applications, trades, registrations, or other external actions;
- an unfiltered Discord notification feed.

This follows the repository-wide rule that shared machinery moves information but does not decide what it means.

## Existing prototype

The previous implementation lived at `Merced3/observer-bot` (now renamed to [`Merced3/observer`](https://github.com/Merced3/observer), with the legacy prototype preserved at tag `legacy/v1.4-discord-bot`). Its useful source-fetching ideas and history are retained in git history, but its architecture is not a constraint.

The new implementation should use:

- `automation-harness` for lifecycle, scheduling, persistence-related runtime mechanics, and recovery;
- `discord-hub` for any Discord delivery or interaction, with no second bot token or Discord library in Observer;
- application-owned evaluation downstream rather than Observer-owned relevance rules.

There is no requirement to preserve the old code structure, storage format, source configuration, or public interface.

## Activation and repository connection

Observer remains in `projects-for-the-future/` while it is design-only. When implementation begins:

1. Preserve these planning notes and the original human-written source.
2. Move Observer to `projects/observer` as an active project.
3. Connect the existing `observer-bot` GitHub history/repository rather than creating a disconnected history without consideration.
4. Prefer one standalone project repository at `projects/observer`, not a nested repository or copied `.git` directory inside this planning folder.
5. Establish the new architecture before porting individual fetchers. Reuse code selectively rather than porting everything by default.

The exact Git migration method is an implementation-time decision; this document does not authorize moving or rewriting the repository now.

## Initial contract hypothesis

A minimal observation might contain:

```text
Observation
  id
  source_type
  source_id
  external_id
  canonical_url
  observed_at
  published_at
  title
  raw_content
  content_hash
  provenance
```

This is intentionally incomplete. Add fields only when a real consumer needs them. In particular, do not add job, stock, or opportunity-scoring fields to make one consumer convenient.

## First implementation slice

Start with ingestion reliability, not intelligence:

1. Support one useful source type end to end.
2. Persist observations with provenance.
3. Prove idempotent repeated polling and restart recovery.
4. Expose the smallest practical consumption boundary.
5. Let one real consumer evaluate observations and record whether the contract is sufficient.

Do not begin by rebuilding the old Discord firehose. Persistence and useful downstream selection are more important than posting volume.

## Open decisions

- Push callbacks, pull queries, durable streams, or some combination for consumers?
- What raw content belongs in Observer versus immutable shared/archive storage?
- Which source types justify the first adapters?
- How are changed and removed source items represented?
- Which identity/deduplication rules are genuinely source-neutral?
- When does a second consumer prove that an ingestion mechanism should be shared?

These are deliberately open. The long-term boundary matters more than guessing all answers now.
