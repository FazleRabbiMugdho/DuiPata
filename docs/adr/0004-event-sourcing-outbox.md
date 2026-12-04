# ADR 0004 — Event sourcing + transactional outbox on PostgreSQL

- **Status:** Proposed
- **Date:** 2026-12-04

## Context

Judges replay incidents, kill the worker and an API instance mid-action, and expect no lost or duplicated
action. The UI polls every 2 s; two API instances and a worker share state. The audit trail must explain
every state change and every refusal.

## Decision

Every state change is a typed `DomainEvent` appended to a per-incident (or per-run/platform) stream through
`core/lifecycle.py`, with optimistic concurrency on the stream head. When a stage needs follow-up work it
appends an outbox row **in the same transaction** (`append_batch`). The worker claims rows with
`FOR UPDATE SKIP LOCKED`, a 30 s lease and a 5-attempt cap; handlers are idempotent by
`idempotency_key`. API requests that mutate are idempotent through the same ledger and echo
`Idempotent-Replay`.

Read models (`incidents_view`, `plans_view`, …) are projections rebuilt from events by
`core/projections.py`; the SQLite test store implements the same interface. The UI reads projections, never
recomputes state itself.

## Consequences

- A killed worker resumes the same row; a duplicate delivery is a no-op.
- A killed API instance leaves the other instance serving through the load balancer.
- Every incident can be replayed event by event, and the projection can be rebuilt after a bug.
- Cost: events are append-only (storage grows), and schema changes need an event version story.

## Alternatives rejected

- Mutable rows with direct updates — loses history and cannot prove "no action was lost".
- In-memory queue — no durability across a worker kill.
- Two writes without a transaction — an event can exist without its follow-up work.

Files: `backend/core/events.py`, `backend/core/lifecycle.py`, `backend/core/projections.py`,
`backend/adapters/store/`, `backend/worker/main.py`, `backend/migrations/001_init.sql`.
