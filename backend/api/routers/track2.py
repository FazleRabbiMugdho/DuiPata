"""Track 2: Bounded agent, attribution, guardrails and learning (R2, R3, R10, R14, R15, R16).

Wave 0A declares every endpoint with its final path, method and models. Bodies answer 501 NOT_BUILT until the
owning track replaces them. Do not rename paths or models: change requests go to docs/CONTRACT_CHANGES.md."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from core.models import BlastRadius, CalibrationReport, ChangeEvent, CourtEntry, TrajectoryStep

from ..deps import Caller, caller, require_permission
from ..errors import not_built
from ..schemas import (
    AttributionIn,
)

router = APIRouter()
TRACK = 2


@router.get(
    "/incidents/{incident_id}/court",
    response_model=list[CourtEntry],
    summary="Hypotheses x predicted signals with verdicts and evidence links",
)
def get_court(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> list[CourtEntry]:
    raise not_built(TRACK, "GET /incidents/{incident_id}/court")


@router.post(
    "/incidents/{incident_id}/attribution",
    response_model=dict[str, Any],
    summary="Confirm, correct or decline an attribution; a correction stores a Correction",
    dependencies=[Depends(require_permission("confirm_attribution"))],
)
def post_attribution(
    *, incident_id: str, body: AttributionIn, who: Annotated[Caller, Depends(caller)]
) -> dict[str, Any]:
    raise not_built(TRACK, "POST /incidents/{incident_id}/attribution")


@router.get(
    "/incidents/{incident_id}/blast-radius",
    response_model=BlastRadius,
    summary="Affected services, routes, merchants; internal vs user-visible; amplification",
)
def get_blast_radius(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> BlastRadius:
    raise not_built(TRACK, "GET /incidents/{incident_id}/blast-radius")


@router.get(
    "/incidents/{incident_id}/trajectory",
    response_model=list[TrajectoryStep],
    summary="Agent steps for replay",
)
def get_trajectory(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> list[TrajectoryStep]:
    raise not_built(TRACK, "GET /incidents/{incident_id}/trajectory")


@router.post(
    "/incidents/{incident_id}/agent/run",
    response_model=dict[str, Any],
    summary="Enqueue an agent run (outbox run_agent)",
)
def agent_run(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    raise not_built(TRACK, "POST /incidents/{incident_id}/agent/run")


@router.post(
    "/incidents/{incident_id}/agent/takeover",
    response_model=dict[str, Any],
    summary="A human takes over; the agent stops at its next step",
)
def agent_takeover(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    raise not_built(TRACK, "POST /incidents/{incident_id}/agent/takeover")


@router.get("/changes", response_model=list[ChangeEvent], summary="Change events from the four sources")
def list_changes(
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    sources: str | None = None,
    object: str | None = None,
    who: Annotated[Caller, Depends(caller)],
) -> list[ChangeEvent]:
    raise not_built(TRACK, "GET /changes")


@router.get(
    "/revisions", response_model=list[ChangeEvent], summary="Revisions with author, merger and message"
)
def list_revisions(
    *, repository: str | None = None, path: str | None = None, who: Annotated[Caller, Depends(caller)]
) -> list[ChangeEvent]:
    raise not_built(TRACK, "GET /revisions")


@router.get(
    "/calibration",
    response_model=CalibrationReport,
    summary="Precision, correct abstention, evidence-path validity, coverage",
)
def get_calibration(*, who: Annotated[Caller, Depends(caller)]) -> CalibrationReport:
    raise not_built(TRACK, "GET /calibration")


@router.get(
    "/incidents/{incident_id}/pir",
    response_class=PlainTextResponse,
    summary="Post-incident review (markdown) built from history",
)
def get_pir(*, incident_id: str, who: Annotated[Caller, Depends(caller)]) -> PlainTextResponse:
    raise not_built(TRACK, "GET /incidents/{incident_id}/pir")
