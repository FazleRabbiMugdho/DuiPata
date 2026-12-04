"""SLI, burn-rate and budget results (R1, R8)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .base import DModel

EvidenceLabel = Literal["implemented", "simulated", "measured", "proposed"]


class ExclusionResult(DModel):
    rule_id: str
    removed: int
    explanation: str


class BurnWindow(DModel):
    window: str
    error_rate: float
    burn: float
    good: int | None = None
    total: int | None = None
    # R8: a window that contains scrape gaps says so; a window with no usable points is NO_DATA, never zero
    gap_points: int = 0
    no_data: bool = False


class TierDecision(DModel):
    tier: int
    long: str
    short: str
    factor: float
    long_burn: float
    short_burn: float
    fired: bool
    action: str = "page"
    state: Literal["firing", "ok", "no_data"] = "ok"


class BudgetStatus(DModel):
    total: float
    consumed: float
    remaining: float
    consumed_pct: float


class SliResult(DModel):
    service: str
    reading: Literal["corrected", "part1"] = "corrected"
    history_assumption: Literal["sustained", "clean"] = "sustained"
    good: int
    total: int
    sli: float
    error_rate: float
    exclusions: list[ExclusionResult] = Field(default_factory=list)
    sli_without: dict[str, float] = Field(default_factory=dict)
    single_window_burn: float
    windows: list[BurnWindow] = Field(default_factory=list)
    tiers: list[TierDecision] = Field(default_factory=list)
    budget: BudgetStatus
    served_by: Literal["primary", "backup"] = "primary"
    path_agreement: bool = True
    # R1 dual path (App. A.3): the SLI each path computed on its own; None when that path was unavailable
    request_path_sli: float | None = None
    metric_path_sli: float | None = None
    path_diff_pp: float | None = None
    assumption_note: str | None = None
    canary_health: float | None = None
    shed_rate: float | None = None
    config_snapshot_id: str
    evidence_label: EvidenceLabel = "measured"
    sample: bool = False
