"""Track 3 worker handlers: execute_action, verify_after, approval_timeout (Prompt 2); saga_step, gitops_tick (Prompt 3); notify (Prompt 4)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from adapters.remediation.simulated_cluster import SimulatedClusterRemediation
from core.command.projections_t3 import register_track3_reducers, sync_views_for_events
from core.events import EventBase, incident_stream, make_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models import Attribution, PlanAction
from core.verify import evaluate_verification

register_track3_reducers()


def _clock_now(app: Any) -> datetime:
    clk = getattr(app.ports, "clock", None)
    return clk.now() if clk else datetime.now(UTC)


def _get_remediation(app: Any) -> Any:
    rem = getattr(app.ports, "remediation", None)
    if rem is not None:
        return rem
    return SimulatedClusterRemediation(app.config, audit_store=app.ports.audit_store)


def _incident_row(store: Any, incident_id: str) -> dict[str, Any] | None:
    for r in store.projection("incidents"):
        if r.get("id") == incident_id:
            return dict(r)
    return None


def handle_execute_action(payload: dict[str, Any], app: Any) -> dict[str, Any]:
    store = app.ports.audit_store
    cfg = app.config
    now = _clock_now(app)
    incident_id = payload["incident_id"]
    plan_id = payload["plan_id"]
    action_dict = payload["action"]
    act = PlanAction.model_validate(action_dict)
    idem_key = payload["idempotency_key"]
    dry_run = bool(payload.get("dry_run", False))
    actor = payload.get("actor", "worker")
    role = payload.get("role", "system")

    rem = _get_remediation(app)
    outcome = rem.apply(act, dry_run=dry_run, key=idem_key)

    stream = incident_stream(incident_id)
    row = _incident_row(store, incident_id) or {
        "status": "EXECUTING",
        "service": payload.get("service", "payments-api"),
    }
    cur_state = State(row["status"])

    events: list[EventBase] = [
        make_event(
            "action_executed",
            stream,
            {
                "run_id": payload.get("run_id") or row.get("run_id"),
                "incident_id": incident_id,
                "plan_id": plan_id,
                "action_id": act.id,
                "action": act.action,
                "target": act.target,
                "idempotency_key": idem_key,
                "status": "done" if outcome.status in ("applied", "replayed", "dry_run") else outcome.status,
                "outcome_status": outcome.status,
                "before": outcome.before,
                "after": outcome.after,
                "evidence_label": outcome.evidence_label,
                "note": outcome.detail,
                "config_snapshot_id": cfg.snapshot_id,
            },
            actor=actor,
            role=role,
            decision_source="rule_decided",
            config_snapshot_id=cfg.snapshot_id,
            ts=now,
        )
    ]

    outbox_rows: list[dict[str, Any]] = []
    if cur_state == State.EXECUTING and outcome.status in ("applied", "replayed", "dry_run"):
        _, tr = transition(
            cur_state,
            Command.COMPLETE,
            TransitionContext(
                incident_id=incident_id,
                run_id=payload.get("run_id") or row.get("run_id"),
                actor="worker",
                role="system",
                decision_source="rule_decided",
                config_snapshot_id=cfg.snapshot_id,
                reason=f"executed {act.action}; starting verification",
            ),
        )
        events.extend(tr)
        outbox_rows.append(
            {
                "kind": "verify_after",
                "idempotency_key": f"verify:{incident_id}:{act.id}:{idem_key}",
                "event_index": 0,
                "payload": {
                    "incident_id": incident_id,
                    "run_id": payload.get("run_id") or row.get("run_id"),
                    "service": payload.get("service") or row.get("service") or "payments-api",
                    "plan_id": plan_id,
                    "action": act.model_dump(mode="json"),
                    "outcome_after": outcome.after,
                },
            }
        )

    expected = store.last_seq(stream)
    store.append(stream, events, expected_seq=expected, outbox_rows=outbox_rows or None)
    sync_views_for_events(store, events, last_seq=expected + len(events))
    return {"incident_id": incident_id, "action_id": act.id, "outcome_status": outcome.status}


def handle_verify_after(payload: dict[str, Any], app: Any) -> dict[str, Any]:
    store = app.ports.audit_store
    cfg = app.config
    now = _clock_now(app)
    incident_id = payload["incident_id"]
    row = _incident_row(store, incident_id)
    if row is None:
        return {"skipped": True, "reason": "incident not found"}

    cur_state = State(row["status"])
    if cur_state not in (State.EXECUTING, State.VERIFYING):
        return {"skipped": True, "reason": f"incident already in {cur_state.value}"}

    stream = incident_stream(incident_id)
    events = list(store.read(stream))
    prior_failures = sum(1 for e in events if e.type == "verification_failed")  # type: ignore[attr-defined]

    attr: Attribution | None = None
    for ev in reversed(events):
        if ev.type in ("cause_attributed", "attribution_confirmed", "attribution_corrected"):  # type: ignore[attr-defined]
            if ev.payload.get("attribution"):
                attr = Attribution.model_validate(ev.payload["attribution"])
                break

    act = PlanAction.model_validate(payload["action"]) if payload.get("action") else None
    live_val = None
    if act is not None:
        rem = _get_remediation(app)
        field = str((act.args or {}).get("field") or "config")
        live_val = rem.read_live(act.target, field)

    ver_out = evaluate_verification(
        incident_id=incident_id,
        run_id=payload.get("run_id") or row.get("run_id"),
        current_state=cur_state,
        service=payload.get("service") or row.get("service") or "payments-api",
        config=cfg,
        now=now,
        action=act,
        attribution=attr,
        live_value=live_val,
        post_action_observations=payload.get("post_action_observations"),
        post_action_sli=payload.get("post_action_sli"),
        prior_failures=prior_failures,
        actor="worker",
        role="system",
    )

    expected = store.last_seq(stream)
    store.append(stream, ver_out.events, expected_seq=expected)
    sync_views_for_events(store, ver_out.events, last_seq=expected + len(ver_out.events))
    return {
        "incident_id": incident_id,
        "passed": ver_out.passed,
        "escalated": ver_out.escalated,
        "status": ver_out.new_state.value,
    }


def check_approval_timeouts(app: Any) -> list[str]:
    """Escalate overdue AWAITING_APPROVAL incidents automatically; never auto-approve."""
    store = app.ports.audit_store
    cfg = app.config
    now = _clock_now(app)
    escalated_ids: list[str] = []

    for row in store.projection("incidents"):
        if row.get("status") != State.AWAITING_APPROVAL.value:
            continue
        iid = str(row["id"])
        stream = incident_stream(iid)
        events = list(store.read(stream))
        req = next((e for e in reversed(events) if e.type == "approval_requested"), None)  # type: ignore[attr-defined]
        if req is None:
            continue
        timeout_str = req.payload.get("timeout_at")
        if not timeout_str:
            continue
        timeout_at = datetime.fromisoformat(str(timeout_str))
        if timeout_at.tzinfo is None:
            timeout_at = timeout_at.replace(tzinfo=UTC)
        if now < timeout_at:
            continue

        reason = f"approval timed out at {timeout_str}; escalating cleanly (never auto-approves)"
        new_state, tr = transition(
            State.AWAITING_APPROVAL,
            Command.APPROVAL_TIMEOUT,
            TransitionContext(
                incident_id=iid,
                run_id=row.get("run_id"),
                actor="worker",
                role="system",
                decision_source="rule_decided",
                config_snapshot_id=cfg.snapshot_id,
                reason=reason,
            ),
        )
        to_ev = make_event(
            "approval_timed_out",
            stream,
            {
                "run_id": row.get("run_id"),
                "incident_id": iid,
                "plan_id": req.payload.get("plan_id"),
                "action_id": req.payload.get("action_id"),
                "timeout_at": timeout_str,
                "note": reason,
                "config_snapshot_id": cfg.snapshot_id,
            },
            actor="worker",
            role="system",
            decision_source="rule_decided",
            config_snapshot_id=cfg.snapshot_id,
            ts=now,
        )
        esc_ev = make_event(
            "incident_escalated",
            stream,
            {
                "run_id": row.get("run_id"),
                "incident_id": iid,
                "reason": reason,
                "note": reason,
                "config_snapshot_id": cfg.snapshot_id,
            },
            actor="worker",
            role="system",
            decision_source="rule_decided",
            config_snapshot_id=cfg.snapshot_id,
            ts=now,
        )
        all_evs = [to_ev, *tr, esc_ev]
        expected = store.last_seq(stream)
        store.append(stream, all_evs, expected_seq=expected)
        sync_views_for_events(store, all_evs, last_seq=expected + len(all_evs))
        if new_state == State.ESCALATED:
            escalated_ids.append(iid)
    return escalated_ids


HANDLERS: dict[str, Callable[..., Any]] = {
    "execute_action": handle_execute_action,
    "verify_after": handle_verify_after,
}

PERIODIC: dict[str, tuple[float, Callable[..., Any]]] = {
    "approval_timeout": (5.0, check_approval_timeouts),
}
