"""Gaps are findings, not zeros: a failed join, an absent signal, a scrape hole each say what is missing and why."""

from __future__ import annotations

from typing import Any

from core.models.evidence import Gap
from core.models.telemetry import LogLine, MetricSeries, TraceSpan

from .normalise import callee_of


def log_trace_gaps(logs: list[LogLine], spans: list[TraceSpan]) -> list[Gap]:
    traces = {s.trace_id for s in spans}
    return [
        Gap(
            kind="log_without_spans",
            what=f"log {ln.id} carries trace_id {ln.trace_id} but no span with that trace was collected",
            why="the trace was not sampled, was dropped, or arrived outside the window",
        )
        for ln in logs
        if ln.trace_id and ln.trace_id not in traces
    ]


def orphan_parent_gaps(spans: list[TraceSpan]) -> list[Gap]:
    ids = {(s.trace_id, s.span_id) for s in spans}
    return [
        Gap(
            kind="orphan_span",
            what=f"span {s.id} names parent {s.parent_span_id}, which is not in the collected trace {s.trace_id}",
            why="the parent span is missing: a broken traceparent or an incomplete (split) tail sample",
        )
        for s in spans
        if s.parent_span_id and (s.trace_id, s.parent_span_id) not in ids
    ]


def callee_missing(spans: list[TraceSpan]) -> list[TraceSpan]:
    """CLIENT spans whose callee never recorded a SERVER span under them. This is EVIDENCE (statement §17 #8), not only a gap."""
    server_children = {
        (s.trace_id, s.parent_span_id, s.service) for s in spans if s.kind == "SERVER" and s.parent_span_id
    }
    out = []
    for s in spans:
        if s.kind != "CLIENT":
            continue
        callee = callee_of(s.attributes)
        if callee and (s.trace_id, s.span_id, callee) not in server_children:
            out.append(s)
    return out


def callee_missing_gaps(spans: list[TraceSpan]) -> list[Gap]:
    return [
        Gap(
            kind="callee_server_span_missing",
            what=f"{s.service} CLIENT span {s.id} (trace {s.trace_id}) called {callee_of(s.attributes)} but no SERVER span exists on the callee",
            why="callee SERVER span missing: a caller-side reject (for example response_flags "
            f"{s.attributes.get('response_flags', '-')}) is consistent with this; kept as evidence",
        )
        for s in callee_missing(spans)
    ]


def absent_signal_gaps(
    wanted: list[str], present: set[str], proxy_stats_matcher: dict[str, Any] | None
) -> list[Gap]:
    gaps = []
    patterns = (proxy_stats_matcher or {}).get("inclusionRegexps", [])
    for name in wanted:
        if name in present:
            continue
        short = name.removeprefix("envoy_cluster_").removeprefix("envoy_")
        excluded = proxy_stats_matcher is not None and not any(short in p or name in p for p in patterns)
        gaps.append(
            Gap(
                kind="signal_absent",
                what=f"{name} is not available",
                why="not in the proxyStatsMatcher inclusionRegexps, so the proxy never exports it"
                if excluded
                else "the series was not found in the collected metrics; absence is not treated as zero",
            )
        )
    return gaps


def scrape_gaps(series: list[MetricSeries]) -> list[Gap]:
    out = []
    for s in series:
        holes = [p.ts for p in s.points if p.value is None]
        if holes:
            out.append(
                Gap(
                    kind="scrape_gap",
                    what=f"{s.id} ({s.name}) has {len(holes)} missing scrape point(s) from {holes[0].isoformat()}",
                    why="the scrape failed; the points are no-data, never zero",
                )
            )
    return out


def split_sampler_gaps(spans: list[TraceSpan], split: bool) -> list[Gap]:
    """With a split tail sampler each Collector keeps half of a trace: callers whose callee span is missing are incomplete, not wrong (R7)."""
    if not split:
        return []
    return [
        Gap(
            kind="trace_incomplete",
            what=f"trace {tid} is incomplete (sampling split)",
            why="the tail sampler replicas each decided on half of the trace, so spans of the same trace are missing",
        )
        for tid in sorted({s.trace_id for s in callee_missing(spans)})
    ]
