"""Value types crossing the ports. Pure Pydantic, so adapters and core share one contract."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from core.models.base import DModel
from core.models.telemetry import ChangeEvent, LogLine, MetricSeries, TraceSpan


class FixtureQuery(DModel):
    """Answers the same port calls as a live PromQL/LogQL/TraceQL query."""

    kind: Literal["metric", "counter", "log", "span", "request", "change"]
    filters: dict[str, Any] = Field(default_factory=dict)
    start: datetime | None = None
    end: datetime | None = None


class MetricResult(DModel):
    series: list[MetricSeries] = Field(default_factory=list)
    query: str = ""
    served_by: Literal["primary", "backup"] = "primary"


class LogResult(DModel):
    lines: list[LogLine] = Field(default_factory=list)
    query: str = ""


class TraceResult(DModel):
    spans: list[TraceSpan] = Field(default_factory=list)
    query: str = ""
    partial: bool = False


class ActionOutcome(DModel):
    status: Literal["applied", "replayed", "dry_run", "refused", "failed"]
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    detail: str = ""
    evidence_label: Literal["implemented", "simulated", "measured", "proposed"] = "simulated"


class RawModelOutput(DModel):
    """Untrusted model text. The Anti-Corruption Layer (guardrails/output.py) validates it."""

    text: str
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    duration_ms: int = 0


class BucketCount(DModel):
    bucket: dict[str, Any]
    count: int


class AppendBatch(DModel):
    stream_id: str
    events: list[Any]
    expected_seq: int
    outbox_rows: list[dict[str, Any]] = Field(default_factory=list)


class OutboxStats(DModel):
    depth: int = 0
    oldest_age_s: float | None = None
    done: int = 0
    failed: int = 0
    dead: int = 0


__all__ = [
    "ActionOutcome",
    "AppendBatch",
    "BucketCount",
    "ChangeEvent",
    "FixtureQuery",
    "LogResult",
    "MetricResult",
    "OutboxStats",
    "RawModelOutput",
    "TraceResult",
]
