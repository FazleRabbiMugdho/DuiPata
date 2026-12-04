"""Attribution and the Hypothesis Court (R2, R10). Support is a count, never a probability."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from .base import DModel
from .ids import EvidenceId
from .telemetry import ChangeEvent

CourtVerdict = Literal["SUPPORTED", "RULED_OUT", "INSUFFICIENT"]
SignalVerdict = Literal["observed", "contradicted", "unavailable"]


class Hypothesis(DModel):
    id: str
    mechanism: str
    object_kind: str
    object_name: str
    field: str | None = None
    claim: str
    proposed_by: Literal["ai_proposed", "rule_decided"] = "ai_proposed"


class SignalCheck(DModel):
    signal: str
    expected: str
    observed_value: Any = None
    verdict: SignalVerdict
    evidence_id: EvidenceId | None = None


class CourtEntry(DModel):
    hypothesis: Hypothesis
    checks: list[SignalCheck]
    verdict: CourtVerdict
    observed_count: int
    total_count: int
    note: str | None = None


class FieldChange(DModel):
    field: str
    previous_value: Any = None
    current_value: Any = None


class RuledOut(DModel):
    what: str
    why: str
    evidence_ids: list[EvidenceId] = Field(default_factory=list)


class Attribution(DModel):
    object_kind: str
    object_name: str
    fields: list[FieldChange] = Field(default_factory=list)
    change_event: ChangeEvent | None = None
    mechanism: str
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    ruled_out: list[RuledOut] = Field(default_factory=list)
    support_text: str  # "k of n predicted signals observed", never a percentage
    unknowns: list[str] = Field(default_factory=list)
    intent: Literal["deliberate_mitigation", "accidental", "unknown"] = "unknown"
    candidates: list[CourtEntry] = Field(default_factory=list)
    sources_searched: list[str] = Field(default_factory=list)


class NeedsReview(DModel):
    question: str
    missing: list[str] = Field(default_factory=list)
