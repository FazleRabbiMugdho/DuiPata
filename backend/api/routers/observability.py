"""Track 1: Collect, Observe, Correlate and meta-observability (R1, R7, R8, R9, R13).

Wave 0A declares every endpoint with its final path, method and models. Bodies answer 501 NOT_BUILT until the
owning track replaces them. Do not rename paths or models: change requests go to docs/CONTRACT_CHANGES.md."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

import wiring
from core.models import AlertStatus, HealthSnapshot, SliResult, SourceStatus
from core.models.errors import NotFound, ValidationFailed

from .. import t1_service as t1
from ..deps import Caller, caller, require_permission
from ..schemas import (
    Page,
    ServiceInfo,
    SloPut,
    TelemetryQueryIn,
)

router = APIRouter()
TRACK = 1


def _jsonable(d: dict[str, Any]) -> dict[str, Any]:
    from fastapi.encoders import jsonable_encoder

    return jsonable_encoder(d)


@router.get("/services", response_model=list[ServiceInfo], summary="Directory, owner, edge-path membership")
def list_services(*, who: Annotated[Caller, Depends(caller)]) -> list[ServiceInfo]:
    app = wiring.get_app()
    store, cfg = app.ports.audit_store, t1.active_config(app)
    rid = t1.latest_run(store)
    ctx = (t1.run_meta(store, rid).get("context") or {}) if rid else {}
    known = {x["id"]: x for x in (ctx.get("services") or [])}
    names = list(dict.fromkeys([*cfg.slo.services, *known]))
    return [
        ServiceInfo(
            name=n,
            owner=known.get(n, {}).get("owner"),
            edge_path=bool(
                known.get(n, {}).get("edge_path", n in cfg.slo.services and cfg.slo.services[n].edge_path)
            ),
            objective=cfg.slo.services[n].objective if n in cfg.slo.services else None,
        )
        for n in names
    ]


@router.get(
    "/slo", response_model=dict[str, Any], summary="Objectives, windows, exclusions, ladder, page thresholds"
)
def get_slo(*, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    app = wiring.get_app()
    cfg = t1.active_config(app)
    return {
        "snapshot_id": cfg.snapshot_id,
        "slo_snapshot_id": cfg.snapshots["slo"].id,
        "yaml": cfg.snapshots["slo"].yaml,
        "config": cfg.slo.model_dump(mode="json"),
    }


@router.put(
    "/slo",
    response_model=dict[str, Any],
    summary="Write a new snapshot and recompute (platform-engineer)",
    dependencies=[Depends(require_permission("edit_slo"))],
)
def put_slo(*, body: SloPut, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    from pydantic import ValidationError

    try:
        return t1.save_slo(wiring.get_app(), body.yaml, who.actor, who.role)
    except (ValidationError, ValueError) as exc:
        raise ValidationFailed("slo.yaml is not valid", field="yaml", errors=str(exc)[:600]) from exc


@router.get(
    "/sli/{service}",
    response_model=SliResult,
    summary="SLI with exclusions, SLI-without-each, burn per window, tiers, budget and served_by path",
)
def get_sli(
    *,
    service: str,
    run_id: str | None = None,
    reading: Literal["corrected", "part1"] | None = None,
    history_assumption: Literal["sustained", "clean"] | None = None,
    objective: float | None = None,
    budgeting: Literal["occurrences", "timeslices"] | None = None,
    who: Annotated[Caller, Depends(caller)],
) -> SliResult:
    app = wiring.get_app()
    cfg = t1.active_config(app)
    if service not in cfg.slo.services:
        raise NotFound(f"no SLO is configured for '{service}'", kind="service", id=service)
    rid = t1.resolve_run(app.ports.audit_store, run_id, reading)
    obs, _ = t1.compute(
        app, rid, reading=reading, history=history_assumption, objective=objective, budgeting=budgeting
    )
    return obs.sli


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
    store = wiring.get_app().ports.audit_store
    rid = run_id
    t1.run_meta(store, rid)
    flt: dict[str, Any] = {"offset": offset, "limit": limit}
    if start:
        flt["start"] = start
    if end:
        flt["end"] = end
    rows = store.query_observations(rid, kind, flt)
    items = [{**r, **({"ts": r["ts"].isoformat()} if r.get("ts") else {})} for r in rows]
    return Page(
        items=[_jsonable(i) for i in items],
        total=len(items) + offset,
        next_offset=offset + limit if len(items) == limit else None,
    )


@router.post(
    "/telemetry/query",
    response_model=dict[str, Any],
    summary="Run a PromQL/LogQL/TraceQL or fixture query through the port; returns rows plus a query-log entry",
)
def telemetry_query(*, body: TelemetryQueryIn, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    return t1.telemetry_query(wiring.get_app(), body)


@router.get(
    "/sources", response_model=list[SourceStatus], summary="Source status OK/DEGRADED/DOWN, since, gaps"
)
def list_sources(*, who: Annotated[Caller, Depends(caller)]) -> list[SourceStatus]:
    return t1.sources(wiring.get_app())


@router.get(
    "/platform/health",
    response_model=HealthSnapshot,
    summary="Request rate, latency, own SLO, per-service burn, budget, excluded counts per rule",
)
def platform_health(*, who: Annotated[Caller, Depends(caller)]) -> HealthSnapshot:
    from .. import health_checks

    return health_checks.health(wiring.get_app())


@router.get(
    "/alerts", response_model=list[AlertStatus], summary="The three 14B alerts plus the dead-man's switch"
)
def list_alerts(*, who: Annotated[Caller, Depends(caller)]) -> list[AlertStatus]:
    from .. import health_checks

    return health_checks.alerts_view(wiring.get_app())


@router.get("/export/openslo/{service}", response_class=PlainTextResponse, summary="OpenSLO YAML (R8)")
def export_openslo(*, service: str, who: Annotated[Caller, Depends(caller)]) -> PlainTextResponse:
    from fastapi.responses import Response

    cfg = t1.active_config(wiring.get_app())
    if service not in cfg.slo.services:
        raise NotFound(f"no SLO is configured for '{service}'", kind="service", id=service)
    from core.observe.export import openslo

    return Response(openslo(service, cfg.slo.services[service]), media_type="application/yaml")


@router.get(
    "/export/prometheus-rules/{service}",
    response_class=PlainTextResponse,
    summary="Prometheus rule YAML (R8)",
)
def export_prometheus_rules(*, service: str, who: Annotated[Caller, Depends(caller)]) -> PlainTextResponse:
    from fastapi.responses import Response

    cfg = t1.active_config(wiring.get_app())
    if service not in cfg.slo.services:
        raise NotFound(f"no SLO is configured for '{service}'", kind="service", id=service)
    from core.observe.export import prometheus_rules

    return Response(
        prometheus_rules(service, cfg.slo.services[service], cfg.slo.burn_rate_ladder),
        media_type="application/yaml",
    )


@router.get(
    "/sli/{service}/advanced",
    response_model=dict[str, Any],
    summary="Part II findings for a 72 h run: latency SLI, merchants, routes, sparklines",
)
def get_sli_advanced(
    *,
    service: str,
    run_id: str | None = None,
    objective: float | None = None,
    budgeting: Literal["occurrences", "timeslices"] | None = None,
    who: Annotated[Caller, Depends(caller)],
) -> dict[str, Any]:
    """Added by Track 1 (docs/CONTRACT_CHANGES.md): the extras the SliResult has no room for."""
    app = wiring.get_app()
    cfg = t1.active_config(app)
    if service not in cfg.slo.services:
        raise NotFound(f"no SLO is configured for '{service}'", kind="service", id=service)
    rid = t1.resolve_run(app.ports.audit_store, run_id, None)
    obs, _ = t1.compute(app, rid, objective=objective, budgeting=budgeting)
    return {"run_id": rid, "available": bool(obs.extras), **obs.extras}
