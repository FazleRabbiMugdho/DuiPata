from __future__ import annotations

from typing import Literal

from pydantic import Field

from .base import DModel
from .ids import EvidenceId
from .slo import EvidenceLabel
from .telemetry import ChangeEvent, LogLine, MetricSeries, TraceSpan


class EvidenceRef(DModel):
    id: EvidenceId
    kind: Literal["metric", "log", "span", "commit", "request", "counter", "change"]
    query: str
    label: EvidenceLabel = "measured"


class Gap(DModel):
    kind: str
    what: str
    why: str


class EvidenceSet(DModel):
    metrics: list[MetricSeries] = Field(default_factory=list)
    logs: list[LogLine] = Field(default_factory=list)
    spans: list[TraceSpan] = Field(default_factory=list)
    changes: list[ChangeEvent] = Field(default_factory=list)
    gaps: list[Gap] = Field(default_factory=list)
    query_log: list[str] = Field(default_factory=list)
