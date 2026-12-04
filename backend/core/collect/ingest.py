"""Collect (R7, Part I): write a run's telemetry through the AuditStore. Replaying the same run is a no-op (dedupe)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from core.models.telemetry import ChangeEvent, LogLine, MetricSeries, TraceSpan


class RunBundle(Protocol):
    """The shape Collect needs. adapters.fixtures.ScenarioBundle satisfies it; so would a live-collector snapshot."""

    scenario: str
    kind: str
    reading: str
    window: Any
    context: Any
    requests: list[Any]
    metric_series: list[MetricSeries]
    counters: list[MetricSeries]
    log_lines: list[LogLine]
    trace_spans: list[TraceSpan]
    change_events: list[ChangeEvent]


def entity_of(labels: dict[str, str], name: str) -> str:
    """Normalised identity a series belongs to (exact, never fuzzy)."""
    for k in ("service", "destination_service", "workload", "deployment", "pod", "cluster"):
        if labels.get(k):
            return labels[k].split("|")[-1].split(".")[0] if k == "cluster" else labels[k]
    return name


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def request_rows(bundle: RunBundle) -> list[dict[str, Any]]:
    return [
        {
            "id": r.id,
            "ts": r.timestamp,
            "route": r.route,
            "service": r.service,
            "outcome": r.outcome,
            "attempt_number": r.attempt_number,
            "is_canary": r.is_canary,
            "mesh_rejected": r.mesh_rejected,
            "latency_ms": r.latency_ms,
        }
        for r in bundle.requests
    ]


def observation_rows(bundle: RunBundle) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for m in [*bundle.metric_series, *bundle.counters]:
        kind = "counter" if m in bundle.counters else "metric"
        rows.append(
            {
                "id": m.id,
                "source": "fixture",
                "kind": kind,
                "entity": entity_of(m.labels, m.name),
                "window_start": m.window_start,
                "window_end": m.window_end,
                "payload": m.model_dump(mode="json"),
            }
        )
    for ln in bundle.log_lines:
        rows.append(
            {
                "id": ln.id,
                "source": "fixture",
                "kind": "log",
                "entity": ln.service,
                "window_start": ln.timestamp,
                "window_end": ln.timestamp,
                "payload": ln.model_dump(mode="json"),
            }
        )
    for sp in bundle.trace_spans:
        rows.append(
            {
                "id": sp.id,
                "source": "fixture",
                "kind": "span",
                "entity": sp.service,
                "window_start": sp.start,
                "window_end": sp.end,
                "payload": sp.model_dump(mode="json"),
            }
        )
    for ch in bundle.change_events:
        at = ch.last_touch()
        rows.append(
            {
                "id": ch.id,
                "source": ch.source,
                "kind": "change",
                "entity": ch.object_name or ch.path or ch.source,
                "window_start": at,
                "window_end": at,
                "payload": ch.model_dump(mode="json"),
            }
        )
    return rows


def run_meta(bundle: RunBundle) -> dict[str, Any]:
    w = bundle.window
    ctx = bundle.context.model_dump(mode="json") if hasattr(bundle.context, "model_dump") else {}
    return {
        "scenario": bundle.scenario,
        "kind": bundle.kind,
        "reading": bundle.reading,
        "window_start": _iso(w.start),
        "window_end": _iso(w.end),
        "step_seconds": w.step_seconds,
        "points": w.points,
        "rps": w.rps,
        "data_seconds": int((w.end - w.start).total_seconds()),
        "context": ctx,
    }


def ingest(store: Any, run_id: str, bundle: RunBundle) -> dict[str, int]:
    """Idempotent: a second call with the same run_id and data writes nothing new."""
    store.platform_state_set(f"run_meta:{run_id}", run_meta(bundle))
    store.platform_state_set("latest_run", run_id)
    new_requests = store.put_requests(run_id, request_rows(bundle))
    new_obs = store.put_observations(run_id, observation_rows(bundle))
    return {
        "requests": len(bundle.requests),
        "observations": len(observation_rows(bundle)),
        "new_requests": new_requests,
        "new_observations": new_obs,
    }
