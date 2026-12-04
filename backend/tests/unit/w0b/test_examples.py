from __future__ import annotations

import json

from api import examples
from cli_mocks import export_mocks, to_json
from core.models import (
    CourtEntry,
    ErrorBody,
    EvidenceSet,
    HealthSnapshot,
    IncidentDetail,
    Plan,
    ScenarioInfo,
    SliResult,
    TrajectoryStep,
)


def test_scenario_a_numbers_come_from_the_statement() -> None:
    s = examples.sli_a()
    assert (s.good, s.total) == (25_740, 30_000) and s.single_window_burn == 142.0
    assert s.budget.consumed == 4_260 and s.budget.total == 259_200 and s.budget.consumed_pct == 1.64
    assert s.sample is False


def test_history_assumption_changes_the_one_hour_window_to_11_8x() -> None:
    sustained, clean = examples.sli_a(history="sustained"), examples.sli_a(history="clean")
    h = {w.window: w.burn for w in clean.windows}
    assert h["5m"] == 142.0 and h["1h"] == 11.8
    assert [t.tier for t in sustained.tiers if t.fired] == [1, 2, 3, 4]
    assert [
        t.tier for t in clean.tiers if t.fired
    ] == []  # a 5-minute spike does not page tier 1 on a clean hour
    assert [t.action for t in sustained.tiers] == ["page", "page", "ticket", "ticket"]


def test_canary_example_removes_4242_and_burns_below_one() -> None:
    b = examples.sli_b_corrected()
    assert (
        b.exclusions[0].removed == 4_242
        and b.exclusions[0].explanation == "removed 4,242 requests: rollout = canary"
        and b.single_window_burn == 0.7
    )


def test_court_board_has_one_supported_and_two_ruled_out_and_support_is_a_count() -> None:
    board = examples.court_board()
    assert [c.verdict for c in board] == ["SUPPORTED", "RULED_OUT", "RULED_OUT"]
    top = board[0]
    assert (top.observed_count, top.total_count) == (4, 5) and {c.verdict for c in top.checks} == {
        "observed",
        "unavailable",
    }
    assert "%" not in json.dumps(to_json(examples.attribution_a()))


def test_plan_has_all_eight_guards_in_chain_order_and_human_recency_requires_approval(config) -> None:
    plan = examples.plan_a()
    v = plan.actions[0].guard_verdicts
    assert [g.guard for g in v] == config.safety_chain.chain
    assert v[0].verdict == "REQUIRE_APPROVAL" and v[0].error_code == "RECENT_HUMAN_CHANGE"


def test_every_example_round_trips_through_its_core_model() -> None:
    for model, data in [
        (SliResult, examples.sli_a()),
        (EvidenceSet, examples.evidence_set_a()),
        (Plan, examples.plan_a()),
        (IncidentDetail, examples.incident_detail_a()),
        (HealthSnapshot, examples.health_snapshot()),
    ]:
        assert model.model_validate(to_json(data)) == data
    assert all(isinstance(CourtEntry.model_validate(to_json(c)), CourtEntry) for c in examples.court_board())
    assert len(examples.trajectory()) == 4 and all(
        isinstance(t, TrajectoryStep) for t in examples.trajectory()
    )
    assert {e.error for e in examples.error_bodies().values()} == {
        "APPROVAL_REQUIRED",
        "RECENT_HUMAN_CHANGE",
        "CONTROLLER_CONFLICT",
        "KILL_SWITCH_ACTIVE",
        "INVALID_TRANSITION",
        "VERIFICATION_REQUIRED",
    }
    assert all(isinstance(e, ErrorBody) for e in examples.error_bodies().values())


def test_scenario_list_covers_a_to_r_and_the_ten_variants() -> None:
    sc = examples.scenarios()
    assert len(sc) == 28 and all(isinstance(s, ScenarioInfo) for s in sc)


def test_export_mocks_writes_valid_json(tmp_path) -> None:
    files = export_mocks(tmp_path)
    assert len(files) == 19
    for f in files:
        json.loads(f.read_text(encoding="utf-8"))
