"""Fixture adapters answer the same port calls as live PromQL/LogQL/TraceQL ones, over stored observations.

Every answer carries `query` rendered in the real query language, so an evidence link can show what to run.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from core.models.telemetry import LogLine, MetricSeries, TraceSpan
from core.ports.types import FixtureQuery, LogResult, MetricResult, TraceResult


def _filters(q: str | FixtureQuery) -> dict[str, Any]:
    if isinstance(q, FixtureQuery):
        return dict(q.filters)
    raise ValueError(
        "the fixture adapter takes a FixtureQuery; PromQL/LogQL/TraceQL text needs the live adapter"
    )


def selector(name: str, labels: dict[str, str], absent: list[str]) -> str:
    sel = ",".join([f'{k}="{v}"' for k, v in sorted(labels.items())] + [f'{k}=""' for k in absent])
    return f"{name}{{{sel}}}"


def promql(name: str, labels: dict[str, str], absent: list[str], start: datetime, end: datetime) -> str:
    secs = max(1, int((end - start).total_seconds()))
    rng = f"{secs // 60}m" if secs % 60 == 0 else f"{secs}s"
    return f"sum({selector(name, labels, absent)})[{rng}]"


class FixtureMetrics:
    def __init__(self, store: Any) -> None:
        self.store = store

    def query(self, q: str | FixtureQuery, start: datetime, end: datetime, step: int = 60) -> MetricResult:
        f = _filters(q)
        run_id = f.get("run_id") or self._run(q)
        rows = [
            *self.store.query_observations(run_id, "metric", {"limit": 5000}),
            *self.store.query_observations(run_id, "counter", {"limit": 5000}),
        ]
        want, labels, absent = f.get("name"), f.get("labels", {}), f.get("absent_labels", [])
        out: list[MetricSeries] = []
        for r in rows:
            s = MetricSeries.model_validate(r["payload"])
            if want and s.name != want:
                continue
            if any(s.labels.get(k) != v for k, v in labels.items()) or any(k in s.labels for k in absent):
                continue
            out.append(s)
        return MetricResult(series=out, query=promql(want or '{__name__=~".+"}', labels, absent, start, end))

    def _run(self, q: Any) -> str:
        raise ValueError("a fixture metric query needs run_id in its filters")


class FixtureLogs:
    def __init__(self, store: Any) -> None:
        self.store = store

    def query(self, q: str | FixtureQuery, start: datetime, end: datetime, limit: int = 200) -> LogResult:
        f = _filters(q)
        rows = self.store.query_observations(f["run_id"], "log", {"limit": 5000})
        lines = []
        for r in rows:
            ln = LogLine.model_validate(r["payload"])
            if f.get("service") and ln.service != f["service"]:
                continue
            if f.get("trace_id") and ln.trace_id != f["trace_id"]:
                continue
            if f.get("response_flags") and ln.attributes.get("response_flags") != f["response_flags"]:
                continue
            lines.append(ln)
        sel = ",".join(f'{k}="{f[k]}"' for k in ("service", "trace_id") if f.get(k))
        flt = f' | response_flags="{f["response_flags"]}"' if f.get("response_flags") else ""
        return LogResult(lines=lines[:limit], query=f"{{{sel}}}{flt}")


class FixtureTraces:
    def __init__(self, store: Any) -> None:
        self.store = store
        self.run_id: str | None = None

    def _spans(self, run_id: str) -> list[TraceSpan]:
        return [
            TraceSpan.model_validate(r["payload"])
            for r in self.store.query_observations(run_id, "span", {"limit": 5000})
        ]

    def get_trace(self, trace_id: str, run_id: str | None = None) -> TraceResult:
        spans = [s for s in self._spans(run_id or self.run_id or "") if s.trace_id == trace_id]
        return TraceResult(spans=spans, query=f"GET /api/traces/{trace_id}")

    def search(self, q: str | FixtureQuery, start: datetime, end: datetime) -> TraceResult:
        f = _filters(q)
        spans = self._spans(f["run_id"])
        if f.get("service"):
            spans = [s for s in spans if s.service == f["service"]]
        if f.get("status"):
            spans = [s for s in spans if s.status == f["status"]]
        if f.get("kind"):
            spans = [s for s in spans if s.kind == f["kind"]]
        conds = [f'resource.service.name="{f["service"]}"'] if f.get("service") else []
        conds += [f"status={f['status'].lower()}"] if f.get("status") else []
        conds += [f"kind={f['kind'].lower()}"] if f.get("kind") else []
        return TraceResult(spans=spans, query="{ " + " && ".join(conds or ["true"]) + " }")
