from __future__ import annotations

import pytest

from core.lifecycle import TRANSITIONS, Command, State, TransitionContext, transition
from core.models.errors import Forbidden, InvalidTransition, VerificationRequired


def ctx(**kw) -> TransitionContext:
    return TransitionContext(incident_id="INC-ABCDEF", run_id="RUN-ABCDEFGH", **kw)


@pytest.mark.parametrize(("state", "command"), list(TRANSITIONS))
def test_every_allowed_transition_succeeds(state: State, command: Command) -> None:
    new, events = transition(
        state, command, ctx(verification_recorded=True, role="sre-oncall", actor="sre-demo")
    )
    assert new == TRANSITIONS[(state, command)]
    if new != state:
        assert events[0].type == "state_changed"
        assert events[0].payload["before"] == state.value and events[0].payload["after"] == new.value


@pytest.mark.parametrize(
    ("state", "command"),
    [
        (State.DETECTED, Command.APPROVE),
        (State.RESOLVED, Command.APPROVE),
        (State.ATTRIBUTED, Command.CLOSE),
        (State.EXECUTING, Command.REOPEN),
        (State.ESCALATED, Command.COMPLETE),
    ],
)
def test_invalid_transitions_raise_with_current_status(state: State, command: Command) -> None:
    with pytest.raises(InvalidTransition) as e:
        transition(state, command, ctx())
    assert e.value.status == 409 and e.value.detail == {
        "current_status": state.value,
        "attempted": command.value,
    }


def test_closing_without_verification_is_refused() -> None:
    with pytest.raises(VerificationRequired):
        transition(State.VERIFYING, Command.CLOSE, ctx(role="sre-oncall"))


def test_only_the_oncall_sre_may_close() -> None:
    with pytest.raises(Forbidden) as e:
        transition(State.VERIFYING, Command.CLOSE, ctx(role="platform-engineer", verification_recorded=True))
    assert e.value.detail["required_role"] == "sre-oncall"


def test_full_a_style_path_event_sequence() -> None:
    path = [
        Command.START_ATTRIBUTION,
        Command.ATTRIBUTE,
        Command.PLAN,
        Command.NEEDS_APPROVAL,
        Command.APPROVE,
        Command.COMPLETE,
        Command.VERIFIED,
        Command.CLOSE,
    ]
    state, types = State.DETECTED, []
    for c in path:
        state, evs = transition(state, c, ctx(role="sre-oncall", verification_recorded=True))
        types += [e.type for e in evs]
    assert state is State.RESOLVED
    assert types == ["state_changed"] * 6 + ["recovery_verified", "state_changed", "incident_resolved"]


def test_approval_timeout_escalates_never_approves() -> None:
    new, evs = transition(State.AWAITING_APPROVAL, Command.APPROVAL_TIMEOUT, ctx())
    assert new is State.ESCALATED
    assert [e.type for e in evs] == ["state_changed", "approval_timed_out", "incident_escalated"]
