"""`metrics: fixture <-> prometheus` give the same tier decisions on scenario I (contract test)."""

from __future__ import annotations

import os

import httpx
import pytest

from core.models.telemetry import MetricSeries

PROM = os.environ.get("PROMETHEUS_URL", "http://localhost:9090")
SCENARIOS = "IKLMOPQ"


class Sparse:
    """What a Prometheus-backed adapter returns: a scrape gap is a MISSING sample, not a null one."""

    def __init__(self, inner) -> None:
        self.inner = inner

    def query(self, q, start, end, step=60):
        res = self.inner.query(q, start, end, step)
        res.series = [
            MetricSeries(**{**s.model_dump(), "points": [p for p in s.points if p.value is not None]})
            for s in res.series
        ]
        return res


def fired(sli):
    return [t.tier for t in sli.tiers if t.fired]


@pytest.mark.parametrize("sid", list(SCENARIOS))
def test_a_source_that_omits_gap_points_gives_the_same_tiers_and_burns(make_world, sid) -> None:
    w = make_world(sid)
    ref = w.observe().sli
    w.app.ports.metrics = Sparse(w.app.ports.metrics)
    live = w.observe().sli
    assert fired(live) == fired(ref)
    assert [(x.window, x.burn) for x in live.windows] == [(x.window, x.burn) for x in ref.windows]


def _prometheus_has_scenario_i() -> bool:
    try:
        r = httpx.get(
            f"{PROM}/api/v1/query",
            params={"query": 'count(istio_requests_total{destination_service="payments-api"})'},
            timeout=2,
        )
        return r.status_code == 200 and bool(r.json()["data"]["result"])
    except httpx.HTTPError:
        return False


@pytest.mark.skipif(
    not _prometheus_has_scenario_i(),
    reason=f"no Prometheus with the backfilled counters at {PROM}; run infra/backfill_counters.sh I first",
)
def test_live_prometheus_gives_the_same_tiers_as_the_fixture(make_world) -> None:
    from adapters.telemetry.live import PrometheusMetrics

    w = make_world("I")
    ref = w.observe().sli
    w.app.ports.metrics = PrometheusMetrics(PROM)
    assert fired(w.observe().sli) == fired(ref) == [1]
