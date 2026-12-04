"""Event Sourcing + CQRS: reducers fold events into read models. Tracks register their own reducers."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .events import EventBase

Projections = dict[str, dict[str, dict[str, Any]]]
Reducer = Callable[[Projections, EventBase], None]
_REGISTRY: dict[str, list[Reducer]] = {}

# processing rail (what the pipeline did) and decision rail (what a human decided) stay separate (S2)
PIPELINE_STATUS = {
    "DETECTED": "detected",
    "ATTRIBUTING": "attributing",
    "ATTRIBUTED": "attributed",
    "NEEDS_REVIEW": "attributing",
    "PLANNING": "planning",
    "AWAITING_APPROVAL": "planned",
    "EXECUTING": "executing",
    "VERIFYING": "verifying",
    "RESOLVED": "done",
    "ESCALATED": "stopped",
}
DECISION_STATUS = {
    "DETECTED": "none",
    "ATTRIBUTING": "none",
    "ATTRIBUTED": "none",
    "NEEDS_REVIEW": "needs_review",
    "PLANNING": "none",
    "AWAITING_APPROVAL": "awaiting_approval",
    "EXECUTING": "approved",
    "VERIFYING": "approved",
    "RESOLVED": "closed",
    "ESCALATED": "escalated",
}


def register(event_type: str, fn: Reducer) -> Reducer:
    _REGISTRY.setdefault(event_type, []).append(fn)
    return fn


def reducers_for(event_type: str) -> list[Reducer]:
    return list(_REGISTRY.get(event_type, ()))


def empty() -> Projections:
    return {"incidents": {}, "plans": {}, "actions": {}, "budgets": {}}


def apply(events: list[EventBase], proj: Projections | None = None) -> Projections:
    proj = proj if proj is not None else empty()
    for ev in events:
        for fn in _REGISTRY.get(ev.type, ()):  # type: ignore[attr-defined]
            fn(proj, ev)
    return proj


def _incident(proj: Projections, ev: EventBase) -> dict[str, Any] | None:
    return proj["incidents"].get(ev.payload.get("incident_id") or "")


def _on_detected(proj: Projections, ev: EventBase) -> None:
    p = ev.payload
    iid = p["incident_id"]
    proj["incidents"][iid] = {
        "id": iid,
        "run_id": p.get("run_id"),
        "scenario": p.get("scenario"),
        "service": p.get("service"),
        "summary": p.get("summary", ""),
        "severity": p.get("severity", "UNATTRIBUTED"),
        "severity_reason": p.get("severity_reason", "not yet attributed"),
        "status": "DETECTED",
        "pipeline_status": "detected",
        "decision_status": "none",
        "autonomy_level": p.get("autonomy_level", "L1"),
        "updated_at": ev.ts,
    }


def _on_state_changed(proj: Projections, ev: EventBase) -> None:
    row = _incident(proj, ev)
    if row:
        after = ev.payload["after"]
        row.update(
            status=after,
            pipeline_status=PIPELINE_STATUS[after],
            decision_status=DECISION_STATUS[after],
            updated_at=ev.ts,
        )


def _on_severity(proj: Projections, ev: EventBase) -> None:
    row = _incident(proj, ev)
    if row:
        row.update(
            severity=ev.payload["after"], severity_reason=ev.payload.get("note") or "", updated_at=ev.ts
        )


register("incident_detected", _on_detected)
register("state_changed", _on_state_changed)
register("severity_changed", _on_severity)
