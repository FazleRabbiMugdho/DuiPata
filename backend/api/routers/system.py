"""W0A-owned endpoints: liveness, readiness, identity."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

import wiring
from core.models.errors import ErrorBody

from ..deps import Caller, caller
from ..roles import ROLES
from ..schemas import Me, Ready, RoleInfo

router = APIRouter()
MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
HEARTBEAT_MAX_AGE_S = 15


@router.get("/healthz", summary="Process liveness")
def healthz() -> dict[str, str]:
    return {"status": "ok", "instance": os.environ.get("DUIPATA_INSTANCE", "local")}


@router.get(
    "/ready",
    response_model=Ready,
    responses={503: {"model": ErrorBody}},
    summary="200 only if Postgres is reachable, migrations are at head and the worker heartbeat is fresh",
)
def ready() -> Any:
    store = wiring.get_app().ports.audit_store
    failing: list[str] = []
    detail: dict[str, Any] = {}
    age: float | None = None
    db_ok = store.ping()
    if not db_ok:
        failing.append("db")
    else:
        want = sorted(p.name for p in MIGRATIONS_DIR.glob("*.sql"))
        applied = store.applied_migrations()
        missing = [m for m in want if m not in applied]
        if missing:
            failing.append("migrations")
            detail["pending_migrations"] = missing
        hb = store.platform_state_get("worker_heartbeat")
        if hb and hb.get("ts"):
            age = (datetime.now(UTC) - datetime.fromisoformat(hb["ts"])).total_seconds()
        if age is None or age > HEARTBEAT_MAX_AGE_S:
            failing.append("worker")
            detail["worker_heartbeat_age_s"] = age
    if failing:
        body = ErrorBody(
            error="NOT_READY",
            message=f"not ready: {', '.join(failing)}",
            detail={"failing": failing, **detail},
        )
        return JSONResponse(status_code=503, content=body.model_dump(mode="json"))
    return Ready(db="ok", migrations="head", worker_heartbeat_age_s=round(age or 0.0, 1))


@router.get("/me", response_model=Me, summary="Current role and actor")
def me(who: Annotated[Caller, Depends(caller)]) -> Me:
    info = ROLES[who.role]
    return Me(role=who.role, actor=who.actor, label=str(info["label"]), may=list(info["may"]))  # type: ignore[arg-type]


@router.get("/roles", response_model=list[RoleInfo], summary="Seeded roles (role switcher, no real auth)")
def roles() -> list[RoleInfo]:
    seeded: dict[str, Any] | None = None
    try:
        seeded = wiring.get_app().ports.audit_store.platform_state_get("roles")
    except Exception:  # noqa: BLE001  (store down: fall back to the static matrix, never fail the role switcher)
        seeded = None
    src = seeded or {r: {"role": r, **i} for r, i in ROLES.items()}
    return [
        RoleInfo(
            role=r, actor=str(v["actor"]), label=str(v["label"]), needs=str(v["needs"]), may=list(v["may"])
        )
        for r, v in src.items()
    ]
