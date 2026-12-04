# ADR 0005 — SLI from raw series with config-driven exclusions

- **Status:** Proposed
- **Date:** 2026-12-04

## Context

The fixtures ship 30 000+ request rows per scenario and several plausible readings. One scenario looks like
a SEV-1 but is entirely canary traffic; another is mesh rate limiting; another counts retries as user
errors. The brief chooses the corrected reading (Section 17) by default and requires every exclusion to be
configurable, auditable and visible in the UI.

## Decision

The indicator is computed from the raw request observations, not from a dashboard aggregate. Exclusions
(canary route, mesh-local rate limit, retried attempt) live in `config/slo.yaml`, each with an id and a
reason. The result is a typed `SliResult` carrying `good`, `total`, `sli`, `error_rate`, both burn windows,
the per-rule excluded count, `sli_without` for each rule, the budget and the tier decisions. Every
evidence-bearing number carries a 14D label (`measured`) and no confidence percentage.

`reading=corrected` is the default in `POST /scenarios/{id}/replay`; `reading=part1` keeps the statement's
original numbers for comparison. Scenario D shows retries: part1 reports a 12 % internal error rate, the
corrected reading reports the failed-attempt rate and the amplification factor.

## Consequences

- The same stored rows can be re-scored when an exclusion or objective changes (additional check 7).
- A judge can click a rule and see exactly how many requests it removed.
- Burn-rate tiering is testable without the model.
- Cost: storing all request rows; the fixture's compact columnar form keeps it practical.

## Alternatives rejected

- Pre-aggregated counters only — cannot re-evaluate exclusions or prove a correction.
- Hard-coded exclusion rules — unauditable and untestable.
- Using the Part I numbers unchanged — B and C would page incorrectly.

Files: `backend/core/collect/`, `backend/core/observe/`, `config/slo.yaml`,
`frontend/src/features/track1/SliPanel.tsx`, `backend/tests/acceptance/test_part1.py`.
