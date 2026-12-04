"""Track 4: Operator command center, scenario and variant runner, tests and judging deliverables.

Wave 0A declares every endpoint with its final path, method and models. Bodies answer 501 NOT_BUILT until the
owning track replaces them. Do not rename paths or models: change requests go to docs/CONTRACT_CHANGES.md."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends

from core.models import AdapterMatrix, ScenarioInfo

from ..deps import Caller, caller, require_permission
from ..errors import not_built
from ..schemas import (
    AdaptersPut,
    FaultOut,
    ReplayIn,
    ReplayOut,
    ReseedIn,
)

router = APIRouter()
TRACK = 4


@router.get(
    "/scenarios",
    response_model=list[ScenarioInfo],
    summary="A-H (part1 and corrected), I-Q, R and the 10 variants",
)
def list_scenarios(*, who: Annotated[Caller, Depends(caller)]) -> list[ScenarioInfo]:
    raise not_built(TRACK, "GET /scenarios")


@router.post(
    "/scenarios/reseed",
    response_model=dict[str, Any],
    summary="Regenerate and rename fixtures into data/fixtures-seed-<seed>; rerun A-H",
    dependencies=[Depends(require_permission("run_scenarios"))],
)
def reseed(*, body: ReseedIn, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    raise not_built(TRACK, "POST /scenarios/reseed")


@router.post(
    "/scenarios/{scenario_id}/replay",
    response_model=ReplayOut,
    summary="Start a replay run; returns run_id and incident_ids",
    dependencies=[Depends(require_permission("run_scenarios"))],
)
def replay_scenario(
    *, scenario_id: str, body: ReplayIn, who: Annotated[Caller, Depends(caller)]
) -> ReplayOut:
    raise not_built(TRACK, "POST /scenarios/{scenario_id}/replay")


@router.post(
    "/faults/{name}",
    response_model=FaultOut,
    summary="Local-only fault injection; returns the command run",
    dependencies=[Depends(require_permission("run_scenarios"))],
)
def inject_fault(
    *,
    name: Literal["collector_outage", "kill_worker", "kill_api1", "llm_outage", "split_sampler"],
    who: Annotated[Caller, Depends(caller)],
) -> FaultOut:
    raise not_built(TRACK, "POST /faults/{name}")


@router.get("/adapters", response_model=AdapterMatrix, summary="Port -> adapter matrix")
def get_adapters(*, who: Annotated[Caller, Depends(caller)]) -> AdapterMatrix:
    raise not_built(TRACK, "GET /adapters")


@router.put(
    "/adapters",
    response_model=AdapterMatrix,
    summary="Config-only adapter swap",
    dependencies=[Depends(require_permission("swap_adapters"))],
)
def put_adapters(*, body: AdaptersPut, who: Annotated[Caller, Depends(caller)]) -> AdapterMatrix:
    raise not_built(TRACK, "PUT /adapters")


@router.post(
    "/adapters/reload",
    response_model=AdapterMatrix,
    summary="Re-read config/adapters.yaml and rewire ports",
    dependencies=[Depends(require_permission("swap_adapters"))],
)
def reload_adapters(*, who: Annotated[Caller, Depends(caller)]) -> AdapterMatrix:
    raise not_built(TRACK, "POST /adapters/reload")
