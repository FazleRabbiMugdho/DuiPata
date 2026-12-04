from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from .base import DModel
from .ids import ActionId, IncidentId, PlanId

Verdict = Literal["PASS", "REQUIRE_APPROVAL", "REFUSE", "REWRITE"]
IdempotencyClass = Literal["idempotent", "non_idempotent", "irreversible"]


class GuardVerdict(DModel):
    guard: str
    verdict: Verdict
    reason: str
    error_code: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class PlanAction(DModel):
    id: ActionId
    action: str
    target: str
    args: dict[str, Any] = Field(default_factory=dict)
    ladder_level: int
    idempotency_class: IdempotencyClass = "idempotent"
    reversibility: bool = True
    blast_radius: int = 1
    requires_approval: bool = False
    guard_verdicts: list[GuardVerdict] = Field(default_factory=list)


class Plan(DModel):
    id: PlanId
    incident_id: IncidentId
    actions: list[PlanAction]
    approval_state: Literal["not_required", "pending", "approved", "rejected", "escalated"] = "pending"
    edited_from: PlanId | None = None
