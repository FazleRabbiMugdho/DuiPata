"""Track 1: Collect, Observe, Correlate and meta-observability (R1, R7, R8, R9, R13).

Wave 0A declares every endpoint with its final path, method and models. Bodies answer 501 NOT_BUILT until the
owning track replaces them. Do not rename paths or models: change requests go to docs/CONTRACT_CHANGES.md."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from core.models import AlertStatus, HealthSnapshot, SliResult, SourceStatus

from ..deps import Caller, caller, require_permission
from ..errors import not_built
from ..schemas import (
    Page,
    ServiceInfo,
    SloPut,
    TelemetryQueryIn,
)

router = APIRouter()
TRACK = 1


@router.get("/services", response_model=list[ServiceInfo], summary="Directory, owner, edge-path membership")
def list_services(*, who: Annotated[Caller, Depends(caller)]) -> list[ServiceInfo]:
    raise not_built(TRACK, "GET /services")


@router.get(
    "/slo", response_model=dict[str, Any], summary="Objectives, windows, exclusions, ladder, page thresholds"
)
def get_slo(*, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    raise not_built(TRACK, "GET /slo")


@router.put(
    "/slo",
    response_model=dict[str, Any],
    summary="Write a new snapshot and recompute (platform-engineer)",
    dependencies=[Depends(require_permission("edit_slo"))],
)
def put_slo(*, body: SloPut, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    raise not_built(TRACK, "PUT /slo")


@router.get(
    "/sli/{service}",
    response_model=SliResult,
    summary="SLI with exclusions, SLI-without-each, burn per window, tiers, budget and served_by path",
)
def get_sli(
    *,
    service: str,
    run_id: str | None = None,
    reading: Literal["corrected", "part1"] = "corrected",
    history_assumption: Literal["sustained", "clean"] | None = None,
    objective: float | None = None,
    who: Annotated[Caller, Depends(caller)],
) -> SliResult:
    raise not_built(TRACK, "GET /sli/{service}")


@router.get("/observations", response_model=Page, summary="Request rows (paged), metrics, logs, spans")
def list_observations(
    *,
    run_id: str,
    kind: Literal["request", "metric", "counter", "log", "span", "change"] = "request",
    start: datetime | None = None,
    end: datetime | None = None,
    offset: int = 0,
    limit: int = 100,
    who: Annotated[Caller, Depends(caller)],
) -> Page:
    raise not_built(TRACK, "GET /observations")


@router.post(
    "/telemetry/query",
    response_model=dict[str, Any],
    summary="Run a PromQL/LogQL/TraceQL or fixture query through the port; returns rows plus a query-log entry",
)
def telemetry_query(*, body: TelemetryQueryIn, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    raise not_built(TRACK, "POST /telemetry/query")


@router.get(
    "/sources", response_model=list[SourceStatus], summary="Source status OK/DEGRADED/DOWN, since, gaps"
)
def list_sources(*, who: Annotated[Caller, Depends(caller)]) -> list[SourceStatus]:
    raise not_built(TRACK, "GET /sources")


@router.get(
    "/platform/health",
    response_model=HealthSnapshot,
    summary="Request rate, latency, own SLO, per-service burn, budget, excluded counts per rule",
)
def platform_health(*, who: Annotated[Caller, Depends(caller)]) -> HealthSnapshot:
    raise not_built(TRACK, "GET /platform/health")


@router.get(
    "/alerts", response_model=list[AlertStatus], summary="The three 14B alerts plus the dead-man's switch"
)
def list_alerts(*, who: Annotated[Caller, Depends(caller)]) -> list[AlertStatus]:
    raise not_built(TRACK, "GET /alerts")


@router.get("/export/openslo/{service}", response_class=PlainTextResponse, summary="OpenSLO YAML (R8)")
def export_openslo(*, service: str, who: Annotated[Caller, Depends(caller)]) -> PlainTextResponse:
    raise not_built(TRACK, "GET /export/openslo/{service}")


@router.get(
    "/export/prometheus-rules/{service}",
    response_class=PlainTextResponse,
    summary="Prometheus rule YAML (R8)",
)
def export_prometheus_rules(*, service: str, who: Annotated[Caller, Depends(caller)]) -> PlainTextResponse:
    raise not_built(TRACK, "GET /export/prometheus-rules/{service}")
