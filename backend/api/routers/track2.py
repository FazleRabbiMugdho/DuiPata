"""Track 2: Bounded agent, attribution, guardrails and learning (R2, R3, R10, R14, R15, R16)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

import wiring
from core.agent.trajectory import load_trajectory
from core.events import EventBase, incident_stream, make_event
from core.learn.calibration import compute_calibration
from core.learn.corrections import build_correction_event, load_corrections
from core.learn.pir import generate_pir_markdown
from core.lifecycle import State, TransitionContext, transition
from core.models import BlastRadius, CalibrationReport, ChangeEvent, CourtEntry, TrajectoryStep
from core.models.errors import NotFound, ValidationFailed

from ..deps import Caller, caller, require_role
from ..schemas import AttributionIn, ReasonIn

router = APIRouter()
TRACK = 2


def _require_incident(store: Any, incident_id: str) -> tuple[dict[str, Any] | None, list[EventBase]]:
    stream = incident_stream(incident_id)
    events = store.read(stream)
    row = next((i for i in store.projection("incidents") if i["id"] == incident_id), None)
    if not events and row is None:
        raise NotFound(f"incident '{incident_id}' not found", kind="incident", id=incident_id)
    return row, events


def _latest_event(events: list[EventBase], *types: str) -> EventBase | None:
    for ev in reversed(events):
        if getattr(ev, "type", None) in types:
            return ev
    return None


@router.get(
    "/incidents/{incident_id}/court",
    response_model=list[CourtEntry],
    summary="Hypotheses x predicted signals with verdicts and evidence links",
)
def get_court(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> list[CourtEntry]:
    store = wiring.get_app().ports.audit_store
    _, events = _require_incident(store, incident_id)
    ev = _latest_event(events, "cause_attributed", "cause_declined")
    if not ev:
        return []
    raw_court = ev.payload.get("court") or []
    return [CourtEntry.model_validate(item) for item in raw_court]


@router.get(
    "/incidents/{incident_id}/attribution/detail",
    response_model=dict[str, Any],
    summary="Full Track 2 CourtBoard context: court, flags table, authorship, narrative, sources, ai_unavailable",
)
def get_attribution_detail(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    store = wiring.get_app().ports.audit_store
    row, events = _require_incident(store, incident_id)
    ev = _latest_event(events, "cause_attributed", "cause_declined")
    ai_ev = _latest_event(events, "ai_unavailable")
    inj_events = [e for e in events if getattr(e, "type", None) == "injection_flagged"]
    if not ev:
        return {
            "incident_id": incident_id,
            "status": (row or {}).get("status", "DETECTED"),
            "court": [],
            "attribution": None,
            "needs_review": None,
            "flags_table": [],
            "discriminators": [],
            "sources_searched": [],
            "authorship_reading": None,
            "reused_corrections": [],
            "narrative": [],
            "ai_unavailable": bool(ai_ev),
            "preserved_input": ai_ev.payload.get("preserved_input") if ai_ev else None,
            "injection_flags": [e.payload for e in inj_events],
        }
    p = ev.payload
    return {
        "incident_id": incident_id,
        "status": (row or {}).get("status", "ATTRIBUTED"),
        "decision_source": ev.decision_source,
        "court": p.get("court") or [],
        "attribution": p.get("attribution"),
        "needs_review": p.get("needs_review"),
        "flags_table": p.get("flags_table") or [],
        "discriminators": p.get("discriminators") or [],
        "sources_searched": p.get("sources_searched") or [],
        "authorship_reading": p.get("authorship_reading"),
        "authorship_all": p.get("authorship_all") or {},
        "reused_corrections": p.get("reused_corrections") or [],
        "narrative": p.get("narrative") or [],
        "ai_unavailable": bool(p.get("ai_unavailable") or ai_ev),
        "preserved_input": ai_ev.payload.get("preserved_input") if ai_ev else None,
        "manual_review_options": p.get("manual_review_options") or [],
        "injection_flags": [e.payload for e in inj_events],
    }


@router.post(
    "/incidents/{incident_id}/attribution",
    response_model=dict[str, Any],
    summary="Confirm, correct or decline an attribution; a correction stores a Correction",
    dependencies=[Depends(require_role("service-owner", "platform-engineer"))],
)
def post_attribution(
    *, incident_id: str, body: AttributionIn, who: Annotated[Caller, Depends(caller)]
) -> dict[str, Any]:
    app = wiring.get_app()
    store = app.ports.audit_store
    row, events = _require_incident(store, incident_id)
    stream = incident_stream(incident_id)
    cur_status = State((row or {}).get("status", "ATTRIBUTED"))
    run_id = (row or {}).get("run_id")

    latest_attr_ev = _latest_event(events, "cause_attributed")
    prior_attr = dict(latest_attr_ev.payload.get("attribution") or {}) if latest_attr_ev else {}
    new_events: list[EventBase] = []

    if body.decision == "confirm":
        new_events.append(
            make_event(
                "attribution_confirmed",
                stream,
                {
                    "run_id": run_id,
                    "incident_id": incident_id,
                    "attribution": prior_attr,
                    "rationale": body.rationale or "confirmed by operator",
                    "note": body.rationale or "attribution confirmed",
                },
                actor=who.actor,
                role=who.role,
                decision_source="human_confirmed",
                config_snapshot_id=app.config.snapshot_id,
            )
        )
        if cur_status in (State.DETECTED, State.ATTRIBUTING, State.NEEDS_REVIEW):
            if cur_state_needs_start := (cur_status == State.DETECTED):
                _ = cur_state_needs_start
                cur_status, evs = transition(
                    cur_status,
                    "start_attribution",
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=run_id,
                        actor=who.actor,
                        role=who.role,
                        decision_source="human_confirmed",
                        config_snapshot_id=app.config.snapshot_id,
                    ),
                )
                new_events.extend(evs)
            if cur_status == State.NEEDS_REVIEW:
                cur_status, evs = transition(
                    cur_status,
                    "reviewer_input",
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=run_id,
                        actor=who.actor,
                        role=who.role,
                        decision_source="human_confirmed",
                        config_snapshot_id=app.config.snapshot_id,
                    ),
                )
                new_events.extend(evs)
            if cur_status == State.ATTRIBUTING:
                cur_status, evs = transition(
                    cur_status,
                    "attribute",
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=run_id,
                        actor=who.actor,
                        role=who.role,
                        decision_source="human_confirmed",
                        config_snapshot_id=app.config.snapshot_id,
                    ),
                )
                new_events.extend(evs)

    elif body.decision == "correct":
        if not body.rationale.strip():
            raise ValidationFailed("correction requires a rationale", field="rationale")
        obj_kind = body.object_kind or prior_attr.get("object_kind") or "DestinationRule"
        obj_name = body.object_name or prior_attr.get("object_name") or "unknown"
        mech = body.mechanism or prior_attr.get("mechanism") or "unknown"
        fld = body.field or (
            prior_attr.get("fields", [{}])[0].get("field") if prior_attr.get("fields") else None
        )
        updated_attr = {
            **prior_attr,
            "object_kind": obj_kind,
            "object_name": obj_name,
            "mechanism": mech,
            "fields": [{"field": fld, "previous_value": None, "current_value": None}]
            if fld
            else prior_attr.get("fields", []),
        }
        new_events.append(
            make_event(
                "attribution_corrected",
                stream,
                {
                    "run_id": run_id,
                    "incident_id": incident_id,
                    "attribution": updated_attr,
                    "before": prior_attr,
                    "after": updated_attr,
                    "rationale": body.rationale,
                    "note": f"attribution corrected to {obj_kind}/{obj_name}: {body.rationale}",
                },
                actor=who.actor,
                role=who.role,
                decision_source="human_confirmed",
                config_snapshot_id=app.config.snapshot_id,
            )
        )
        corr, corr_ev = build_correction_event(
            incident_id=incident_id,
            kind="attribution_override",
            mechanism=mech,
            object_kind=obj_kind,
            field=fld,
            before={
                "object_kind": prior_attr.get("object_kind"),
                "object_name": prior_attr.get("object_name"),
                "mechanism": prior_attr.get("mechanism"),
            },
            after={"object_kind": obj_kind, "object_name": obj_name, "field": fld, "mechanism": mech},
            rationale=body.rationale,
            actor=who.actor,
            role=who.role,
            run_id=run_id,
            config_snapshot_id=app.config.snapshot_id,
        )
        new_events.append(corr_ev)

        if cur_status == State.NEEDS_REVIEW:
            cur_status, evs = transition(
                cur_status,
                "reviewer_input",
                TransitionContext(
                    incident_id=incident_id,
                    run_id=run_id,
                    actor=who.actor,
                    role=who.role,
                    decision_source="human_confirmed",
                    config_snapshot_id=app.config.snapshot_id,
                ),
            )
            new_events.extend(evs)
        if cur_status == State.ATTRIBUTING:
            cur_status, evs = transition(
                cur_status,
                "attribute",
                TransitionContext(
                    incident_id=incident_id,
                    run_id=run_id,
                    actor=who.actor,
                    role=who.role,
                    decision_source="human_confirmed",
                    config_snapshot_id=app.config.snapshot_id,
                ),
            )
            new_events.extend(evs)

    elif body.decision == "decline":
        new_events.append(
            make_event(
                "cause_declined",
                stream,
                {
                    "run_id": run_id,
                    "incident_id": incident_id,
                    "no_supported_cause": True,
                    "needs_review": {
                        "question": body.rationale or "Operator declined proposed attribution.",
                        "missing": [],
                    },
                    "note": body.rationale or "operator declined attribution",
                },
                actor=who.actor,
                role=who.role,
                decision_source="human_confirmed",
                config_snapshot_id=app.config.snapshot_id,
            )
        )
        if cur_status == State.ATTRIBUTING:
            cur_status, evs = transition(
                cur_status,
                "decline",
                TransitionContext(
                    incident_id=incident_id,
                    run_id=run_id,
                    actor=who.actor,
                    role=who.role,
                    decision_source="human_confirmed",
                    config_snapshot_id=app.config.snapshot_id,
                    reason=body.rationale,
                ),
            )
            new_events.extend(evs)

    store.append(stream, new_events, expected_seq=store.last_seq(stream))
    return {"incident_id": incident_id, "decision": body.decision, "status": cur_status.value}


@router.get(
    "/incidents/{incident_id}/blast-radius",
    response_model=BlastRadius,
    summary="Affected services, routes, merchants; internal vs user-visible; amplification",
)
def get_blast_radius(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> BlastRadius:
    store = wiring.get_app().ports.audit_store
    row, events = _require_incident(store, incident_id)
    if row and row.get("blast_radius"):
        return BlastRadius.model_validate(row["blast_radius"])
    ev = _latest_event(events, "severity_changed")
    if ev and ev.payload.get("blast_radius"):
        return BlastRadius.model_validate(ev.payload["blast_radius"])
    return BlastRadius()


@router.get(
    "/incidents/{incident_id}/blast-radius/detail",
    response_model=dict[str, Any],
    summary="Blast radius + both amplification readings + severity reason",
)
def get_blast_detail(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    store = wiring.get_app().ports.audit_store
    row, events = _require_incident(store, incident_id)
    ev = _latest_event(events, "severity_changed")
    p = ev.payload if ev else {}
    return {
        "incident_id": incident_id,
        "blast_radius": (row or {}).get("blast_radius")
        or p.get("blast_radius")
        or BlastRadius().model_dump(mode="json"),
        "amplification": p.get("amplification"),
        "severity": (row or {}).get("severity", p.get("after", "UNATTRIBUTED")),
        "severity_reason": (row or {}).get("severity_reason", p.get("note", "")),
        "threshold": p.get("threshold"),
    }


@router.get(
    "/incidents/{incident_id}/trajectory",
    response_model=list[TrajectoryStep],
    summary="Agent steps for replay",
)
def get_trajectory(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> list[TrajectoryStep]:
    store = wiring.get_app().ports.audit_store
    _require_incident(store, incident_id)
    return load_trajectory(store, incident_id)


@router.post(
    "/incidents/{incident_id}/agent/run",
    response_model=dict[str, Any],
    summary="Enqueue an agent run (outbox run_agent)",
)
def agent_run(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    app = wiring.get_app()
    store = app.ports.audit_store
    row, events = _require_incident(store, incident_id)
    stream = incident_stream(incident_id)
    traj = load_trajectory(store, incident_id)
    version = len(traj) + 1
    idem_key = f"run_agent:{incident_id}:v{version}"
    run_id = (row or {}).get("run_id")

    ev = make_event(
        "agent_step_recorded",
        stream,
        {
            "run_id": run_id,
            "incident_id": incident_id,
            "step": version,
            "role": "triage",
            "tool": None,
            "note": f"queued agent run v{version}",
        },
        actor=who.actor,
        role=who.role,
        decision_source="human_confirmed",
        config_snapshot_id=app.config.snapshot_id,
    )
    store.append(
        stream,
        [ev],
        expected_seq=store.last_seq(stream),
        outbox_rows=[
            {
                "kind": "run_agent",
                "payload": {"incident_id": incident_id, "run_id": run_id, "version": version},
                "idempotency_key": idem_key,
            }
        ],
    )
    return {"incident_id": incident_id, "queued": True, "idempotency_key": idem_key, "version": version}


@router.post(
    "/incidents/{incident_id}/agent/takeover",
    response_model=dict[str, Any],
    summary="A human takes over; the agent stops at its next step",
    dependencies=[Depends(require_role("sre-oncall", "platform-engineer"))],
)
def agent_takeover(
    *, incident_id: str, body: ReasonIn | None = None, who: Annotated[Caller, Depends(caller)]
) -> dict[str, Any]:
    app = wiring.get_app()
    store = app.ports.audit_store
    row, _ = _require_incident(store, incident_id)
    rationale = (body.reason if body else "") or "operator took over running agent"
    store.platform_state_set(
        f"takeover:{incident_id}",
        {"actor": who.actor, "role": who.role, "rationale": rationale},
    )
    stream = incident_stream(incident_id)
    ev = make_event(
        "agent_taken_over",
        stream,
        {
            "run_id": (row or {}).get("run_id"),
            "incident_id": incident_id,
            "by": who.actor,
            "role": who.role,
            "rationale": rationale,
            "note": rationale,
        },
        actor=who.actor,
        role=who.role,
        decision_source="human_confirmed",
        config_snapshot_id=app.config.snapshot_id,
    )
    store.append(stream, [ev], expected_seq=store.last_seq(stream))
    return {
        "incident_id": incident_id,
        "taken_over": True,
        "by": who.actor,
        "role": who.role,
        "rationale": rationale,
    }


@router.get("/changes", response_model=list[ChangeEvent], summary="Change events from the four sources")
def list_changes(
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    sources: str | None = None,
    object: str | None = None,
    who: Annotated[Caller, Depends(caller)],
) -> list[ChangeEvent]:
    app = wiring.get_app()
    port = app.ports.changes
    s = start or (datetime.now(UTC) - timedelta(days=3650))
    e = end or (datetime.now(UTC) + timedelta(days=3650))
    src_list = [x.strip() for x in sources.split(",") if x.strip()] if sources else None
    return port.list_changes(s, e, sources=src_list, object=object)


@router.get(
    "/revisions", response_model=list[ChangeEvent], summary="Revisions with author, merger and message"
)
def list_revisions(
    *,
    repository: str | None = None,
    path: str | None = None,
    who: Annotated[Caller, Depends(caller)],
) -> list[ChangeEvent]:
    app = wiring.get_app()
    port = app.ports.changes
    all_ch = port.list_changes(
        datetime.now(UTC) - timedelta(days=3650),
        datetime.now(UTC) + timedelta(days=3650),
        sources=["git"],
    )
    out = []
    for ch in all_ch:
        if repository and ch.repository != repository:
            continue
        if path and ch.path != path:
            continue
        out.append(ch)
    return out


@router.get(
    "/calibration",
    response_model=CalibrationReport,
    summary="Precision, correct abstention, evidence-path validity, coverage",
)
def get_calibration(*, who: Annotated[Caller, Depends(caller)]) -> CalibrationReport:
    store = wiring.get_app().ports.audit_store
    return compute_calibration(store).report


@router.get(
    "/learning/summary",
    response_model=dict[str, Any],
    summary="Calibration report with numerators/denominators plus stored corrections list",
)
def get_learning_summary(*, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    store = wiring.get_app().ports.audit_store
    breakdown = compute_calibration(store)
    corrs = load_corrections(store)
    return {
        "report": breakdown.report.model_dump(mode="json"),
        "numerators_denominators": breakdown.numerators_denominators,
        "oracle_label": breakdown.oracle_label,
        "corrections": [c.model_dump(mode="json") for c in corrs],
    }


@router.get(
    "/incidents/{incident_id}/pir",
    response_class=PlainTextResponse,
    summary="Post-incident review (markdown) built from history",
)
def get_pir(
    *,
    incident_id: str,
    download: bool = Query(default=False),
    who: Annotated[Caller, Depends(caller)],
) -> PlainTextResponse:
    store = wiring.get_app().ports.audit_store
    row, events = _require_incident(store, incident_id)
    corrs = load_corrections(store)
    md = generate_pir_markdown(incident_id, events, corrections=corrs, incident_row=row)
    headers = {"Content-Disposition": f'attachment; filename="PIR-{incident_id}.md"'} if download else {}
    return PlainTextResponse(content=md, media_type="text/markdown", headers=headers)
