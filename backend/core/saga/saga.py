"""Idempotent persisted Saga state machine & reverse compensation coordinator (pure domain)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from core.config import ConfigBundle
from core.events import EventBase, incident_stream, make_event
from core.models.plan import Plan, PlanAction

from .compensation import build_compensation_sequence
from .steps import SagaStep, build_saga_steps


@dataclass
class StepExecResult:
    ok: bool
    waiting: bool = False
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    detail: str = ""
    evidence_label: str = "implemented"


def saga_state_key(saga_id: str) -> str:
    return f"saga:{saga_id}"


def load_saga_state(store: Any, saga_id: str) -> dict[str, Any] | None:
    if store is None:
        return None
    return store.platform_state_get(saga_state_key(saga_id))


def save_saga_state(store: Any, state: dict[str, Any]) -> None:
    if store is not None:
        store.platform_state_set(saga_state_key(state["saga_id"]), state)


def init_or_get_saga(
    store: Any,
    *,
    saga_id: str,
    incident_id: str,
    plan: Plan,
    run_id: str | None = None,
    target_action: PlanAction | None = None,
) -> dict[str, Any]:
    existing = load_saga_state(store, saga_id)
    if existing is not None:
        return existing

    steps = build_saga_steps(saga_id, plan, target_action=target_action)
    state = {
        "saga_id": saga_id,
        "incident_id": incident_id,
        "plan_id": plan.id,
        "run_id": run_id,
        "status": "running",  # running | waiting_sync | completed | failed_compensated
        "steps": [
            {
                "step_id": s.step_id,
                "kind": s.kind,
                "action_id": s.action.id,
                "action_name": s.action.action,
                "action": s.action.model_dump(mode="json"),
                "reversible": s.reversible,
            }
            for s in steps
        ],
        "completed_step_ids": [],
        "completed_records": [],
        "compensated_step_ids": [],
        "failed_step": None,
        "failure_reason": None,
    }
    save_saga_state(store, state)
    return state


def run_saga(
    store: Any,
    *,
    saga_id: str,
    incident_id: str,
    plan: Plan,
    config: ConfigBundle,
    now: datetime,
    step_executor: Callable[[SagaStep, str, dict[str, Any]], StepExecResult],
    compensator: Callable[[dict[str, Any]], StepExecResult],
    run_id: str | None = None,
    target_action: PlanAction | None = None,
    max_steps: int | None = None,
) -> tuple[dict[str, Any], list[EventBase]]:
    """
    Execute uncompleted saga steps in order under idempotent key `<saga_id>:<step_id>`.
    Safe against crash/restart: completed steps are skipped on resume.
    On failure of any step, compensates previously completed steps in reverse order.
    """
    state = init_or_get_saga(
        store, saga_id=saga_id, incident_id=incident_id, plan=plan, run_id=run_id, target_action=target_action
    )
    if state["status"] in ("completed", "failed_compensated"):
        return state, []

    stream = incident_stream(incident_id)
    events: list[EventBase] = []
    executed_this_call = 0

    for raw_step in state["steps"]:
        sid = raw_step["step_id"]
        if sid in state["completed_step_ids"]:
            continue
        if max_steps is not None and executed_this_call >= max_steps:
            break

        act = PlanAction.model_validate(raw_step["action"])
        step = SagaStep(
            step_id=sid,
            kind=raw_step["kind"],
            action=act,
            reversible=bool(raw_step.get("reversible", True)),
        )
        res = step_executor(step, step.key(saga_id), state)
        executed_this_call += 1

        if res.waiting:
            state["status"] = "waiting_sync"
            save_saga_state(store, state)
            return state, events

        if res.ok:
            rec = {
                "step_id": sid,
                "kind": step.kind,
                "action_id": act.id,
                "action": raw_step["action"],
                "reversible": step.reversible,
                "idempotency_key": step.key(saga_id),
                "before": res.before,
                "after": res.after,
                "detail": res.detail,
            }
            state["completed_step_ids"].append(sid)
            state["completed_records"].append(rec)
            state["status"] = "running"
            save_saga_state(store, state)

            events.append(
                make_event(
                    "saga_step_completed",
                    stream,
                    {
                        "run_id": run_id,
                        "incident_id": incident_id,
                        "plan_id": plan.id,
                        "saga_id": saga_id,
                        "step_id": sid,
                        "step": step.kind,
                        "action_id": act.id,
                        "idempotency_key": step.key(saga_id),
                        "before": res.before,
                        "after": res.after,
                        "evidence_label": res.evidence_label,
                        "note": res.detail or f"completed saga step {sid}",
                        "config_snapshot_id": config.snapshot_id,
                    },
                    actor="worker",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=config.snapshot_id,
                    ts=now,
                )
            )
            continue

        # Failure -> trigger reverse compensation across all completed steps!
        state["failed_step"] = sid
        state["failure_reason"] = res.detail or f"step {sid} failed"
        comp_seq = build_compensation_sequence(saga_id, state["completed_records"])
        for comp in comp_seq:
            if comp["step_id"] in state["compensated_step_ids"]:
                continue
            comp_res = compensator(comp)
            state["compensated_step_ids"].append(comp["step_id"])
            events.append(
                make_event(
                    "saga_compensated",
                    stream,
                    {
                        "run_id": run_id,
                        "incident_id": incident_id,
                        "plan_id": plan.id,
                        "saga_id": saga_id,
                        "step_id": comp["step_id"],
                        "action_id": comp.get("action_id"),
                        "comp_key": comp["comp_key"],
                        "before": comp_res.before,
                        "after": comp_res.after,
                        "note": comp_res.detail or f"compensated {comp['step_id']}",
                        "config_snapshot_id": config.snapshot_id,
                    },
                    actor="worker",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=config.snapshot_id,
                    ts=now,
                )
            )
        state["status"] = "failed_compensated"
        save_saga_state(store, state)
        return state, events

    if all(s["step_id"] in state["completed_step_ids"] for s in state["steps"]):
        state["status"] = "completed"
        save_saga_state(store, state)
    return state, events
