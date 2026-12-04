"""Backup SLI path (App. A.3, §14C): the same SLI from the metric series, through the MetricsQuery port.

total  = http_requests_total, errors = http_requests_errors_total (edge, no rollout label = everything)
canary = the same series with rollout=canary          rate limit = envoy_http_local_rate_limited, errors with status=429
Retried attempts are never in the edge counters (one count per client request), so that rule removes 0 here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from core.ports.types import FixtureQuery

from .exclusions import ExclusionRule, RuleCounts

TOTAL, ERRORS = "http_requests_total", "http_requests_errors_total"
RATE_LIMITED = "envoy_http_local_rate_limited"


@dataclass
class MetricPathResult:
    counts: RuleCounts
    queries: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _sum(
    port: Any,
    run_id: str,
    name: str,
    labels: dict[str, str],
    absent: list[str],
    start: datetime,
    end: datetime,
    queries: list[str],
) -> int:
    res = port.query(
        FixtureQuery(
            kind="metric", filters={"run_id": run_id, "name": name, "labels": labels, "absent_labels": absent}
        ),
        start,
        end,
    )
    queries.append(res.query)
    total = 0.0
    for s in res.series:
        vals = [p.value for p in s.points if p.value is not None]
        total += vals[-1] if vals else 0.0
    return int(round(total))


def compute_counts(
    port: Any,
    run_id: str,
    service: str,
    measured_at: str,
    rules: list[ExclusionRule],
    start: datetime,
    end: datetime,
) -> MetricPathResult:
    base = {"service": service, "source": measured_at}
    q: list[str] = []
    raw_total = _sum(port, run_id, TOTAL, base, ["rollout"], start, end, q)
    raw_errors = _sum(port, run_id, ERRORS, base, ["rollout"], start, end, q)
    removed: dict[str, tuple[int, int]] = {}
    notes: list[str] = []
    for r in rules:
        m = r.match
        if not r.enabled:
            removed[r.id] = (0, 0)
        elif m.get("is_canary") is True:
            removed[r.id] = (
                _sum(port, run_id, TOTAL, {**base, "rollout": "canary"}, [], start, end, q),
                _sum(port, run_id, ERRORS, {**base, "rollout": "canary"}, [], start, end, q),
            )
        elif m.get("mesh_rejected") is True:
            removed[r.id] = (
                _sum(port, run_id, RATE_LIMITED, {}, [], start, end, q),
                _sum(port, run_id, ERRORS, {**base, "status": "429"}, ["rollout"], start, end, q),
            )
        elif "attempt_number_gt" in m:
            removed[r.id] = (0, 0)
            notes.append(
                f"{r.id}: edge counters count each client request once, so retried attempts are not in them"
            )
        else:
            removed[r.id] = (0, 0)
            notes.append(f"{r.id}: no metric-path equivalent for match {m}")
    return MetricPathResult(RuleCounts(raw_total, raw_errors, removed, [r.id for r in rules]), q, notes)


def agree(request_sli: float, metric_sli: float, tolerance_pp: float) -> tuple[bool, float]:
    """(agree?, difference in percentage points)."""
    diff = abs(request_sli - metric_sli) * 100.0
    return diff <= tolerance_pp, round(diff, 4)
