"""Request bodies and thin response envelopes of the §2.10 contract (locked in Wave 0)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from core.models.base import DModel
from core.models.ids import ActionId, PlanId


class Me(DModel):
    role: str
    actor: str
    label: str
    may: list[str]


class RoleInfo(DModel):
    role: str
    actor: str
    label: str
    needs: str
    may: list[str]


class Ready(DModel):
    db: str
    migrations: str
    worker_heartbeat_age_s: float | None


class ServiceInfo(DModel):
    name: str
    owner: str | None = None
    edge_path: bool = False
    objective: float | None = None


class SloPut(DModel):
    yaml: str
    rationale: str = ""


class TelemetryQueryIn(DModel):
    port: Literal["metrics", "logs", "traces"]
    query: str
    run_id: str | None = None
    start: datetime | None = None
    end: datetime | None = None


class AttributionIn(DModel):
    decision: Literal["confirm", "correct", "decline"]
    object_kind: str | None = None
    object_name: str | None = None
    field: str | None = None
    mechanism: str | None = None
    rationale: str = ""


class IncidentPatch(DModel):
    severity: Literal["SEV-1", "SEV-2", "SEV-3", "UNATTRIBUTED"] | None = None
    status: Literal["NEEDS_REVIEW"] | None = None
    reason: str


class PlanCreate(DModel):
    actions: list[str] | None = None
    rationale: str = ""


class ApprovalIn(DModel):
    plan_id: PlanId
    action_id: ActionId | None = None
    decision: Literal["approve", "reject", "escalate"]
    edited_args: dict[str, Any] | None = None
    rationale: str


class ActionIn(DModel):
    plan_id: PlanId
    action_id: ActionId
    action: str
    target: str
    actor: str
    idempotency_key: str = Field(min_length=8)


class VerificationIn(DModel):
    outcome: Literal["recorded", "not_recovered"] = "recorded"
    rationale: str = ""


class ClosureIn(DModel):
    recovery: Literal["recovered", "partially_recovered", "not_recovered"]
    rationale: str


class ReasonIn(DModel):
    reason: str


class AutonomyPut(DModel):
    level: Literal["L0", "L1", "L2", "L3"]
    incident_id: str | None = None
    rationale: str = ""


class AutonomyState(DModel):
    default: Literal["L0", "L1", "L2", "L3"]
    per_incident: dict[str, str] = Field(default_factory=dict)
    kill_switch: bool = False


class KillSwitchIn(DModel):
    on: bool
    rationale: str


class ReplayIn(DModel):
    reading: Literal["corrected", "part1"] = "corrected"
    variant: str | None = None
    seed_dir: str | None = None


class ReplayOut(DModel):
    run_id: str
    incident_ids: list[str] = Field(default_factory=list)


class ReseedIn(DModel):
    seed: int


class FaultOut(DModel):
    fault: str
    command: str
    local_only: bool = True


class AdaptersPut(DModel):
    changes: dict[str, str]


class Page(DModel):
    items: list[dict[str, Any]] = Field(default_factory=list)
    total: int = 0
    next_offset: int | None = None
