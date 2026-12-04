"""Track 2 worker handler: runs the bounded agent loop (`run_agent` outbox rows)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import wiring
from core.agent.loop import AgentRuntime, run_agent_loop
from core.agent.trajectory import load_trajectory
from core.attribute.flags import classify_failures
from core.attribute.proposals import collect_untrusted_texts
from core.events import EventBase, incident_stream, make_event
from core.lifecycle import State, TransitionContext, transition
from core.models.evidence import EvidenceSet
from core.models.telemetry import ChangeEvent, LogLine, MetricSeries, TraceSpan


def _load_evidence_for_run(store: Any, run_id: str | None) -> EvidenceSet:
    if not run_id:
        return EvidenceSet()
    metrics = [
        MetricSeries.model_validate(r.get("payload", r))
        for r in (
            store.query_observations(run_id, "metric", {"limit": 200})
            + store.query_observations(run_id, "counter", {"limit": 200})
        )
    ]
    logs = [
        LogLine.model_validate(r.get("payload", r))
        for r in store.query_observations(run_id, "log", {"limit": 200})
    ]
    spans = [
        TraceSpan.model_validate(r.get("payload", r))
        for r in store.query_observations(run_id, "span", {"limit": 200})
    ]
    changes = [
        ChangeEvent.model_validate(r.get("payload", r))
        for r in store.query_observations(run_id, "change", {"limit": 500})
    ]
    return EvidenceSet(metrics=metrics, logs=logs, spans=spans, changes=changes)


def run_agent(row: dict[str, Any], app: wiring.App) -> None:
    """Outbox handler for kind='run_agent'. Executes bounded agent loop and persists events/commands."""
    payload = dict(row.get("payload") or {})
    incident_id = str(payload["incident_id"])
    store = app.ports.audit_store
    stream = incident_stream(incident_id)
    events = store.read(stream)
    if not events:
        return

    inc_row = next((i for i in store.projection("incidents") if i["id"] == incident_id), {})
    run_id = str(payload.get("run_id") or inc_row.get("run_id") or "")
    evidence = _load_evidence_for_run(store, run_id)
    flags = classify_failures(evidence, app.config.mechanisms)
    known_ids = (
        {m.id for m in evidence.metrics}
        | {lg.id for lg in evidence.logs}
        | {s.id for s in evidence.spans}
        | {c.id for c in evidence.changes}
    )
    untrusted = collect_untrusted_texts(evidence)
    existing_traj = load_trajectory(store, incident_id)
    start_step = (existing_traj[-1].step + 1) if existing_traj else 1

    autonomy_cfg = store.platform_state_get("autonomy") or {}
    inc_level = str(
        (autonomy_cfg.get("per_incident") or {}).get(incident_id)
        or inc_row.get("autonomy_level")
        or autonomy_cfg.get("default")
        or app.config.agent.autonomy.default
    )
    fault_mode = bool(payload.get("fault_mode")) or app.choices.get("reasoning") == "fault"

    res = run_agent_loop(
        incident_id=incident_id,
        run_id=run_id,
        ports=app.ports,
        config=app.config,
        known_evidence_ids=known_ids,
        untrusted_inputs=untrusted,
        attribution_payload={
            "incident_id": incident_id,
            "by_flag": flags.by_flag,
            "discriminators": flags.discriminators,
            "changes": [c.model_dump(mode="json") for c in evidence.changes],
        },
        plan_context=payload.get("plan_context"),
        runtime=AgentRuntime(
            is_kill_switch_on=lambda: bool((store.platform_state_get("kill_switch") or {}).get("on")),
            takeover_info=lambda: store.platform_state_get(f"takeover:{incident_id}"),
            incident_autonomy_level=inc_level,
            start_step=start_step,
        ),
        fault_mode=fault_mode,
    )

    out_events: list[EventBase] = list(res.events)
    cur_state = State(inc_row.get("status", "DETECTED")) if inc_row.get("status") else None
    for cmd in res.commands:
        if cur_state is not None:
            try:
                cur_state, t_evs = transition(
                    cur_state,
                    cmd.command,
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=run_id,
                        actor=cmd.actor,
                        role=cmd.role,
                        decision_source=cmd.decision_source,
                        config_snapshot_id=app.config.snapshot_id,
                        reason=cmd.reason,
                    ),
                )
                out_events.extend(t_evs)
            except Exception:
                # If already escalated/transitioned, record audit note cleanly
                out_events.append(
                    make_event(
                        "incident_escalated",
                        stream,
                        {"run_id": run_id, "incident_id": incident_id, "note": cmd.reason},
                        actor=cmd.actor,
                        role=cmd.role,
                        decision_source=cmd.decision_source,
                        config_snapshot_id=app.config.snapshot_id,
                    )
                )

    if out_events:
        store.append(stream, out_events, expected_seq=store.last_seq(stream))


HANDLERS: dict[str, Callable[..., Any]] = {"run_agent": run_agent}
PERIODIC: dict[str, tuple[float, Callable[..., Any]]] = {}
