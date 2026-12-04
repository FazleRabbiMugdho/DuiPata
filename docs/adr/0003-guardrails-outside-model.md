# ADR 0003 — Guardrails and the safety chain enforced outside the model

- **Status:** Proposed
- **Date:** 2026-12-04

## Context

The model reads telemetry that can contain injected instructions (`scenario Q` and scenario `R` ship them
deliberately). A system prompt saying "never do anything dangerous" is not a control: the model can be
talked out of it, and the audit trail would show only its output.

## Decision

Model output is untrusted input. It passes five code layers before an action exists:

1. **Schema** — structured output validated against the typed plan model; malformed output is rejected.
2. **Evidence** — every cited ID must already exist in the store for this run; invented IDs are rejected.
3. **Policy** — the action must be on the configured ladder and inside the allowed targets/arguments.
4. **Safety chain** — `human_recency`, `controller_conflict`, `approval`, `blast_radius`, `idempotency`,
   `kill_switch`, `reversibility`, `budget` run in code, in that order, each returning a typed verdict.
5. **Budget** — a per-incident agent budget stops loops; exhaustion escalates with the trajectory.

A refusal is an event (`action_refused`, `plan_blocked`) naming the layer and reason. Injection text found
in telemetry is flagged (`injection_flagged`) and never reaches the action path. Approval is a human event;
a timeout escalates, it never auto-approves. The kill switch forces L0.

## Consequences

- Model quality changes the proposal, never the authority.
- Every refusal is explainable and testable without the model (`scenario R` maps each canned fault to its
  expected guard).
- Cost: the plan schema and ladder must stay in sync with the adapters; contract tests cover both.

## Alternatives rejected

- Prompt-only guardrails — unverifiable and bypassable by injected telemetry.
- Let the model choose the action — violates "model output never decides an action".
- Post-hoc filtering of executed actions — the side effect already happened.

Files: `backend/core/plan/`, `backend/core/safety/`, `config/safety_chain.yaml`, `config/ladder.yaml`,
`backend/tests/acceptance/test_part2.py`.
