"""Classify failing logs, spans, and Istio/Envoy counters by response_flags x reporter (R2, R10)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from core.models.evidence import EvidenceSet
from core.models.telemetry import LogLine, MetricPoint, MetricSeries, TraceSpan


@dataclass(frozen=True)
class FlagReporterBucket:
    response_flags: str
    reporter: str
    status_code: int | None
    upstream: str | None
    count: float
    source_kind: str  # "counter" | "log" | "span"
    evidence_ids: list[str] = field(default_factory=list)


@dataclass
class FlagAnalysis:
    table: list[FlagReporterBucket] = field(default_factory=list)
    by_flag_reporter: dict[tuple[str, str], float] = field(default_factory=dict)
    by_flag: dict[str, float] = field(default_factory=dict)
    log_classifications: list[dict[str, Any]] = field(default_factory=list)
    discriminators: list[str] = field(default_factory=list)
    failing_logs: list[LogLine] = field(default_factory=list)
    failing_spans: list[TraceSpan] = field(default_factory=list)
    orphan_client_spans: list[TraceSpan] = field(default_factory=list)
    affected_workloads: list[str] = field(default_factory=list)


def _match_log_pattern(text: str, log_patterns: list[dict[str, Any]]) -> dict[str, Any] | None:
    for entry in log_patterns:
        pat = str(entry.get("pattern", ""))
        if pat and re.search(pat, text, flags=re.IGNORECASE):
            return entry
    return None


def counter_increase(
    points: list[MetricPoint],
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> float:
    """Compute counter increase over [window_start, window_end], handling resets (v < prev -> +v) and None gaps."""
    pts = [
        p
        for p in points
        if p.value is not None
        and (window_start is None or p.ts >= window_start)
        and (window_end is None or p.ts <= window_end)
    ]
    if not pts:
        return 0.0
    if len(pts) == 1:
        return max(0.0, float(pts[0].value or 0.0))
    total = 0.0
    prev = float(pts[0].value or 0.0)
    for p in pts[1:]:
        cur = float(p.value or 0.0)
        if cur >= prev:
            total += cur - prev
        else:
            # Counter reset to 0 and started climbing again
            total += cur
        prev = cur
    return total


def _series_window_value(
    series: MetricSeries,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> float:
    if not series.points:
        return 0.0
    if series.type == "counter" and len(series.points) > 1:
        return counter_increase(series.points, window_start, window_end)
    vals = [p.value for p in series.points if p.value is not None]
    return float(vals[-1]) if vals else 0.0


def _span_status_code(span: TraceSpan) -> int | None:
    raw = span.attributes.get("http.response.status_code", span.attributes.get("http.status_code"))
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def classify_failures(
    evidence: EvidenceSet,
    mechanisms_cfg: Any,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> FlagAnalysis:
    """Build the response_flags x reporter matrix and mechanism discriminators from metrics, logs, and spans."""
    log_patterns: list[dict[str, Any]] = list(getattr(mechanisms_cfg, "log_patterns", []) or [])
    analysis = FlagAnalysis()
    buckets: dict[tuple[str, str, int | None, str | None, str], list[Any]] = {}

    def _add(
        flags: str,
        reporter: str,
        status_code: int | None,
        upstream: str | None,
        source_kind: str,
        count: float,
        ev_id: str,
    ) -> None:
        key = (flags, reporter, status_code, upstream, source_kind)
        if key not in buckets:
            buckets[key] = [0.0, []]
        buckets[key][0] += count
        if ev_id not in buckets[key][1]:
            buckets[key][1].append(ev_id)

    # 1. Counter / metric path (istio_requests_total)
    for m in evidence.metrics:
        if m.name != "istio_requests_total":
            continue
        code_str = m.labels.get("response_code")
        try:
            code = int(code_str) if code_str is not None else None
        except ValueError:
            code = None
        if code is not None and code < 400:
            continue
        flags = m.labels.get("response_flags") or "-"
        reporter = m.labels.get("reporter") or "unknown"
        upstream = m.labels.get("destination_service")
        src_wl = m.labels.get("source_workload")
        val = _series_window_value(m, window_start, window_end)
        if val <= 0:
            continue
        _add(flags, reporter, code, upstream, "counter", val, m.id)
        if flags == "UO" and src_wl and src_wl not in analysis.affected_workloads:
            analysis.affected_workloads.append(src_wl)

    # 2. Log path (Part I JSON & Part II OTLP plain text)
    for log in evidence.logs:
        msg_text = str(log.structured.get("msg") or log.message or "")
        match = _match_log_pattern(msg_text, log_patterns)
        raw_flag = log.attributes.get("response_flags")
        code = log.structured.get("code") or log.structured.get("status")
        if code is None:
            code = match.get("status") if match else None
        flag = (
            str(raw_flag)
            if raw_flag and raw_flag != "-"
            else (str(match["flag"]) if match else (str(raw_flag) if raw_flag else "-"))
        )
        reporter = str(log.attributes.get("reporter") or ("destination" if flag == "-" else "source"))
        upstream = log.attributes.get("upstream_service") or log.structured.get("upstream")
        is_fail = (
            log.severity in ("ERROR", "WARN", "WARNING")
            or (isinstance(code, int) and code >= 400)
            or flag != "-"
            or match is not None
        )
        if not is_fail:
            continue
        analysis.failing_logs.append(log)
        _add(flag, reporter, int(code) if code is not None else None, upstream, "log", 1.0, log.id)
        if match:
            analysis.log_classifications.append(
                {
                    "log_id": log.id,
                    "flag": flag,
                    "mechanism": str(match["mechanism"]),
                    "status": code,
                    "quote": msg_text[:200],
                }
            )

    # 3. Span path (CLIENT / SERVER / orphan CLIENT spans)
    server_traces_by_service: set[tuple[str, str]] = {
        (s.trace_id, s.service) for s in evidence.spans if s.kind == "SERVER"
    }
    for sp in evidence.spans:
        code = _span_status_code(sp)
        flags = str(sp.attributes.get("response_flags") or "-")
        if sp.status != "ERROR" and (code is None or code < 400) and flags == "-":
            continue
        analysis.failing_spans.append(sp)
        upstream = sp.attributes.get("server.address")
        reporter = (
            str(sp.attributes.get("reporter"))
            if sp.attributes.get("reporter")
            else ("source" if sp.kind == "CLIENT" else "destination")
        )
        if sp.kind == "CLIENT" and upstream and (sp.trace_id, str(upstream)) not in server_traces_by_service:
            analysis.orphan_client_spans.append(sp)
        _add(flags, reporter, code, str(upstream) if upstream else None, "span", 1.0, sp.id)

    # Fold into table & summary maps
    for (flags, reporter, code, upstream, skind), (cnt, ev_ids) in buckets.items():
        analysis.table.append(
            FlagReporterBucket(
                response_flags=flags,
                reporter=reporter,
                status_code=code,
                upstream=upstream,
                count=round(cnt, 2),
                source_kind=skind,
                evidence_ids=ev_ids,
            )
        )
        analysis.by_flag_reporter[(flags, reporter)] = (
            analysis.by_flag_reporter.get((flags, reporter), 0.0) + cnt
        )
        analysis.by_flag[flags] = analysis.by_flag.get(flags, 0.0) + cnt

    analysis.table.sort(key=lambda r: (-r.count, r.response_flags, r.reporter))

    # Build mechanism discriminators (D2 / R10)
    uo_source = analysis.by_flag_reporter.get(("UO", "source"), 0.0)
    uo_waypoint = analysis.by_flag_reporter.get(("UO", "waypoint"), 0.0)
    uo_dest = analysis.by_flag_reporter.get(("UO", "destination"), 0.0)
    dash_src = sum(
        r.count
        for r in analysis.table
        if r.response_flags == "-" and r.reporter == "source" and r.status_code == 503
    )
    dash_dst = sum(
        r.count
        for r in analysis.table
        if r.response_flags == "-"
        and r.reporter == "destination"
        and r.status_code == 503
        and r.upstream not in (None, "payments-api")
    )
    uh_total = analysis.by_flag.get("UH", 0.0)
    rl_total = analysis.by_flag.get("RL", 0.0)
    urx_total = analysis.by_flag.get("URX", 0.0)
    ut_total = analysis.by_flag.get("UT", 0.0)

    if uo_waypoint > 0:
        wls = ", ".join(analysis.affected_workloads) or "multiple callers"
        analysis.discriminators.append(
            f"UO at reporter=waypoint ({int(uo_waypoint)}): shared ambient waypoint limit hit ({wls}); scaling payments-api will not help"
        )
    elif uo_source > 0 and dash_dst == 0 and uo_dest == 0:
        analysis.discriminators.append(
            "UO at reporter=source with destination 503 = 0 -> caller-side connection/pending pool limit, not an upstream crash"
        )
    if dash_src > 0 and dash_dst > 0:
        analysis.discriminators.append(
            "503 with response_flags='-' at BOTH source and destination reporters -> genuine upstream error (mesh config exonerated)"
        )
    if uh_total > 0:
        analysis.discriminators.append("503 UH -> caller outlier detection ejected all upstream hosts")
    if rl_total > 0:
        analysis.discriminators.append("429 RL -> edge local rate limiter shed traffic before application")
    if urx_total > 0:
        analysis.discriminators.append("URX -> retry limit exceeded (amplification)")
    if ut_total > 0:
        analysis.discriminators.append("504 UT -> upstream request deadline exceeded")

    return analysis
