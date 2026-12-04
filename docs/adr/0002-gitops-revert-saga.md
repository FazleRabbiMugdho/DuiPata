# ADR 0002 — Remediation through Git revert PRs as a Saga

- **Status:** Proposed
- **Date:** 2026-12-04

## Context

The broken object in most scenarios is a GitOps-managed resource. DuiPata must propose and, after
approval, apply a fix. If it patches the cluster directly it fights Argo CD/Flux, which will reconcile the
change back; a naive `git revert` can also undo a later `EMERGENCY-` commit on the same object.

## Decision

Remediation is a `simulated` adapter by default and a `git_pr` adapter for live demos. A plan action is a
field-level change (`file`, `field`, `from`, `to`) on the exact revision that caused the incident, opened as
a revert PR. The execution is a Saga: each step (branch, commit, PR, merge wait, verify) has a compensating
step and an idempotency key; a partially applied saga is resumed or compensated, never repeated.

Before proposing, the safety chain checks controller semantics: a deny sync window means self-heal will not
fight the fix; a Flux-style slow controller means the revert may be silently undone; an `EMERGENCY-` commit
after the culprit must not be reverted blindly. The change record (Git, GitOps, Kubernetes audit, feature
flag) is searched field-by-field, so the fix targets one field, not the whole file.

## Consequences

- DuiPata never holds cluster credentials for mutation; Git is the only write path.
- Every action is reviewable as a PR and attributable to a human approver.
- Verification waits for the controller to sync, then reads the SLI again; if the object changed underneath,
  the saga stops and escalates.
- Cost: slower than a direct patch and requires controller-specific rules in config.

## Alternatives rejected

- `kubectl patch` — starts a reconciliation fight and hides the change from review.
- Whole-file revert — destroys unrelated later changes, including emergency mitigations.
- Fire-and-forget PR — no verification and no compensating path.

Files: `backend/core/saga/`, `backend/adapters/remediation/`, `config/safety_chain.yaml`,
`config/ladder.yaml`, `frontend/src/features/track3/PlanSafety.tsx`.
