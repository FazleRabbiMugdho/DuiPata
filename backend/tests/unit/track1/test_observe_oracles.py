"""§1.7 numeric oracles, reproduced from stored rows (never hard-coded in logic)."""

from __future__ import annotations

import copy

import pytest


def rule(sli, rid):
    return next(e for e in sli.exclusions if e.rule_id == rid)


def test_a_is_142x_and_spends_1_64_percent_of_the_budget(make_world) -> None:
    sli = make_world("A").observe().sli
    assert (
        (sli.good, sli.total) == (25_740, 30_000)
        and sli.error_rate == 0.142
        and sli.single_window_burn == 142.0
    )
    assert sli.budget.total == 259_200 and sli.budget.consumed == 4_260 and sli.budget.consumed_pct == 1.64
    assert [t.fired for t in sli.tiers] == [True, True, True, True]
    assert [t.action for t in sli.tiers] == ["page", "page", "ticket", "ticket"]


def test_a_at_99_percent_is_14_2x_tier1_off_tier2_on(make_world) -> None:
    sli = make_world("A").observe(objective=0.99).sli
    assert sli.single_window_burn == 14.2
    assert [t.tier for t in sli.tiers if t.fired] == [2, 3, 4] and not sli.tiers[0].fired
    assert sli.budget.total == 2_592_000


def test_a_clean_history_one_hour_window_is_11_8x(make_world) -> None:
    sli = make_world("A").observe(history="clean").sli
    assert {w.window: w.burn for w in sli.windows}["1h"] == 11.8 and {w.window: w.burn for w in sli.windows}[
        "5m"
    ] == 142.0
    assert not sli.tiers[0].fired and "§17 #5" in sli.assumption_note


@pytest.mark.parametrize(
    ("reading", "removed", "kept_err", "kept", "burn"),
    [("part1", 4_080, 181, 25_920, 7.0), ("corrected", 4_242, 18, 25_758, 0.7)],
)
def test_b_canary_is_excluded(make_world, reading, removed, kept_err, kept, burn) -> None:
    sli = make_world("B", reading).observe().sli
    assert (
        rule(sli, "canary-route").removed == removed and sli.total == kept and sli.budget.consumed == kept_err
    )
    assert sli.single_window_burn == burn
    assert "rollout = canary" in rule(sli, "canary-route").explanation


def test_b_corrected_has_no_page_tier_and_a_canary_incident_hint(make_world) -> None:
    o = make_world("B", "corrected").observe()
    assert not any(t.fired for t in o.sli.tiers)
    assert o.detection.severity == "SEV-2" and o.detection.subset == "canary" and o.sli.canary_health == 1.0


def test_c_rate_limit_is_excluded_and_shed_is_30_percent(make_world) -> None:
    o = make_world("C").observe()
    s = o.sli
    assert rule(s, "mesh-local-rate-limit").removed == 9_000 and s.total == 21_000 and s.error_rate == 0.005
    assert s.single_window_burn == 5.0 and s.shed_rate == 0.3
    assert o.detection.severity == "SEV-3"  # ticket tiers only: no page


def test_d_retries_are_excluded_and_burn_is_40x(make_world) -> None:
    o = make_world("D").observe()
    assert (
        rule(o.sli, "retried-attempt").removed == 2_400 and o.sli.total == 30_000 and o.sli.error_rate == 0.04
    )
    assert o.sli.single_window_burn == 40.0 and o.detection.severity == "SEV-1"


def test_e_is_below_burn_but_a_not_ready_pod_makes_it_sev2(make_world) -> None:
    o = make_world("E").observe()
    assert o.sli.single_window_burn == 0.4 and not any(t.fired for t in o.sli.tiers)
    assert (
        o.detection.severity == "SEV-2" and "payments-api-7d9f8c6b5-x4k2p" in o.detection.reason
    )  # named from the series, not from the code


@pytest.mark.parametrize("sid", ["F", "G"])
def test_f_and_g_are_142x(make_world, sid) -> None:
    assert make_world(sid).observe().sli.single_window_burn == 142.0


def test_h_is_657x(make_world) -> None:
    sli = make_world("H").observe().sli
    assert sli.single_window_burn == 656.8 and sli.budget.consumed == 19_704


def test_request_path_and_metric_path_agree_within_tolerance(make_world, config) -> None:
    for sid in "ABCDEFGH":
        assert make_world(sid).observe().sli.path_agreement, sid


def test_sli_without_each_rule_and_toggling_a_rule_moves_its_rows_back(make_world, config) -> None:
    w = make_world("B", "corrected")
    sli = w.observe().sli
    assert sli.sli_without["canary-route"] < sli.sli  # putting the canary rows back can only lower the SLI
    cfg = copy.deepcopy(config)
    cfg.slo.exclusions[0].enabled = False
    off = make_world("B", "corrected", cfg=cfg).observe().sli
    assert (
        rule(off, "canary-route").removed == 0
        and off.total == 30_000
        and "disabled" in rule(off, "canary-route").explanation
    )
    assert off.error_rate == pytest.approx(4_260 / 30_000)
    assert sli.sli_without["canary-route"] == pytest.approx(off.sli)


def test_failover_to_the_metric_path_is_labelled_backup(make_world) -> None:
    w = make_world("A")
    w.store.req.clear()  # the request path has nothing
    s = w.observe().sli
    assert (
        s.served_by == "backup"
        and s.single_window_burn == 142.0
        and s.request_path_sli is None
        and s.metric_path_sli == 0.858
    )


def test_failover_to_the_request_path_when_metrics_fail(make_world) -> None:
    w = make_world("A")

    class Boom:
        def query(self, *a, **k):
            raise RuntimeError("prometheus down")

    o = observe(w, Boom())
    assert o.sli.served_by == "primary" and o.sli.path_agreement is False
    assert any(g["kind"] == "backup_unavailable" for g in o.gaps)


def test_both_paths_down_is_read_only(make_world) -> None:
    from core.models.errors import ReadOnlyMode

    w = make_world("A")
    w.store.req.clear()

    class Boom:
        def query(self, *a, **k):
            raise RuntimeError("down")

    with pytest.raises(ReadOnlyMode):
        observe(w, Boom())


def observe(w, metrics):
    from core.observe.stage import observe_run

    return observe_run(store=w.store, metrics=metrics, cfg=w.app.config, run_id=w.run_id)


def test_timeslices_and_occurrences_switch_from_config_only(make_world, config) -> None:
    occ = make_world("A").observe().sli
    cfg = copy.deepcopy(config)
    cfg.slo.services["payments-api"].budgeting_method = "timeslices"
    ts = make_world("A", cfg=cfg).observe().sli
    assert occ.sli == 0.858 and ts.sli != occ.sli
    assert make_world("A").observe(budgeting="timeslices").sli.sli == ts.sli


def test_both_path_values_are_exposed_when_they_agree(make_world) -> None:
    s = make_world("B", "corrected").observe().sli
    assert s.request_path_sli == s.metric_path_sli == s.sli and s.path_diff_pp == 0.0 and s.path_agreement
