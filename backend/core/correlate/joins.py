"""Build an EvidenceSet for an incident window through the ports only, with every query logged and capped."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from core.models.evidence import EvidenceRef, EvidenceSet, Gap
from core.models.telemetry import ChangeEvent, LogLine, MetricSeries, TraceSpan
from core.ports.types import FixtureQuery

from .gaps import (
    absent_signal_gaps,
    callee_missing,
    callee_missing_gaps,
    log_trace_gaps,
    orphan_parent_gaps,
    scrape_gaps,
    split_sampler_gaps,
)
from .query_budget import BudgetReached, QueryBudget

EDGE_SERIES = ("http_requests_total", "http_requests_errors_total")
UPSTREAM_SIGNALS = (
    "envoy_cluster_upstream_cx_overflow",
    "envoy_cluster_upstream_rq_pending_overflow",
    "envoy_cluster_upstream_rq_retry",
    "envoy_cluster_upstream_rq_total",
    "envoy_http_local_rate_limited",
    "envoy_cluster_outlier_detection_ejections_active",
)
# Additional Part I pod health and Part II/variant counter signals (queried if budget allows; never trigger absent_signal_gaps).
EXTRA_SIGNALS = (
    "envoy_cluster_upstream_rq_active_overflow",
    "kube_pod_status_ready",
    "istio_requests_total",
    "istio_request_duration_milliseconds_bucket",
    "istio_request_duration_milliseconds_count",
    "payments_requests_total",
)
DEFAULT_LOOKBACK_HOURS = 72


def lookback_hours(cfg: Any) -> int:
    """config/slo.yaml correlate.lookback_hours (default 72)."""
    return int(cfg.slo.correlate.lookback_hours)


class Correlated:
    def __init__(self) -> None:
        self.evidence = EvidenceSet()
        self.refs: list[EvidenceRef] = []
        self.joins: dict[str, dict[str, list[str]]] = {}
        self.callee_missing_spans: list[TraceSpan] = []
        self.query_entries: list[Any] = []


def correlate(
    *,
    ports: Any,
    run_id: str,
    service: str,
    start: datetime,
    end: datetime,
    cfg: Any,
    context: dict[str, Any] | None = None,
    cap: int | None = None,
    split_sampler: bool = False,
) -> Correlated:
    out = Correlated()
    budget = QueryBudget(cap if cap is not None else cfg.agent.budgets.max_queries_per_cycle)
    ev = out.evidence
    ctx = context or {}

    def q(port: str, call: Any, rows: Any, text: Any) -> Any:
        try:
            return budget.run(port, call, rows, text)
        except BudgetReached as exc:
            if not any(g.kind == "query_budget" for g in ev.gaps):
                ev.gaps.append(
                    Gap(
                        kind="query_budget",
                        what=str(exc),
                        why="bounded amplification: correlation stops instead of querying without limit",
                    )
                )
            return None
        except Exception as exc:  # noqa: BLE001  (a failed source is a gap, never a silent zero)
            ev.gaps.append(
                Gap(kind="query_failed", what=f"{port} query failed", why=f"{type(exc).__name__}: {exc}")
            )
            return None

    metrics: list[MetricSeries] = []
    present: set[str] = set()
    for name in (*EDGE_SERIES, *UPSTREAM_SIGNALS):
        res = q(
            "metrics",
            lambda n=name: ports.metrics.query(
                FixtureQuery(kind="metric", filters={"run_id": run_id, "name": n}), start, end
            ),
            lambda r: len(r.series),
            lambda r: r.query,
        )
        if res is None:
            continue
        for s in res.series:
            metrics.append(s)
            present.add(s.name)
    for name in EXTRA_SIGNALS:
        res = q(
            "metrics",
            lambda n=name: ports.metrics.query(
                FixtureQuery(kind="metric", filters={"run_id": run_id, "name": n}), start, end
            ),
            lambda r: len(r.series),
            lambda r: r.query,
        )
        if res is None:
            continue
        for s in res.series:
            metrics.append(s)
            present.add(s.name)
    ev.metrics = metrics
    ev.gaps += absent_signal_gaps(list(UPSTREAM_SIGNALS), present, ctx.get("proxy_stats_matcher"))
    ev.gaps += scrape_gaps(metrics)

    lres = q(
        "logs",
        lambda: ports.logs.query(FixtureQuery(kind="log", filters={"run_id": run_id}), start, end),
        lambda r: len(r.lines),
        lambda r: r.query,
    )
    logs: list[LogLine] = list(lres.lines) if lres else []
    sres = q(
        "traces",
        lambda: ports.traces.search(FixtureQuery(kind="span", filters={"run_id": run_id}), start, end),
        lambda r: len(r.spans),
        lambda r: r.query,
    )
    spans: list[TraceSpan] = list(sres.spans) if sres else []
    ev.logs, ev.spans = logs, spans

    by_trace: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"logs": [], "spans": []})
    for ln in logs:
        if ln.trace_id:
            by_trace[ln.trace_id]["logs"].append(ln.id)
    for sp in spans:
        by_trace[sp.trace_id]["spans"].append(sp.id)
    out.joins = dict(by_trace)
    by_request: dict[str, list[str]] = defaultdict(list)
    for ln in logs:
        rid = ln.attributes.get("request_id")
        if rid:
            by_request[str(rid)].append(ln.id)
    out.joins.update({f"request:{k}": {"logs": v, "spans": []} for k, v in by_request.items() if len(v) > 1})

    ev.gaps += log_trace_gaps(logs, spans) + orphan_parent_gaps(spans) + callee_missing_gaps(spans)
    out.callee_missing_spans = callee_missing(spans)
    ev.gaps += split_sampler_gaps(spans, split_sampler)
    ev.gaps += [Gap(**g) for g in (getattr(ports.metrics, "gaps", None) or []) if isinstance(g, dict)]

    cres = q(
        "changes",
        lambda: ports.changes.list_changes(start - timedelta(hours=lookback_hours(cfg)), end, run_id=run_id),
        lambda r: len(r),
        lambda r: f"list_changes(sources=all, {lookback_hours(cfg)} h before {end.isoformat()})",
    )
    ev.changes = list(cres) if cres else []
    out.query_entries = budget.log
    ev.query_log = [e.as_text() for e in budget.log]

    texts = {e.port: e.query_text for e in budget.log}
    for m in metrics:
        out.refs.append(EvidenceRef(id=m.id, kind="metric", query=texts.get("metrics", ""), label="measured"))
    for ln in logs:
        out.refs.append(EvidenceRef(id=ln.id, kind="log", query=texts.get("logs", ""), label="measured"))
    for sp in spans:
        out.refs.append(EvidenceRef(id=sp.id, kind="span", query=texts.get("traces", ""), label="measured"))
    for ch in ev.changes:
        out.refs.append(
            EvidenceRef(
                id=ch.id,
                kind="change" if ch.source != "git" else "commit",
                query=texts.get("changes", ""),
                label="measured",
            )
        )
    return out


__all__ = ["Correlated", "ChangeEvent", "correlate", "lookback_hours"]
