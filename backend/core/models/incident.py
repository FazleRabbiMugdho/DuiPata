from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from .attribution import Attribution, NeedsReview
from .base import DModel
from .decide import BlastRadius, Severity
from .ids import IncidentId, RunId
from .plan import Plan
from .slo import SliResult

Status = Literal[
    "DETECTED",
    "ATTRIBUTING",
    "ATTRIBUTED",
    "NEEDS_REVIEW",
    "PLANNING",
    "AWAITING_APPROVAL",
    "EXECUTING",
    "VERIFYING",
    "RESOLVED",
    "ESCALATED",
]


class Incident(DModel):
    id: IncidentId
    run_id: RunId
    scenario: str | None = None
    service: str | None = None
    summary: str
    severity: str
    severity_reason: str
    status: Status
    pipeline_status: str
    decision_status: str
    autonomy_level: Literal["L0", "L1", "L2", "L3"] = "L1"
    error_budget_consumed: float | None = None
    error_budget_remaining: float | None = None
    updated_at: datetime | None = None
    sample: bool = False


class HistoryEntry(DModel):
    seq: int
    type: str
    actor: str
    role: str
    decision_source: str
    ts: datetime
    note: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class IncidentDetail(DModel):
    incident: Incident
    indicator: SliResult | None = None
    attribution: Attribution | None = None
    needs_review: NeedsReview | None = None
    blast_radius: BlastRadius | None = None
    severity: Severity | None = None
    plan: Plan | None = None
    history: list[HistoryEntry] = Field(default_factory=list)
