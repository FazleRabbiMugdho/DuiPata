"""Retry amplification (Scenario D, §17 #4): computes both Part I and Corrected readings from counters."""

from __future__ import annotations

from dataclasses import dataclass, field

from core.models.evidence import EvidenceSet
from core.models.slo import SliResult
from core.models.telemetry import RequestObservation


@dataclass(frozen=True)
class AmplificationReport:
    upstream_rq_total: int
    upstream_rq_retry: int
    retry_limit_exceeded: int
    user_visible_requests: int
    user_visible_errors: int
    user_visible_error_rate: float
    # Part I (§13 D, App. B)
    part1_internal_error_rate: float
    part1_amplification_factor: float
    # Corrected (§17 #4)
    corrected_failed_attempt_rate: float
    corrected_attempts_per_failed_request: float
    corrected_load_amplification: float
    counter_ids: list[str] = field(default_factory=list)
    budget_charged_on: str = "user_visible_error_rate"


def compute_amplification(
    *,
    evidence: EvidenceSet,
    requests: list[RequestObservation],
    sli: SliResult | None,
) -> AmplificationReport:
    """Compute retry amplification using upstream_rq_total + upstream_rq_retry counters and request rows."""
    rq_total = 0
    rq_retry = 0
    rq_urx = 0
    counter_ids: list[str] = []

    for m in evidence.metrics:
        if m.name == "envoy_cluster_upstream_rq_total" and m.points:
            rq_total += int(m.points[-1].value or 0)
            counter_ids.append(m.id)
        elif m.name == "envoy_cluster_upstream_rq_retry" and m.points:
            rq_retry += int(m.points[-1].value or 0)
            counter_ids.append(m.id)
        elif m.name == "envoy_cluster_upstream_rq_retry_limit_exceeded" and m.points:
            rq_urx += int(m.points[-1].value or 0)
            counter_ids.append(m.id)

    # Fallback to request rows when counters aren't loaded
    if requests:
        if rq_total == 0:
            rq_total = len(requests)
        if rq_retry == 0:
            rq_retry = sum(1 for r in requests if r.attempt_number > 1)
        failed_attempts = sum(1 for r in requests if r.outcome == "error")
        uv_total = (
            sli.total
            if sli
            else sum(1 for r in requests if not r.is_canary and not r.mesh_rejected and r.attempt_number == 1)
        )
        uv_errors = (
            (sli.total - sli.good)
            if sli
            else sum(
                1
                for r in requests
                if not r.is_canary and not r.mesh_rejected and r.attempt_number == 1 and r.outcome == "error"
            )
        )
    else:
        uv_total = sli.total if sli else max(rq_total - rq_retry, 0)
        uv_errors = (sli.total - sli.good) if sli else rq_urx
        failed_attempts = uv_errors + rq_retry

    uv_rate = (uv_errors / uv_total) if uv_total > 0 else 0.0

    # Part I: internal_error_rate = failed_attempts / user_visible_total (3600/30000 = 12%), amp = 12%/4% = 3
    p1_internal = (failed_attempts / uv_total) if uv_total > 0 else 0.0
    p1_amp = (p1_internal / uv_rate) if uv_rate > 0 else 1.0

    # Corrected (§17 #4): failed_attempt_rate = failed_attempts / rq_total (3600/32400 = 11.1%),
    # attempts_per_failed_request = failed_attempts / uv_errors (3600/1200 = 3),
    # load_amplification = rq_total / (rq_total - rq_retry) (32400/30000 = 1.08)
    corr_attempt_rate = (failed_attempts / rq_total) if rq_total > 0 else 0.0
    corr_attempts_per_fail = (failed_attempts / uv_errors) if uv_errors > 0 else 1.0
    base_reqs = max(rq_total - rq_retry, 1)
    corr_load_amp = rq_total / base_reqs if rq_total > 0 else 1.0

    return AmplificationReport(
        upstream_rq_total=rq_total,
        upstream_rq_retry=rq_retry,
        retry_limit_exceeded=rq_urx or uv_errors,
        user_visible_requests=uv_total,
        user_visible_errors=uv_errors,
        user_visible_error_rate=round(uv_rate, 6),
        part1_internal_error_rate=round(p1_internal, 6),
        part1_amplification_factor=round(p1_amp, 2),
        corrected_failed_attempt_rate=round(corr_attempt_rate, 4),
        corrected_attempts_per_failed_request=round(corr_attempts_per_fail, 2),
        corrected_load_amplification=round(corr_load_amp, 4),
        counter_ids=counter_ids,
    )
