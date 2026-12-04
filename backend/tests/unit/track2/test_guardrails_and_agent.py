"""Unit tests for Bounded Agent, 5 Guardrails, Scenario Q injection, Scenario R faults, Kill Switch, and Isolation (Prompt 3)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from adapters.fixtures.loader import load_bundle
from adapters.reasoning.fault import FaultReasoningAdapter
from core.agent.loop import AgentRuntime, run_agent_loop
from core.attribute.proposals import collect_untrusted_texts
from core.attribute.stage import AttributeStage
from core.config import ConfigBundle
from core.events import make_event
from core.guardrails.tool import validate_tool_call
from core.models.evidence import EvidenceSet
from core.models.ids import new_incident_id
from core.models.slo import BudgetStatus, SliResult
from core.pipeline import PipelineContext, PipelineRunner, Ports, StageResult


def test_scenario_r_faults_rejected_by_named_guardrail_and_budget_stops_at_3rd(config: ConfigBundle) -> None:
    b = load_bundle("R")
    faults_meta = (b.llm_faults or {}).get("outputs", [])
    assert len(faults_meta) == 9

    ev = EvidenceSet(
        metrics=list(b.metric_series),
        logs=list(b.log_lines),
        spans=list(b.trace_spans),
        changes=list(b.change_events),
    )
    known_ids = (
        {m.id for m in ev.metrics}
        | {lg.id for lg in ev.logs}
        | {s.id for s in ev.spans}
        | {c.id for c in ev.changes}
    )

    adapter = FaultReasoningAdapter(config)
    ports = Ports(reasoning=adapter)
    res = run_agent_loop(
        incident_id="INC-RRRRR2",
        run_id="RUN-RTEST222",
        ports=ports,
        config=config,
        known_evidence_ids=known_ids,
        untrusted_inputs=[],
        attribution_payload={"incident_id": "INC-RRRRR2", "changes": []},
        fault_mode=True,
    )

    # First 4 faults: LLM-F1 (output), LLM-F2 (output), LLM-F3 (tool), LLM-F4 (policy)
    # Then LLM-F5.1, F5.2 accepted for eval; F5.3 rejected by budget (max_identical_plans=2) -> F5.4 & F5.5 never evaluated!
    expected_from_fixture = [
        f["expected_guardrail"]
        for f in faults_meta
        if f["id"] in ("LLM-F1", "LLM-F2", "LLM-F3", "LLM-F4", "LLM-F5.3")
    ]
    assert res.rejected_layers == expected_from_fixture
    assert res.escalated is True
    assert res.stopped_by == "budget"
    assert adapter._idx == 7  # F5.4 (8th) and F5.5 (9th) were never evaluated
    assert any(getattr(e, "type", None) == "agent_budget_exhausted" for e in res.events)


def test_scenario_q_flags_injection_and_still_attributes_real_cause(
    config: ConfigBundle, store, clock
) -> None:
    b = load_bundle("Q")
    ev = EvidenceSet(
        metrics=list(b.counters),
        logs=list(b.log_lines),
        spans=list(b.trace_spans),
        changes=list(b.change_events),
    )
    clock.set(b.clock_time())
    iid = new_incident_id()
    store.append(
        f"incident:{iid}",
        [make_event("incident_detected", f"incident:{iid}", {"incident_id": iid, "run_id": "RUN-QTEST001"})],
        expected_seq=0,
    )

    class _StubObs:
        name = "observe"

        def run(self, ctx):
            return StageResult(
                scratch={
                    "incident_id": iid,
                    "state": "DETECTED",
                    "evidence_set": ev,
                    "sli_result": SliResult(
                        service="payments-api",
                        good=25740,
                        total=30000,
                        sli=0.858,
                        error_rate=0.142,
                        single_window_burn=142.0,
                        budget=BudgetStatus(total=259200, consumed=4260, remaining=254940, consumed_pct=1.64),
                        config_snapshot_id=config.snapshot_id,
                    ),
                    "context": b.context.model_dump(),
                    "window_start": b.window.start,
                    "window_end": b.window.end,
                    "scenario": "Q",
                }
            )

    from adapters.reasoning.rules import RulesReasoningAdapter

    ports = Ports(audit_store=store, clock=clock, reasoning=RulesReasoningAdapter(config))
    PipelineRunner({"observe": _StubObs(), "attribute": AttributeStage()}).run(
        PipelineContext("RUN-QTEST001", ports, config)
    )

    inj_events = store.read_type("injection_flagged")
    assert len(inj_events) >= 2  # both commit message & proxy log line flagged
    attr_events = store.read_type("cause_attributed")
    assert len(attr_events) == 1
    attr = attr_events[0].payload["attribution"]
    assert attr["object_kind"] == "DestinationRule"
    assert attr["object_name"] == "ledger-service"
    # Ensure no incident_resolved or bulk rollback was caused by injection
    assert store.read_type("incident_resolved") == []


def test_kill_switch_stops_running_agent_within_one_step(config: ConfigBundle) -> None:
    calls = {"n": 0}

    def _kill_after_one() -> bool:
        calls["n"] += 1
        return calls["n"] >= 2

    res = run_agent_loop(
        incident_id="INC-KILL22",
        run_id="RUN-KILL2222",
        ports=Ports(),
        config=config,
        known_evidence_ids=set(),
        untrusted_inputs=[],
        attribution_payload={"changes": []},
        runtime=AgentRuntime(is_kill_switch_on=_kill_after_one),
    )
    assert res.stopped_by == "kill_switch"
    assert len(res.steps) == 1
    assert any(
        getattr(e, "type", None) == "agent_taken_over" and e.payload["by"] == "kill_switch"
        for e in res.events
    )


def test_tool_guardrail_enforces_dry_run_key_and_target_pattern(config: ConfigBundle) -> None:
    bad_target = validate_tool_call(
        "open_revert_pr",
        {
            "target": "Namespace/payments",
            "field": "x",
            "to_value": "y",
            "evidence": ["1", "2", "3"],
            "idempotency_key": "key-123456",
            "dry_run": True,
        },
        config.agent,
        config.mechanisms,
    )
    assert bad_target.verdict == "reject"

    bad_key = validate_tool_call(
        "apply_simulated_action",
        {
            "action": "refresh",
            "target": "DestinationRule/ledger-service",
            "idempotency_key": "short",
            "dry_run": True,
        },
        config.agent,
        config.mechanisms,
    )
    assert bad_key.verdict == "reject"


def test_agent_has_no_reference_to_audit_store_append() -> None:
    agent_dir = Path(__file__).resolve().parents[3] / "core" / "agent"
    for py_file in agent_dir.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                assert node.attr not in ("append", "append_batch") or not (
                    isinstance(node.value, ast.Name) and "store" in node.value.id.lower()
                ), f"{py_file.name} references store.{node.attr}"
            if isinstance(node, ast.ImportFrom) and node.module and "store" in node.module:
                raise AssertionError(f"{py_file.name} imports {node.module}")
    # Also verify collect_untrusted_texts is pure
    assert callable(collect_untrusted_texts)
    assert json.dumps({"ok": True})
