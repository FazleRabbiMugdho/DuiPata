from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from .base import DModel
from .ids import IncidentId


class GuardrailDecision(DModel):
    layer: Literal["input", "tool", "output", "policy", "budget"]
    verdict: Literal["allow", "reject", "flag"]
    reason: str


class ToolCall(DModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


class TrajectoryStep(DModel):
    incident_id: IncidentId
    step: int
    role: Literal["triage", "attribution", "planner", "verifier"]
    input_digest: str
    reasoning_summary: str = Field(max_length=300)
    tool: str | None = None
    args: dict[str, Any] | None = None
    result_digest: str | None = None
    guardrail_decisions: list[GuardrailDecision] = Field(default_factory=list)
    duration_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    ts: datetime | None = None
    sample: bool = False
