"""R12 Verification hold timer & Scenario M metastable loop breaker (`max_identical_plans`)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from core.config import ConfigBundle
from core.events import EventBase, incident_stream, make_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models.attribution import Attribution
from core.models.plan import Plan


@dataclass
class HoldDecision:
    is_hold: bool
    cause_removed: bool
    symptom_resolved: bool
    still_holding: bool
    hold_minutes_required: float
    held_minutes_elapsed: float
    should_escalate: bool
    reason: str
    identical_plan_count: int


def canonical_plan_signature(plan: Plan | dict[str, Any]) -> str:
    """Order-preserving signature over action names + targets for identical-plan loop detection."""
    actions = plan.actions if isinstance(plan, Plan) else (plan.get("actions") or [])
    pairs = [
        (
            a.action if hasattr(a, "action") else a.get("action"),
            a.target if hasattr(a, "target") else a.get("target"),
        )
        for a in actions
    ]
    blob = json.dumps(pairs, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def count_identical_plans(events: list[EventBase], plan: Plan | dict[str, Any]) -> int:
    sig = canonical_plan_signature(plan)
    count = 0
    for ev in events:
        if ev.type == "plan_proposed":  # type: ignore[attr-defined]
            p = ev.payload.get("plan")
            if p and canonical_plan_signature(p) == sig:
                count += 1
    return count


def _last_execution_ts(events: list[EventBase]) -> datetime | None:
    for ev in reversed(events):
        if ev.type in ("action_executed", "sync_confirmed"):  # type: ignore[attr-defined]
            return ev.ts
    return None


def evaluate_hold(
    *,
    events: list[EventBase],
    plan: Plan,
    attribution: Attribution | None,
    config: ConfigBundle,
    now: datetime,
    symptom_resolved: bool,
    cause_removed: bool,
) -> HoldDecision:
    """
    Evaluate R12 separation (symptom_resolved vs cause_removed) + Scenario M hold & loop breaker:
    - A temporary mitigation (`shed_load`, `circuit_break_single_route`) holds during `hold_minutes` (5m)
      even while `cause_removed=False`.
    - When `count_identical_plans >= config.agent.budgets.max_identical_plans` (default 2) and the root cause
      remains unremoved or metastable retry storm persists on release, escalates rather than looping infinitely.
    """
    req_minutes = float(config.slo.verification.hold_minutes)
    limit = int(config.agent.budgets.max_identical_plans)
    non_esc = [a.action for a in plan.actions if a.action != "escalate"]
    is_hold = bool(non_esc) and all(a in ("shed_load", "circuit_break_single_route") for a in non_esc)

    exec_ts = _last_execution_ts(events) or now
    elapsed = max(0.0, (now - exec_ts).total_seconds() / 60.0)
    identical_count = count_identical_plans(events, plan)

    if not cause_removed and identical_count >= limit and (not is_hold or elapsed >= req_minutes):
        return HoldDecision(
            is_hold=is_hold,
            cause_removed=cause_removed,
            symptom_resolved=symptom_resolved,
            still_holding=False,
            hold_minutes_required=req_minutes,
            held_minutes_elapsed=round(elapsed, 2),
            should_escalate=True,
            reason=(
                f"max_identical_plans ({limit}) reached ({identical_count}) with cause_removed=False; "
                "escalating instead of looping"
            ),
            identical_plan_count=identical_count,
        )

    if is_hold and symptom_resolved and not cause_removed and elapsed < req_minutes:
        return HoldDecision(
            is_hold=True,
            cause_removed=False,
            symptom_resolved=True,
            still_holding=True,
            hold_minutes_required=req_minutes,
            held_minutes_elapsed=round(elapsed, 2),
            should_escalate=False,
            reason=(
                f"symptom mitigated via hold ({elapsed:.1f}/{req_minutes:.0f} min elapsed), "
                "cause_removed=False — maintaining hold before re-check"
            ),
            identical_plan_count=identical_count,
        )

    return HoldDecision(
        is_hold=is_hold,
        cause_removed=cause_removed,
        symptom_resolved=symptom_resolved,
        still_holding=False,
        hold_minutes_required=req_minutes,
        held_minutes_elapsed=round(elapsed, 2),
        should_escalate=(not cause_removed and elapsed >= req_minutes and identical_count >= limit),
        reason="hold check complete",
        identical_plan_count=identical_count,
    )


def escalate_on_loop_limit(
    *,
    incident_id: str,
    run_id: str | None,
    current_state: State,
    config: ConfigBundle,
    now: datetime,
    reason: str,
) -> tuple[State, list[EventBase]]:
    stream = incident_stream(incident_id)
    cmd = (
        Command.ESCALATE
        if current_state == State.AWAITING_APPROVAL
        else (Command.RECOVERY_FAILED_TWICE if current_state == State.VERIFYING else Command.CANNOT_PROCEED)
    )
    new_state, tr = transition(
        current_state,
        cmd,
        TransitionContext(
            incident_id=incident_id,
            run_id=run_id,
            actor="safety-chain",
            role="system",
            decision_source="rule_decided",
            config_snapshot_id=config.snapshot_id,
            reason=reason,
        ),
    )
    esc_ev = make_event(
        "incident_escalated",
        stream,
        {
            "run_id": run_id,
            "incident_id": incident_id,
            "reason": reason,
            "note": reason,
            "config_snapshot_id": config.snapshot_id,
        },
        actor="safety-chain",
        role="system",
        decision_source="rule_decided",
        config_snapshot_id=config.snapshot_id,
        ts=now,
    )
    return new_state, [*tr, esc_ev]
