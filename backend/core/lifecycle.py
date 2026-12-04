"""State pattern (§9). TRANSITIONS[(state, command)] is the only way a status changes.

Anything else raises InvalidTransition (409). `escalate` (AWAITING_APPROVAL -> ESCALATED) is the one
addition to the §2.5 diagram: it is the human 'escalate' decision of POST /approvals.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .events import EventBase, incident_stream, make_event
from .models.errors import Forbidden, InvalidTransition, VerificationRequired


class State(StrEnum):
    DETECTED = "DETECTED"
    ATTRIBUTING = "ATTRIBUTING"
    ATTRIBUTED = "ATTRIBUTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    PLANNING = "PLANNING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    RESOLVED = "RESOLVED"
    ESCALATED = "ESCALATED"


class Command(StrEnum):
    START_ATTRIBUTION = "start_attribution"
    ATTRIBUTE = "attribute"
    DECLINE = "decline"
    REVIEWER_INPUT = "reviewer_input"
    PLAN = "plan"
    NEEDS_APPROVAL = "needs_approval"
    AUTO_ALLOWED = "auto_allowed"
    APPROVE = "approve"
    REJECT = "reject"
    ESCALATE = "escalate"
    APPROVAL_TIMEOUT = "approval_timeout"
    COMPLETE = "complete"
    VERIFIED = "verified"
    NOT_RECOVERED = "not_recovered"
    REFUSE = "refuse"
    CANNOT_PROCEED = "cannot_proceed"
    RECOVERY_FAILED_TWICE = "recovery_failed_twice"
    HUMAN_RESUME = "human_resume"
    CLOSE = "close"
    REOPEN = "reopen"


S, C = State, Command
TRANSITIONS: dict[tuple[State, Command], State] = {
    (S.DETECTED, C.START_ATTRIBUTION): S.ATTRIBUTING,
    (S.ATTRIBUTING, C.ATTRIBUTE): S.ATTRIBUTED,
    (S.ATTRIBUTING, C.DECLINE): S.NEEDS_REVIEW,
    (S.NEEDS_REVIEW, C.REVIEWER_INPUT): S.ATTRIBUTING,
    (S.ATTRIBUTED, C.PLAN): S.PLANNING,
    (S.PLANNING, C.NEEDS_APPROVAL): S.AWAITING_APPROVAL,
    (S.PLANNING, C.AUTO_ALLOWED): S.EXECUTING,
    (S.AWAITING_APPROVAL, C.APPROVE): S.EXECUTING,
    (S.AWAITING_APPROVAL, C.REJECT): S.NEEDS_REVIEW,
    (S.AWAITING_APPROVAL, C.ESCALATE): S.ESCALATED,
    (S.AWAITING_APPROVAL, C.APPROVAL_TIMEOUT): S.ESCALATED,
    (S.EXECUTING, C.COMPLETE): S.VERIFYING,
    (S.VERIFYING, C.VERIFIED): S.VERIFYING,  # awaits human closure
    (S.VERIFYING, C.CLOSE): S.RESOLVED,
    (S.VERIFYING, C.NOT_RECOVERED): S.PLANNING,
    (S.PLANNING, C.REFUSE): S.ESCALATED,
    (S.EXECUTING, C.REFUSE): S.ESCALATED,
    (S.PLANNING, C.CANNOT_PROCEED): S.ESCALATED,
    (S.EXECUTING, C.CANNOT_PROCEED): S.ESCALATED,
    (S.ATTRIBUTING, C.CANNOT_PROCEED): S.ESCALATED,
    (S.VERIFYING, C.RECOVERY_FAILED_TWICE): S.ESCALATED,
    (S.ESCALATED, C.HUMAN_RESUME): S.PLANNING,
    (S.RESOLVED, C.REOPEN): S.ATTRIBUTING,
}

# Extra events a command emits besides state_changed (when the state actually changes).
_EXTRA_EVENTS: dict[Command, tuple[str, ...]] = {
    C.APPROVAL_TIMEOUT: ("approval_timed_out", "incident_escalated"),
    C.ESCALATE: ("incident_escalated",),
    C.REFUSE: ("incident_escalated",),
    C.CANNOT_PROCEED: ("incident_escalated",),
    C.RECOVERY_FAILED_TWICE: ("incident_escalated",),
    C.HUMAN_RESUME: ("incident_resumed",),
    C.REOPEN: ("incident_reopened",),
    C.VERIFIED: ("recovery_verified",),
    C.CLOSE: ("incident_resolved",),
    C.NOT_RECOVERED: ("verification_failed",),
}
CLOSER_ROLES = frozenset({"sre-oncall"})


@dataclass
class TransitionContext:
    incident_id: str
    run_id: str | None = None
    actor: str = "system"
    role: str = "system"
    decision_source: str = "rule_decided"
    config_snapshot_id: str | None = None
    reason: str | None = None
    verification_recorded: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


def allowed_commands(state: State) -> list[Command]:
    return [c for (s, c) in TRANSITIONS if s == state]


def transition(
    state: State | str, command: Command | str, ctx: TransitionContext
) -> tuple[State, list[EventBase]]:
    state, command = State(state), Command(command)
    target = TRANSITIONS.get((state, command))
    if target is None:
        raise InvalidTransition(state.value, command.value)
    if command is C.CLOSE:
        if not ctx.verification_recorded:
            raise VerificationRequired("closure needs a recorded verification", incident_id=ctx.incident_id)
        if ctx.role not in CLOSER_ROLES:
            raise Forbidden(
                "only the on-call SRE may close an incident",
                required_role="sre-oncall",
                holder_roles=[ctx.role],
            )
    stream = incident_stream(ctx.incident_id)
    base = {
        "run_id": ctx.run_id,
        "incident_id": ctx.incident_id,
        "note": ctx.reason,
        "config_snapshot_id": ctx.config_snapshot_id,
        **ctx.extra,
    }
    kw = {
        "actor": ctx.actor,
        "role": ctx.role,
        "decision_source": ctx.decision_source,
        "config_snapshot_id": ctx.config_snapshot_id,
    }
    events: list[EventBase] = []
    if target != state:
        events.append(
            make_event(
                "state_changed",
                stream,
                {**base, "before": state.value, "after": target.value, "command": command.value},
                **kw,
            )
        )
    for t in _EXTRA_EVENTS.get(command, ()):
        events.append(make_event(t, stream, {**base, "before": state.value, "after": target.value}, **kw))
    return target, events
