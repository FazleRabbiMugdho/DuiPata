"""Prometheus metrics (R13): DuiPata watches itself. /metrics on each API instance, :9464 on the worker."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest, start_http_server

REGISTRY = CollectorRegistry()
_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)

HTTP_REQUESTS = Counter(
    "duipata_http_requests_total", "API requests", ["route", "code", "instance"], registry=REGISTRY
)
HTTP_DURATION = Histogram(
    "duipata_http_request_duration_seconds",
    "API request duration",
    ["route"],
    buckets=_BUCKETS,
    registry=REGISTRY,
)
STAGE_DURATION = Histogram(
    "duipata_stage_duration_seconds",
    "Pipeline stage duration",
    ["stage"],
    buckets=_BUCKETS,
    registry=REGISTRY,
)
OUTBOX_DEPTH = Gauge("duipata_outbox_depth", "Pending and in-progress outbox rows", registry=REGISTRY)
OUTBOX_OLDEST = Gauge(
    "duipata_outbox_oldest_age_seconds", "Age of the oldest pending outbox row", registry=REGISTRY
)
ACTIONS = Counter("duipata_actions_total", "Remediation actions", ["outcome"], registry=REGISTRY)
AGENT_STEPS = Counter("duipata_agent_steps_total", "Agent steps", registry=REGISTRY)
LLM_CALLS = Counter(
    "duipata_llm_calls_total", "Reasoning (LLM) calls", ["adapter", "outcome"], registry=REGISTRY
)
SLI_BURN = Gauge(
    "duipata_sli_burn", "Latest burn rate per service and window", ["service", "window"], registry=REGISTRY
)
WORKER_HEARTBEAT = Gauge(
    "duipata_worker_heartbeat_timestamp", "Unix time of the last worker heartbeat", registry=REGISTRY
)
SELF_HEAL_REVERTS = Counter(
    "duipata_self_heal_reverts_total", "Changes reverted by a GitOps self-heal controller", registry=REGISTRY
)
QUERY_LOAD = Counter(
    "duipata_query_load_total",
    "Telemetry queries issued, per port (bounded amplification evidence, §14C)",
    ["port"],
    registry=REGISTRY,
)


class OwnStats:
    """A rolling window of this instance's own request latencies, for the platform-health card (p50/p95 with the method stated)."""

    def __init__(self, size: int = 2000) -> None:
        self.durations: deque[float] = deque(maxlen=size)
        self.codes: deque[int] = deque(maxlen=size)
        self.started = time.time()
        self._lock = threading.Lock()

    def add(self, seconds: float, code: int) -> None:
        with self._lock:
            self.durations.append(seconds)
            self.codes.append(code)

    def summary(self) -> dict[str, Any]:
        with self._lock:
            d, c = sorted(self.durations), list(self.codes)
        if not d:
            return {"requests": 0, "errors_5xx": 0, "p50_ms": None, "p95_ms": None, "p99_ms": None}
        q = lambda p: round(d[min(len(d) - 1, int(p * len(d)))] * 1000, 2)  # noqa: E731
        return {
            "requests": len(d),
            # 501 NOT_BUILT is an honest answer, not a failure
            "errors_5xx": sum(1 for x in c if x >= 500 and x != 501),
            "p50_ms": q(0.50),
            "p95_ms": q(0.95),
            "p99_ms": q(0.99),
        }


OWN = OwnStats()


def observe_http(route: str, code: int, seconds: float, instance: str) -> None:
    HTTP_REQUESTS.labels(route, str(code), instance).inc()
    HTTP_DURATION.labels(route).observe(seconds)
    OWN.add(seconds, code)


def render() -> bytes:
    return generate_latest(REGISTRY)


def serve_worker(port: int = 9464) -> None:
    start_http_server(port, registry=REGISTRY)


def set_burn(service: str, windows: list[Any]) -> None:
    for w in windows:
        SLI_BURN.labels(service, w.window).set(w.burn)


def setup_metrics() -> None:  # kept for the W0A import
    return None
