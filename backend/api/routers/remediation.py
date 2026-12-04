"""Track 3: Safety chain, GitOps Saga remediation, verification and HA worker (R4, R5, R6, R11, R12, R17)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

import wiring
from adapters.store.outbox_dispatch import (
    build_worker_status,
    record_api_seen,
    sync_corrections_from_stream,
)
from core.command import IncidentCommandHandler
from core.models import HistoryEntry, Incident, IncidentDetail, Plan, WorkerStatus

from ..deps import Caller, caller, require_permission
from ..schemas import (
    ActionIn,
    ApprovalIn,
    AutonomyPut,
    AutonomyState,
    ClosureIn,
    IncidentPatch,
    KillSwitchIn,
    PlanCreate,
    ReasonIn,
    VerificationIn,
)

router = APIRouter()
TRACK = 3


def _cmd() -> IncidentCommandHandler:
    app = wiring.get_app()
    return IncidentCommandHandler(app.ports, app.config)


def _now_utc() -> datetime:
    app = wiring.get_app()
    clk = getattr(app.ports, "clock", None)
    return clk.now() if clk else datetime.now(UTC)


def _touch_seen() -> None:
    app = wiring.get_app()
    record_api_seen(app.ports.audit_store, now=_now_utc())


@router.get("/incidents", response_model=list[Incident], summary="Incident list (projection)")
def list_incidents(
    *,
    severity: str | None = None,
    status: str | None = None,
    service: str | None = None,
    who: Annotated[Caller, Depends(caller)],
) -> list[Incident]:
    _touch_seen()
    return _cmd().list_incidents(severity=severity, status=status, service=service)


@router.get(
    "/incidents/{incident_id}",
    response_model=IncidentDetail,
    summary="Indicator, attribution, evidence, blast radius, plan, history summary, states",
)
def get_incident(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> IncidentDetail:
    return _cmd().get_incident_detail(incident_id)


@router.patch(
    "/incidents/{incident_id}",
    response_model=Incident,
    summary="Change severity (with a reason) or send to NEEDS_REVIEW",
    dependencies=[Depends(require_permission("change_severity"))],
)
def patch_incident(
    *, incident_id: str, body: IncidentPatch, who: Annotated[Caller, Depends(caller)]
) -> Incident:
    h = _cmd()
    inc = h.patch_incident(
        incident_id,
        severity=body.severity,
        status=body.status,
        reason=body.reason,
        actor=who.actor,
        role=who.role,
    )
    sync_corrections_from_stream(h.store, incident_id)
    return inc


@router.post(
    "/incidents/{incident_id}/plans",
    response_model=Plan,
    summary="Build a plan from the ladder; run the safety chain; return guard verdicts",
)
def create_plan(*, incident_id: str, body: PlanCreate, who: Annotated[Caller, Depends(caller)]) -> Plan:
    plan_dict = _cmd().create_plan(
        incident_id,
        actions=body.actions,
        rationale=body.rationale,
        actor=who.actor,
        role=who.role,
    )
    return Plan.model_validate(plan_dict)


@router.post(
    "/incidents/{incident_id}/approvals",
    response_model=dict[str, Any],
    summary="Approve, reject or escalate a plan or action (exact args)",
    dependencies=[Depends(require_permission("approve_plan"))],
)
def post_approval(
    *, incident_id: str, body: ApprovalIn, who: Annotated[Caller, Depends(caller)]
) -> dict[str, Any]:
    h = _cmd()
    res = h.approve(
        incident_id,
        body.plan_id,
        body.decision,
        action_id=body.action_id,
        edited_args=body.edited_args,
        rationale=body.rationale,
        actor=who.actor,
        role=who.role,
    )
    sync_corrections_from_stream(h.store, incident_id)
    return res


@router.post(
    "/incidents/{incident_id}/actions",
    response_model=dict[str, Any],
    summary="Execute an approved action through the outbox; replay with the same key returns 200",
)
def post_action(*, incident_id: str, body: ActionIn, who: Annotated[Caller, Depends(caller)]) -> Any:
    res = _cmd().execute_action(
        incident_id,
        body.plan_id,
        body.action_id,
        action=body.action,
        target=body.target,
        actor=body.actor or who.actor,
        role=who.role,
        idempotency_key=body.idempotency_key,
    )
    if res.get("replayed"):
        return JSONResponse(content=res, headers={"Idempotent-Replay": "true"})
    return res


@router.post(
    "/incidents/{incident_id}/verification",
    response_model=dict[str, Any],
    summary="Record verification or return the incident to PLANNING",
)
def post_verification(
    *, incident_id: str, body: VerificationIn, who: Annotated[Caller, Depends(caller)]
) -> dict[str, Any]:
    return _cmd().record_verification(
        incident_id,
        outcome=body.outcome,
        rationale=body.rationale,
        actor=who.actor,
        role=who.role,
    )


@router.post(
    "/incidents/{incident_id}/closure",
    response_model=dict[str, Any],
    summary="Close an incident; 409 VERIFICATION_REQUIRED without a recorded verification",
    dependencies=[Depends(require_permission("close_incident"))],
)
def post_closure(
    *, incident_id: str, body: ClosureIn, who: Annotated[Caller, Depends(caller)]
) -> dict[str, Any]:
    return _cmd().close(
        incident_id,
        recovery=body.recovery,
        rationale=body.rationale,
        actor=who.actor,
        role=who.role,
    )


@router.post(
    "/incidents/{incident_id}/reopen",
    response_model=dict[str, Any],
    summary="RESOLVED -> ATTRIBUTING; the closure is preserved",
)
def post_reopen(
    *, incident_id: str, body: ReasonIn, who: Annotated[Caller, Depends(caller)]
) -> dict[str, Any]:
    return _cmd().reopen(incident_id, body.reason, actor=who.actor, role=who.role)


@router.post(
    "/incidents/{incident_id}/resume",
    response_model=dict[str, Any],
    summary="ESCALATED -> PLANNING; the escalation reason is preserved",
    dependencies=[Depends(require_permission("resume"))],
)
def post_resume(
    *, incident_id: str, body: ReasonIn, who: Annotated[Caller, Depends(caller)]
) -> dict[str, Any]:
    return _cmd().resume(incident_id, body.reason, actor=who.actor, role=who.role)


@router.get(
    "/history/{entity_id}",
    response_model=list[HistoryEntry],
    summary="Decision history of an incident, plan or action",
)
def get_history(*, entity_id: str, who: Annotated[Caller, Depends(caller)]) -> list[HistoryEntry]:
    return _cmd().get_history(entity_id)


@router.get("/autonomy", response_model=AutonomyState, summary="Default and per-incident autonomy level")
def get_autonomy(*, who: Annotated[Caller, Depends(caller)]) -> AutonomyState:
    _touch_seen()
    return AutonomyState.model_validate(_cmd().get_autonomy())


@router.put(
    "/autonomy",
    response_model=AutonomyState,
    summary="Set the autonomy level",
    dependencies=[Depends(require_permission("change_autonomy"))],
)
def put_autonomy(*, body: AutonomyPut, who: Annotated[Caller, Depends(caller)]) -> AutonomyState:
    res = _cmd().set_autonomy(
        body.level,
        incident_id=body.incident_id,
        rationale=body.rationale,
        actor=who.actor,
        role=who.role,
    )
    return AutonomyState.model_validate(res)


@router.post(
    "/kill-switch",
    response_model=dict[str, Any],
    summary="Every incident drops to L0 within one step",
    dependencies=[Depends(require_permission("kill_switch"))],
)
def post_kill_switch(*, body: KillSwitchIn, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    return _cmd().kill_switch(body.on, body.rationale, actor=who.actor, role=who.role)


@router.get(
    "/platform/worker",
    response_model=WorkerStatus,
    summary="Worker heartbeat, queue depth, oldest age, counts, API instances seen",
)
def get_worker(*, who: Annotated[Caller, Depends(caller)]) -> WorkerStatus:
    _touch_seen()
    app = wiring.get_app()
    return build_worker_status(app.ports.audit_store, _now_utc())
