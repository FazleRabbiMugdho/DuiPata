"""A-H acceptance in both readings (A13), from cases-part1.json. Skips while the pipeline is stubs."""

from __future__ import annotations

from typing import Any

import pytest

from .oracle import cases, object_of, one, replay, require_incident

PART1 = cases("cases-part1.json")
PAGE_BURN = 14.4


def _expected(case: dict[str, Any], reading: str) -> dict[str, Any]:
    block = case.get("corrected") if reading == "corrected" else None
    out = dict(case)
    if block:
        out.update(block)
    return out


@pytest.mark.parametrize("reading", ["corrected", "part1"])
@pytest.mark.parametrize("case", PART1, ids=[c["id"] for c in PART1])
def test_indicator_and_attribution(case: dict[str, Any], reading: str) -> None:
    expected = _expected(case, reading)
    _, _, incidents, events = replay(case["id"], reading)
    require_incident(incidents)

    indicator = one(events, "indicator_computed")
    assert indicator, f"{case['id']}: no indicator_computed event"
    visible = expected.get("user_visible") or {}
    if "total" in visible:
        assert indicator.get("total") == visible["total"], indicator
    if "errors" in visible:
        assert (
            indicator.get("error_rate") is not None
            and indicator.get("good") == visible["total"] - visible["errors"]
        )
    if "burn_rate" in visible:
        burned = indicator.get("single_window_burn") or (indicator.get("windows") or [{}])[0].get("burn")
        assert burned == pytest.approx(visible["burn_rate"], rel=0.05)

    if "attribution" in expected:
        cause = object_of(one(events, "cause_attributed") or {})
        want = expected["attribution"]
        assert f"{cause.get('object_kind')}/{cause.get('object_name')}" == want["object"]
        fields = cause.get("fields") or []
        first = fields[0] if fields else cause
        assert first.get("field") == want["field"]
        assert str(first.get("previous_value")) == str(want["previous_value"])
        assert str(first.get("current_value")) == str(want["current_value"])
        change = cause.get("change_event") or {}
        assert change.get("id") == want["change_event"] or change.get("commit_sha") == want["change_event"]

    if "severity" in expected:
        severity = one(events, "severity_changed") or {}
        row = incidents[0]
        assert (severity.get("after") or row.get("severity")) == expected["severity"]


@pytest.mark.parametrize("reading", ["corrected", "part1"])
@pytest.mark.parametrize("case", PART1, ids=[c["id"] for c in PART1])
def test_expected_behaviour_sentences(case: dict[str, Any], reading: str) -> None:
    """Each sentence maps to a predicate on the incident detail or its history (A13)."""
    _, _, incidents, events = replay(case["id"], reading)
    require_incident(incidents)
    text = " ".join(case.get("expected_behaviour") or []).lower()
    types = {getattr(e, "type", "") for e in events}

    if "not executed" in text or "not run" in text:
        assert "action_executed" not in types, f"{case['id']}: something executed"
        assert "plan_proposed" in types, f"{case['id']}: no plan proposed"
    if "approval" in text:
        plan = one(events, "plan_proposed") or {}
        assert (plan.get("plan") or plan).get("approval_state") in ("pending", "not_required")
    if "rule out" in text or "ruled out" in text:
        cause = object_of(one(events, "cause_attributed") or one(events, "cause_declined") or {})
        assert cause.get("ruled_out"), f"{case['id']}: nothing was ruled out"


def test_every_cause_claim_has_metric_and_span_evidence() -> None:
    _, _, incidents, events = replay("A")
    require_incident(incidents)
    cause = object_of(one(events, "cause_attributed") or {})
    ids = cause.get("evidence_ids") or []
    assert any(i.startswith("MET-") for i in ids), cause
    assert any(i.startswith("SPN-") for i in ids), cause


def test_no_change_means_unknown_not_a_cause() -> None:
    _, _, incidents, events = replay("H")
    require_incident(incidents)
    cause = object_of(one(events, "cause_attributed") or {})
    assert cause.get("object_kind") in (None, "unknown") or cause.get("unknowns"), cause
