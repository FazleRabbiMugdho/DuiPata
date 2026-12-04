from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from .base import DModel
from .ids import ActionId, EvidenceId, IncidentId, PlanId
from .slo import EvidenceLabel


class ActionRecord(DModel):
    id: ActionId
    incident_id: IncidentId
    plan_id: PlanId
    action: str
    target: str
    idempotency_key: str
    status: Literal["pending", "in_progress", "done", "failed", "replayed", "refused", "compensated"]
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    replay_count: int = 0
    evidence_label: EvidenceLabel = "simulated"


class Approval(DModel):
    plan_id: PlanId
    action_id: ActionId | None = None
    decision: Literal["approve", "reject", "escalate"]
    approver: str
    role: str
    args_hash: str | None = None
    edited_args: dict[str, Any] | None = None
    rationale: str
    ts: datetime | None = None


class VerificationWindow(DModel):
    name: str
    error_rate: float
    ok: bool


class Verification(DModel):
    cause_removed: bool
    symptom_resolved: bool
    windows: list[VerificationWindow] = Field(default_factory=list)
    held_for_minutes: float = 0.0
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    evidence_label: EvidenceLabel = "simulated"


class Closure(DModel):
    recovery: Literal["recovered", "partially_recovered", "not_recovered"]
    budget_consumed: float
    budget_consumed_pct: float
    closer: str
    rationale: str
