from __future__ import annotations

from typing import Any, Literal

from .base import DModel
from .ids import IncidentId


class Correction(DModel):
    id: str
    incident_id: IncidentId
    kind: Literal["attribution_override", "plan_edit", "severity_change"]
    pattern_key: str  # mechanism + object_kind + field, never record ids
    before: dict[str, Any]
    after: dict[str, Any]
    rationale: str
    actor: str
    role: str


class CalibrationReport(DModel):
    precision: float | None = None
    correct_abstention: float | None = None
    evidence_path_validity: float | None = None
    coverage: float | None = None
    n_incidents: int = 0
    note: str | None = None
