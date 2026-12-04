"""R8 on the shipped seed: the §1.7 72 h table, resets, gaps, latency, merchants, the low-traffic guard, Timeslices."""

from __future__ import annotations

import copy
from datetime import UTC

import pytest

from core.observe.counters import increase

TABLE = {
    "I": [1],
    "J": [],
    "K": [1],
    "L": [1],
    "M": [1, 2, 4],
    "N": [],
    "O": [1, 2, 3, 4],
    "P": [1],
    "Q": [1],
}


@pytest.mark.parametrize(("sid", "fired"), list(TABLE.items()))
def test_72h_tier_table_is_reproduced(make_world, sid, fired) -> None:
    sli = make_world(sid).observe().sli
    assert [t.tier for t in sli.tiers if t.fired] == fired
    assert all(w.total for w in sli.windows)


def test_burn_per_window_matches_the_measured_table(make_world) -> None:
    w = {x.window: x.burn for x in make_world("I").observe().sli.windows}
    assert (w["5m"], w["30m"], w["1h"], w["6h"], w["1d"], w["3d"]) == (98.9, 98.7, 44.8, 5.5, 2.2, 0.9)
    m = {x.window: x.burn for x in make_world("M").observe().sli.windows}
    assert m["30m"] == 124.7 and m["1d"] == 2.7  # T3 does not fire: 1d is below 3x


def test_counter_reset_adds_the_new_value_and_a_gap_is_skipped_not_zeroed() -> None:
    assert increase([10, 20, 5, 15]).value == 10 + 5 + 10 and increase([10, 20, 5, 15]).resets == 1
    inc = increase([10, None, None, 40])
    assert (
        inc.value == 30 and inc.gaps == 2 and inc.points == 1
    )  # the gap's growth is not lost and not invented
    assert increase([None, None]).no_data and increase([5]).no_data


def test_the_seed_has_a_scrape_gap_and_a_reset_and_both_are_handled(make_world) -> None:
    w = make_world("I")
    assert any(p.value is None for s in w.bundle.counters for p in s.points)
    sli = w.observe().sli
    assert any(x.gap_points for x in sli.windows if x.window in ("1d", "3d")) and not any(
        x.no_data for x in sli.windows
    )


def test_a_window_with_no_usable_points_is_no_data_never_a_page(make_world, config) -> None:
    from datetime import datetime

    from core.models.telemetry import MetricPoint, MetricSeries
    from core.observe import advanced_sli as adv

    t = datetime(2026, 1, 1, tzinfo=UTC)
    dead = MetricSeries(
        id="x",
        name="istio_requests_total",
        labels={"reporter": "destination", "destination_service": "payments-api", "response_code": "200"},
        points=[MetricPoint(ts=t, value=None) for _ in range(40)],
    )
    w, tiers = adv.availability([dead], "payments-api", [], config.slo.burn_rate_ladder, 60, 0.999)
    assert (
        all(x.no_data for x in w)
        and not any(t.fired for t in tiers)
        and {t.state for t in tiers} == {"no_data"}
    )


def test_latency_alone_fires_in_n_and_availability_does_not(make_world) -> None:
    o = make_world("N").observe()
    assert not any(t.fired for t in o.sli.tiers)
    lat = o.extras["latency"]
    assert lat["fast_burn"] and lat["bucket_le"] == "300"
    short = next(w for w in lat["windows"] if w["window"] == "5m")
    assert 0.2 < short["error_rate"] < 0.25  # about 22% slower than 300 ms
    assert o.detection.severity == "SEV-2" and o.detection.subset == "latency"


def test_latency_queueing_fires_before_the_first_503(make_world) -> None:
    from core.observe import advanced_sli as adv

    series = make_world("latency-queueing", variant="latency-queueing").bundle.counters
    n = len(series[0].points)
    uo = [s for s in series if s.name == adv.REQ and s.labels.get("response_flags") == "UO"]
    le = [s for s in series if s.name == adv.BUCKET and s.labels["destination_service"] == "payments-api"]
    total = [s for s in le if s.labels["le"] == "+Inf"]
    bad = adv.bad_series([s for s in le if s.labels["le"] == "300"], total)
    first_503 = adv.first_increase(uo, n - 240)
    first_slow = adv.first_short_breach(bad, total, 5, 14.4, 0.99, n - 240)
    assert first_503 is not None and first_slow is not None
    assert 7 <= first_503 - first_slow <= 12  # about ten minutes of warning before the first 503


def test_latency_queueing_run_is_detected_as_a_latency_fast_burn_before_availability_pages(
    make_world,
) -> None:
    o = make_world("latency-queueing", variant="latency-queueing").observe()
    assert (
        o.extras["latency"]["fast_burn"] and o.sli.single_window_burn >= 14.4
    )  # availability has since caught up: SEV-1 wins
    assert o.detection.severity == "SEV-1"


def test_merchant_breach_inside_a_healthy_aggregate_without_hard_coding_the_id(make_world) -> None:
    o = make_world("J").observe()
    assert not any(t.fired for t in o.sli.tiers)  # the aggregate is healthy
    breached = [m for m in o.extras["merchants"] if m["breach"]]
    assert (
        len(breached) == 1
        and o.detection.subset == f"merchant:{breached[0]['name']}"
        and o.detection.severity == "SEV-2"
    )


def test_low_traffic_route_cannot_page(make_world) -> None:
    routes = {r["name"]: r for r in make_world("I").observe().extras["routes"]}
    payout = routes["/v1/payments/payout"]
    assert (
        payout["low_traffic"]
        and not payout["breach"]
        and payout["text"].startswith("low traffic: 1 failure in ")
        and "cannot page" in payout["text"]
    )


def test_timeslices_and_occurrences_differ_on_the_same_data(make_world, config) -> None:
    occ = make_world("I").observe().sli
    ts = make_world("I").observe(budgeting="timeslices").sli
    assert occ.error_rate != ts.error_rate
    cfg = copy.deepcopy(config)
    cfg.slo.services["payments-api"].budgeting_method = "timeslices"
    assert make_world("I", cfg=cfg).observe().sli.error_rate == ts.error_rate


def test_a_reseeded_copy_computes_without_errors(make_world, tmp_path) -> None:
    import json
    import shutil
    from pathlib import Path

    from adapters.fixtures.loader import clear_cache, load_bundle
    from core.collect.ingest import ingest
    from core.models.ids import new_run_id
    from core.observe.stage import observe_run

    src = Path(__file__).resolve().parents[4] / "hackathon-materials" / "fixtures"
    dst = tmp_path / "fixtures-seed-7"
    shutil.copytree(src, dst)
    clear_cache()
    w = make_world("I")
    for sid in "IJKLMNOPQ":
        rid = new_run_id()
        ingest(w.store, rid, load_bundle(sid, root=dst))
        observe_run(store=w.store, metrics=w.app.ports.metrics, cfg=w.app.config, run_id=rid)
    _ = json


@pytest.mark.parametrize(
    "variant",
    [
        "latency-queueing",
        "stats-missing",
        "http2",
        "ambient-waypoint",
        "outlier-partial",
        "outlier-full",
        "gitops-revert-conflict",
        "gitops-sync-window",
        "gitops-flux-slow",
        "authorship-ambiguity",
    ],
)
def test_every_variant_observes_without_error(make_world, variant) -> None:
    o = make_world(variant, variant=variant).observe()
    assert o.sli.windows and o.sli.evidence_label == "measured"
