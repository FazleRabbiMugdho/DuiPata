from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from .base import DModel


class SourceStatus(DModel):
    name: str
    status: Literal["OK", "DEGRADED", "DOWN"]
    since: datetime | None = None
    detail: str | None = None
    gaps: list[str] = Field(default_factory=list)


class AlertStatus(DModel):
    id: str
    name: str
    state: Literal["firing", "ok", "pending"]
    evidence: list[str] = Field(default_factory=list)
    # R13: every alert states its condition, window and recovery, and when it last fired and cleared
    severity: str | None = None
    condition: str | None = None
    recovery: str | None = None
    window: str | None = None
    last_fired: datetime | None = None
    last_cleared: datetime | None = None
    value: dict[str, Any] | None = None


class WorkerStatus(DModel):
    instance: str | None = None
    heartbeat_age_s: float | None = None
    queue_depth: int = 0
    oldest_age_s: float | None = None
    done: int = 0
    failed: int = 0
    api_instances_seen: list[str] = Field(default_factory=list)
    sample: bool = False


class HealthSnapshot(DModel):
    request_rate_per_min: float | None = None
    latency_p95_ms: float | None = None
    own_slo: float | None = None
    per_service_burn: dict[str, float] = Field(default_factory=dict)
    budget_remaining: float | None = None
    excluded_by_rule: dict[str, int] = Field(default_factory=dict)
    sources: list[SourceStatus] = Field(default_factory=list)
    alerts: list[AlertStatus] = Field(default_factory=list)
    sample: bool = False
    # 14B / R13 additions (all optional, filled by GET /platform/health)
    services: list[dict[str, Any]] = Field(default_factory=list)
    worker: dict[str, Any] | None = None
    own: dict[str, Any] | None = None
    llm: dict[str, Any] | None = None
    monitoring_blind: dict[str, Any] | None = None
    instances_seen: list[dict[str, Any]] = Field(default_factory=list)


class ScenarioInfo(DModel):
    id: str
    title: str
    kind: Literal["part1", "advanced", "variant", "agentic"]
    readings: list[str] = Field(default_factory=lambda: ["corrected", "part1"])
    summary: str = ""
    expected: dict[str, Any] = Field(default_factory=dict)


class AdapterChoice(DModel):
    port: str
    current: str
    options: list[str]


class AdapterMatrix(DModel):
    ports: list[AdapterChoice]
    endpoints: dict[str, str] = Field(default_factory=dict)
