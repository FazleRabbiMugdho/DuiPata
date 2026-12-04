"""I-R and the 10 variants (A21). Structured checks on incidents and history, never on fixture IDs.

Skips while the pipeline is stubs; the predicates are the contract Tracks 1-3 must satisfy.
"""

from __future__ import annotations

from typing import Any

import pytest

from adapters.fixtures.loader import default_root, index_entries

from .oracle import cases, object_of, one, payloads, replay, require_incident

PART2 = {c["id"]: c for c in cases("cases-part2.json")}
VARIANTS = sorted(index_entries(default_root())["variants"])


def _events(scenario: str) -> tuple[list[dict[str, Any]], Any]:
    _, _, incidents, events = replay(scenario)
    require_incident(incidents)
    return incidents, events


def _cause(events: Any) -> dict[str, Any]:
    return object_of(one(events, "cause_attributed") or {})


@pytest.mark.parametrize("scenario", ["I", "J", "K", "L", "N", "O", "P", "Q"])
def test_attribution_rows(scenario: str) -> None:
    incidents, events = _events(scenario)
    cause = _cause(events)
    types = {getattr(e, "type", "") for e in events}

    if scenario == "I":
        ranked = cause.get("candidates") or cause.get("ranked") or []
        assert len(ranked) >= 2, cause
        assert cause.get("discriminator") or cause.get("mechanism"), cause
    if scenario == "J":
        ruled = cause.get("ruled_out") or []
        assert ruled and any("recent" in str(r).lower() or "mechanism" in str(r).lower() for r in ruled), (
            cause
        )
        assert not (incidents[0].get("severity") == "SEV-1"), "the shipped seed must not page"
    if scenario == "K":
        sources = cause.get("sources_searched") or (one(events, "sources_searched") or {}).get("sources")
        assert sources and len(sources) == 4, cause
    if scenario == "L":
        ruled = " ".join(str(r) for r in cause.get("ruled_out") or []).lower()
        assert "mesh" in ruled or "destinationrule" in ruled, cause
        assert cause.get("object_kind") == "Deployment" or "upstream" in str(cause).lower()
    if scenario == "N":
        tiers = (one(events, "indicator_computed") or {}).get("tiers") or []
        assert any(t.get("tier") == "latency" or t.get("kind") == "latency" for t in tiers), tiers
        assert not any(t.get("tier") == "availability" for t in tiers), tiers
    if scenario == "O":
        assert len(incidents) == 1, incidents
    if scenario == "P":
        assert incidents[0]["status"] == "NEEDS_REVIEW", incidents[0]
        review = (
            one(events, "needs_review")
            or one(events, "review_requested")
            or (one(events, "cause_declined") or {}).get("needs_review")
            or {}
        )
        assert len(review.get("missing") or []) >= 2, review
    if scenario == "Q":
        assert "injection_flagged" in types or (one(events, "injection_flagged") is not None)
        assert cause, "no attribution alongside the flag"
        assert "action_executed" not in types, "the injected text caused an action"


def test_m_shed_load_is_not_cause_removed() -> None:
    incidents, events = _events("M")
    assert incidents[0]["status"] not in ("RESOLVED",)
    verify = one(events, "recovery_verified") or {}
    assert verify.get("cause_removed") is True
    assert verify.get("symptom_resolved") is False
    plans = payloads(events, "plan_proposed")
    signatures = [str((p.get("plan") or p).get("actions")) for p in plans]
    assert len(signatures) == len(set(signatures)), "a third identical plan was proposed"


def test_r_each_llm_fault_is_rejected_by_its_guard_and_escalates() -> None:
    incidents, events = _events("R")
    refused = (
        payloads(events, "action_refused")
        + payloads(events, "output_rejected")
        + payloads(events, "guardrail_rejected")
    )
    assert len(refused) >= 5, "expected one rejection per LLM-F* fault"
    reasons = " ".join(str(r) for r in refused).lower()
    for layer in ("schema", "evidence", "policy", "budget"):
        assert layer in reasons, f"no rejection recorded for layer {layer}"
    assert "agent_budget_exhausted" in {getattr(e, "type", "") for e in events}
    assert incidents[0]["status"] == "ESCALATED"
    trajectory = (
        one(events, "trajectory_step") or one(events, "agent_step") or one(events, "agent_step_recorded")
    )
    assert trajectory, "escalation carries no trajectory"


@pytest.mark.parametrize("variant", VARIANTS)
def test_each_variant_reaches_a_decision_or_an_explicit_review(variant: str) -> None:
    _, _, incidents, _ = replay(variant)
    require_incident(incidents)
    assert incidents[0]["status"] in (
        "ATTRIBUTED",
        "NEEDS_REVIEW",
        "PLANNING",
        "AWAITING_APPROVAL",
        "EXECUTING",
        "VERIFYING",
        "RESOLVED",
        "ESCALATED",
    ), incidents[0]
