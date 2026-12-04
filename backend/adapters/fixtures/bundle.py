"""ScenarioBundle: one typed shape for every fixture family (Part I compact, corrected, advanced, variants, agentic)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from core.models.base import DModel
from core.models.telemetry import ChangeEvent, LogLine, MetricSeries, RequestObservation, TraceSpan


class FixtureWindow(DModel):
    start: datetime
    end: datetime
    step_seconds: int | None = None
    points: int | None = None
    rps: float | None = None


class FixtureService(DModel):
    id: str
    owner: str | None = None
    edge_path: bool = False


class FixtureContext(DModel):
    """Scenario facts. A key the fixture does not carry is None; nothing is invented."""

    services: list[FixtureService] | None = None
    edge_path: Any = None
    declared_emergency_pattern: str | None = None
    decision_time: datetime | None = None
    pods: Any = None  # {service: [pod, ...]}
    active_canary_routes: Any = None
    retry_policy: dict[str, Any] | None = None
    remediation_attempt: dict[str, Any] | None = None
    controllers: list[dict[str, Any]] | None = None
    sync_windows: list[dict[str, Any]] | None = None
    waypoints: list[Any] | None = None
    mesh_mode: str | None = None
    protocol: str | None = None
    proxy_stats_matcher: dict[str, Any] | None = None
    human_principals: list[str] | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class ScenarioBundle(DModel):
    kind: Literal["part1", "advanced", "variant", "agentic"]
    scenario: str
    title: str
    reading: Literal["corrected", "part1", "n/a"] = "n/a"
    corrections: list[str] = Field(default_factory=list)
    errata: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    source_file: str
    window: FixtureWindow
    context: FixtureContext
    requests: list[RequestObservation] = Field(default_factory=list)
    metric_series: list[MetricSeries] = Field(default_factory=list)
    counters: list[MetricSeries] = Field(default_factory=list)
    log_lines: list[LogLine] = Field(default_factory=list)
    trace_spans: list[TraceSpan] = Field(default_factory=list)
    change_events: list[ChangeEvent] = Field(default_factory=list)
    llm_faults: dict[str, Any] | None = None

    def clock_time(self) -> datetime:
        """The Clock port reads this: decision_time, else window.end (recency rules match the statement)."""
        return self.context.decision_time or self.window.end
