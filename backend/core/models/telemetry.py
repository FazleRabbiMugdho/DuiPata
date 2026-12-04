"""Normalised telemetry. Produced by adapters (ACL), consumed by core."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from .base import DModel, LooseModel


class RequestObservation(LooseModel):
    id: str
    timestamp: datetime
    route: str
    service: str = "payments-api"
    outcome: str
    attempt_number: int = 1
    is_canary: bool = False
    mesh_rejected: bool = False
    latency_ms: int | None = None
    raw_ts: str | None = None
    acl_notes: list[str] = Field(default_factory=list)


class MetricPoint(DModel):
    ts: datetime
    value: float | None  # None = scrape gap, never zero


class MetricSeries(DModel):
    id: str
    name: str
    labels: dict[str, str] = Field(default_factory=dict)
    type: Literal["counter", "gauge", "histogram"] = "gauge"
    points: list[MetricPoint] = Field(default_factory=list)
    window_start: datetime | None = None
    window_end: datetime | None = None
    acl_notes: list[str] = Field(default_factory=list)


CounterSeries = MetricSeries


class LogLine(LooseModel):
    id: str
    timestamp: datetime
    service: str
    severity: str = "INFO"
    message: str = ""
    trace_id: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    structured: dict[str, Any] = Field(default_factory=dict)
    raw_ts: str | None = None
    acl_notes: list[str] = Field(default_factory=list)


class TraceSpan(LooseModel):
    id: str
    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    service: str
    name: str = ""
    kind: Literal["SERVER", "CLIENT", "INTERNAL", "PRODUCER", "CONSUMER"] = "INTERNAL"
    status: Literal["OK", "ERROR", "UNSET"] = "UNSET"
    start: datetime | None = None
    end: datetime | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    acl_notes: list[str] = Field(default_factory=list)


class ChangeEvent(LooseModel):
    id: str
    source: Literal["git", "gitops", "k8s_audit", "feature_flag"]
    object_kind: str | None = None
    object_name: str | None = None
    repository: str | None = None
    path: str | None = None
    field: str | None = None
    previous_value: Any = None
    current_value: Any = None
    commit_sha: str | None = None
    author: str | None = None
    merged_by: str | None = None
    signed: bool | None = None
    squash: bool | None = None
    is_emergency: bool = False
    change_record: str | None = None
    message: str = ""
    committed_at: datetime | None = None
    merged_at: datetime | None = None
    synced_at: datetime | None = None
    acl_notes: list[str] = Field(default_factory=list)

    def last_touch(self) -> datetime | None:
        stamps = [t for t in (self.committed_at, self.merged_at, self.synced_at) if t is not None]
        return max(stamps) if stamps else None
