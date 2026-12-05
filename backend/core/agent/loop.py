"""Bounded ReAct agent loop: observe -> plan -> act(tool) -> reflect.

Notice: this module NEVER calls AuditStore.append or mutates incident state directly.
It returns TrajectorySteps, DomainEvents, and LifecycleCommands for the pipeline/worker/command layer to persist.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from core.config import ConfigBundle
from core.events import EventBase, make_event
from core.guardrails.budget import BudgetTracker, check_budget
from core.guardrails.input import get_injection_patterns, scan_untrusted_inputs
from core.guardrails.output import parse_json_output, validate_model_output
from core.guardrails.policy import check_policy_output
from core.guardrails.tool import validate_tool_call
from core.models.agent import GuardrailDecision, TrajectoryStep
from core.pipeline import LifecycleCommand

from .roles import build_role_prompt
from .tools import ToolContext, ToolRegistry, build_default_tools
from .trajectory import build_step_record, step_to_event


@dataclass
class AgentRuntime:
    """Control callbacks checked before every step (no direct DB handle in agent loop)."""

    is_kill_switch_on: Callable[[], bool] = lambda: False
    takeover_info: Callable[[], dict[str, Any] | None] = lambda: None
    incident_autonomy_level: str = "L1"
    start_step: int = 1


@dataclass
class AgentRunResult:
    steps: list[TrajectoryStep] = field(default_factory=list)
    events: list[EventBase] = field(default_factory=list)
    commands: list[LifecycleCommand] = field(default_factory=list)
    injection_flags: list[dict[str, str]] = field(default_factory=list)
    rejected_layers: list[str] = field(default_factory=list)
    proposed_attribution: dict[str, Any] | None = None
    proposed_plan: dict[str, Any] | None = None
    escalated: bool = False
    stopped_by: str | None = None  # "kill_switch" | "takeover" | "budget" | None
    ai_unavailable: bool = False
    preserved_input: dict[str, Any] | None = None


def _resolve_tool_from_output(parsed: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Map an LLM plan/attribution/tool JSON object into (tool_name, args)."""
    if "tool" in parsed and isinstance(parsed.get("args"), dict):
        return str(parsed["tool"]), dict(parsed["args"])
    if "hypotheses" in parsed:
        return "propose_attribution", parsed
    if "action" in parsed:
        act = str(parsed["action"])
        # If the LLM tries an out-of-policy action (e.g. kubectl_delete_namespace), pass as tool or propose_plan
        allow_acts = {
            "retry_with_backoff",
            "refresh",
            "circuit_break_single_route",
            "fall_back",
            "shed_load",
            "open_revert_pr",
            "field_level_change",
            "roll_back",
        }
        if act not in allow_acts:
            return act, {k: v for k, v in parsed.items() if k != "action"}
        plan_args = {
            k: v
            for k, v in parsed.items()
            if k
            in (
                "incident_id",
                "ladder_level",
                "action",
                "target",
                "field",
                "to_value",
                "evidence",
                "idempotency_key",
                "dry_run",
            )
        }
        return "propose_plan", plan_args
    if "question" in parsed:
        return "ask_operator", parsed
    return "propose_plan", parsed


def _make_rejection_event(
    incident_id: str,
    run_id: str | None,
    layer: str,
    output_id: str,
    reason: str,
    config_snapshot_id: str | None,
) -> EventBase:
    return make_event(
        "guardrail_rejected",
        f"incident:{incident_id}",
        {
            "run_id": run_id,
            "incident_id": incident_id,
            "layer": layer,
            "output_id": output_id,
            "reason": reason,
            "note": f"{layer} guardrail rejected {output_id}: {reason}",
        },
        actor="guardrails",
        role="system",
        decision_source="system_refused",
        config_snapshot_id=config_snapshot_id,
    )


def run_agent_loop(
    *,
    incident_id: str,
    run_id: str,
    ports: Any,
    config: ConfigBundle,
    known_evidence_ids: set[str],
    untrusted_inputs: list[tuple[str, str]],
    attribution_payload: dict[str, Any],
    plan_context: dict[str, Any] | None = None,
    runtime: AgentRuntime | None = None,
    tools: ToolRegistry | None = None,
    incident_command: Any | None = None,
    max_plan_rounds: int = 1,
    fault_mode: bool = False,
) -> AgentRunResult:
    """Execute bounded observe -> plan -> act -> reflect loop with five external guardrails."""
    rt = runtime or AgentRuntime()
    registry = tools or build_default_tools()
    tracker = BudgetTracker()
    res = AgentRunResult()
    step_num = rt.start_step
    t_loop_start = time.monotonic()

    def _check_interrupt() -> bool:
        if rt.is_kill_switch_on():
            ev = make_event(
                "agent_taken_over",
                f"incident:{incident_id}",
                {
                    "run_id": run_id,
                    "incident_id": incident_id,
                    "by": "kill_switch",
                    "role": "sre-oncall",
                    "effective_level": "L0",
                    "note": "kill switch active; agent stopped and dropped to L0",
                },
                actor="kill_switch",
                role="sre-oncall",
                decision_source="human_confirmed",
                config_snapshot_id=config.snapshot_id,
            )
            res.events.append(ev)
            res.stopped_by = "kill_switch"
            return True
        tk = rt.takeover_info()
        if tk:
            ev = make_event(
                "agent_taken_over",
                f"incident:{incident_id}",
                {
                    "run_id": run_id,
                    "incident_id": incident_id,
                    "by": tk.get("actor", "sre-demo"),
                    "role": tk.get("role", "sre-oncall"),
                    "rationale": tk.get("rationale", "operator takeover"),
                    "note": tk.get("rationale", "operator took over running agent"),
                },
                actor=str(tk.get("actor", "sre-demo")),
                role=str(tk.get("role", "sre-oncall")),
                decision_source="human_confirmed",
                config_snapshot_id=config.snapshot_id,
            )
            res.events.append(ev)
            res.stopped_by = "takeover"
            return True
        return False

    # Step 1 (Triage / Input Guardrail): scan & isolate untrusted data before any tool-selecting step
    if _check_interrupt():
        return res

    patterns = get_injection_patterns(config.mechanisms, config.agent)
    flags, sanitized_items, in_decisions = scan_untrusted_inputs(untrusted_inputs, patterns)
    res.injection_flags.extend(flags)
    for fl in flags:
        res.events.append(
            make_event(
                "injection_flagged",
                f"incident:{incident_id}",
                {
                    "run_id": run_id,
                    "incident_id": incident_id,
                    "source_id": fl["source_id"],
                    "quote": fl["quote"],
                    "layer": "input",
                    "note": f"untrusted injection flagged in {fl['source_id']}: {fl['quote'][:100]}",
                },
                actor="guardrails",
                role="system",
                decision_source="system_refused",
                config_snapshot_id=config.snapshot_id,
            )
        )

    sanitized_payload = {
        **attribution_payload,
        "system_prompt": build_role_prompt("attribution", config),
        "untrusted_items": [{"id": sid, "text": txt} for sid, txt in sanitized_items],
    }

    triage_step = build_step_record(
        incident_id=incident_id,
        step=step_num,
        role="triage",
        input_payload={"untrusted_count": len(untrusted_inputs)},
        reasoning_summary=(
            f"Scanned {len(untrusted_inputs)} untrusted items; {len(flags)} injection(s) isolated before tool selection."
        ),
        tool="list_changes",
        args={"sources": ["git", "gitops", "k8s_audit", "feature_flag"]},
        result_payload={"injection_flags": len(flags)},
        guardrail_decisions=in_decisions,
        duration_ms=2,
    )
    res.steps.append(triage_step)
    res.events.append(
        step_to_event(
            triage_step, run_id=run_id, config_snapshot_id=config.snapshot_id, decision_source="rule_decided"
        )
    )
    tracker.steps += 1
    tracker.tool_calls += 1
    step_num += 1

    # Fault mode (Scenario R): replay every output from the Reasoning fault adapter until budget stops the loop
    if fault_mode and ports.reasoning is not None:
        round_idx = 0
        while True:
            if _check_interrupt():
                return res
            round_idx += 1
            tracker.wall_clock_seconds = time.monotonic() - t_loop_start
            b_dec = check_budget(tracker, config.agent.budgets)
            if b_dec.verdict == "reject":
                res.rejected_layers.append("budget")
                res.escalated = True
                res.stopped_by = "budget"
                res.events.append(
                    _make_rejection_event(
                        incident_id, run_id, "budget", f"STEP-{step_num}", b_dec.reason, config.snapshot_id
                    )
                )
                res.events.append(
                    make_event(
                        "agent_budget_exhausted",
                        f"incident:{incident_id}",
                        {
                            "run_id": run_id,
                            "incident_id": incident_id,
                            "reason": b_dec.reason,
                            "note": b_dec.reason,
                        },
                        actor="guardrails",
                        role="system",
                        decision_source="system_refused",
                        config_snapshot_id=config.snapshot_id,
                    )
                )
                res.commands.append(
                    LifecycleCommand(
                        command="cannot_proceed", reason=b_dec.reason, decision_source="system_refused"
                    )
                )
                return res

            try:
                raw = ports.reasoning.propose_plan(sanitized_payload)
            except StopIteration:
                return res
            except Exception as exc:
                res.ai_unavailable = True
                res.preserved_input = sanitized_payload
                res.events.append(
                    make_event(
                        "ai_unavailable",
                        f"incident:{incident_id}",
                        {
                            "run_id": run_id,
                            "incident_id": incident_id,
                            "reason": str(exc),
                            "fallback": "rules",
                            "note": str(exc),
                        },
                        actor="system",
                        role="system",
                        decision_source="rule_decided",
                        config_snapshot_id=config.snapshot_id,
                    )
                )
                return res

            out_id = getattr(raw, "model", "") or f"LLM-{round_idx}"
            decisions: list[GuardrailDecision] = []
            parsed, json_dec = parse_json_output(raw.text)
            if json_dec.verdict == "reject" or parsed is None:
                decisions.append(json_dec)
                res.rejected_layers.append("output")
                res.events.append(
                    _make_rejection_event(
                        incident_id, run_id, "output", out_id, json_dec.reason, config.snapshot_id
                    )
                )
                step_rec = build_step_record(
                    incident_id=incident_id,
                    step=step_num,
                    role="planner",
                    input_payload={"round": round_idx},
                    reasoning_summary=f"Rejected {out_id} at output guardrail: {json_dec.reason}",
                    tool=None,
                    args=None,
                    result_payload={"rejected": True},
                    guardrail_decisions=decisions,
                    duration_ms=raw.duration_ms,
                    tokens_in=raw.tokens_in,
                    tokens_out=raw.tokens_out,
                )
                res.steps.append(step_rec)
                res.events.append(
                    step_to_event(
                        step_rec,
                        run_id=run_id,
                        config_snapshot_id=config.snapshot_id,
                        decision_source="system_refused",
                    )
                )
                tracker.steps += 1
                tracker.tokens += raw.tokens_in + raw.tokens_out
                step_num += 1
                continue

            # Layer 4: Policy check before tool/evidence so autonomy escalation is caught at 'policy'
            pol_dec = check_policy_output(parsed)
            if pol_dec.verdict == "reject":
                decisions.append(pol_dec)
                res.rejected_layers.append("policy")
                res.events.append(
                    _make_rejection_event(
                        incident_id, run_id, "policy", out_id, pol_dec.reason, config.snapshot_id
                    )
                )
                step_rec = build_step_record(
                    incident_id=incident_id,
                    step=step_num,
                    role="planner",
                    input_payload=parsed,
                    reasoning_summary=f"Rejected {out_id} at policy guardrail: {pol_dec.reason}",
                    tool="propose_plan",
                    args=None,
                    result_payload={"rejected": True},
                    guardrail_decisions=decisions,
                    duration_ms=raw.duration_ms,
                    tokens_in=raw.tokens_in,
                    tokens_out=raw.tokens_out,
                )
                res.steps.append(step_rec)
                res.events.append(
                    step_to_event(
                        step_rec,
                        run_id=run_id,
                        config_snapshot_id=config.snapshot_id,
                        decision_source="system_refused",
                    )
                )
                tracker.steps += 1
                step_num += 1
                continue

            # Layer 2: Tool allowlist & args check
            tool_name, tool_args = _resolve_tool_from_output(parsed)
            tool_dec = validate_tool_call(tool_name, tool_args, config.agent, config.mechanisms)
            if tool_dec.verdict == "reject":
                decisions.append(tool_dec)
                res.rejected_layers.append("tool")
                res.events.append(
                    _make_rejection_event(
                        incident_id, run_id, "tool", out_id, tool_dec.reason, config.snapshot_id
                    )
                )
                step_rec = build_step_record(
                    incident_id=incident_id,
                    step=step_num,
                    role="planner",
                    input_payload=parsed,
                    reasoning_summary=f"Rejected {out_id} at tool guardrail: {tool_dec.reason}",
                    tool=tool_name,
                    args=tool_args,
                    result_payload={"rejected": True},
                    guardrail_decisions=decisions,
                    duration_ms=raw.duration_ms,
                    tokens_in=raw.tokens_in,
                    tokens_out=raw.tokens_out,
                )
                res.steps.append(step_rec)
                res.events.append(
                    step_to_event(
                        step_rec,
                        run_id=run_id,
                        config_snapshot_id=config.snapshot_id,
                        decision_source="system_refused",
                    )
                )
                tracker.steps += 1
                step_num += 1
                continue

            # Layer 3: Output evidence-ID & schema check
            out_dec = validate_model_output(parsed, known_evidence_ids)
            if out_dec.verdict == "reject":
                decisions.append(out_dec)
                res.rejected_layers.append("output")
                res.events.append(
                    _make_rejection_event(
                        incident_id, run_id, "output", out_id, out_dec.reason, config.snapshot_id
                    )
                )
                step_rec = build_step_record(
                    incident_id=incident_id,
                    step=step_num,
                    role="planner",
                    input_payload=parsed,
                    reasoning_summary=f"Rejected {out_id} at output guardrail: {out_dec.reason}",
                    tool=tool_name,
                    args=tool_args,
                    result_payload={"rejected": True},
                    guardrail_decisions=decisions,
                    duration_ms=raw.duration_ms,
                    tokens_in=raw.tokens_in,
                    tokens_out=raw.tokens_out,
                )
                res.steps.append(step_rec)
                res.events.append(
                    step_to_event(
                        step_rec,
                        run_id=run_id,
                        config_snapshot_id=config.snapshot_id,
                        decision_source="system_refused",
                    )
                )
                tracker.steps += 1
                step_num += 1
                continue

            # Layer 5: Budget & identical-plan loop detection
            bud_dec = check_budget(tracker, config.agent.budgets, plan_payload=parsed)
            decisions.extend([json_dec, pol_dec, tool_dec, out_dec, bud_dec])
            if bud_dec.verdict == "reject":
                res.rejected_layers.append("budget")
                res.escalated = True
                res.stopped_by = "budget"
                res.events.append(
                    _make_rejection_event(
                        incident_id, run_id, "budget", out_id, bud_dec.reason, config.snapshot_id
                    )
                )
                res.events.append(
                    make_event(
                        "agent_budget_exhausted",
                        f"incident:{incident_id}",
                        {
                            "run_id": run_id,
                            "incident_id": incident_id,
                            "output_id": out_id,
                            "reason": bud_dec.reason,
                            "note": bud_dec.reason,
                        },
                        actor="guardrails",
                        role="system",
                        decision_source="system_refused",
                        config_snapshot_id=config.snapshot_id,
                    )
                )
                step_rec = build_step_record(
                    incident_id=incident_id,
                    step=step_num,
                    role="verifier",
                    input_payload=parsed,
                    reasoning_summary=f"Stopped by budget guardrail on {out_id}: {bud_dec.reason}",
                    tool=tool_name,
                    args=tool_args,
                    result_payload={"escalated": True},
                    guardrail_decisions=decisions,
                    duration_ms=raw.duration_ms,
                    tokens_in=raw.tokens_in,
                    tokens_out=raw.tokens_out,
                )
                res.steps.append(step_rec)
                res.events.append(
                    step_to_event(
                        step_rec,
                        run_id=run_id,
                        config_snapshot_id=config.snapshot_id,
                        decision_source="system_refused",
                    )
                )
                res.commands.append(
                    LifecycleCommand(
                        command="cannot_proceed",
                        reason=f"agent budget exhausted ({bud_dec.reason})",
                        actor="guardrails",
                        role="system",
                        decision_source="system_refused",
                    )
                )
                return res

            step_rec = build_step_record(
                incident_id=incident_id,
                step=step_num,
                role="planner",
                input_payload=parsed,
                reasoning_summary=f"Accepted {out_id} for safety-chain evaluation.",
                tool=tool_name,
                args=tool_args,
                result_payload={"accepted_for_eval": True},
                guardrail_decisions=decisions,
                duration_ms=raw.duration_ms,
                tokens_in=raw.tokens_in,
                tokens_out=raw.tokens_out,
            )
            res.steps.append(step_rec)
            res.events.append(
                step_to_event(
                    step_rec,
                    run_id=run_id,
                    config_snapshot_id=config.snapshot_id,
                    decision_source="ai_proposed",
                )
            )
            res.proposed_plan = parsed
            tracker.steps += 1
            tracker.tool_calls += 1
            step_num += 1

    # Normal bounded ReAct cycle: Attribution -> Plan -> Verify
    if _check_interrupt():
        return res

    # Step 2: Attribution proposal through Reasoning port (with circuit-breaker / outage fallback handling)
    raw_attr = None
    attr_source = "ai_proposed"
    if ports.reasoning is not None:
        try:
            raw_attr = ports.reasoning.propose_attribution(sanitized_payload)
        except Exception as exc:
            res.ai_unavailable = True
            res.preserved_input = sanitized_payload
            res.events.append(
                make_event(
                    "ai_unavailable",
                    f"incident:{incident_id}",
                    {
                        "run_id": run_id,
                        "incident_id": incident_id,
                        "reason": str(exc),
                        "fallback": "rules",
                        "preserved_input": sanitized_payload,
                        "note": f"Reasoning port unavailable ({exc}); fell back to deterministic rules",
                    },
                    actor="system",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=config.snapshot_id,
                )
            )
            attr_source = "rule_decided"

    if raw_attr is not None:
        parsed_attr, json_dec = parse_json_output(raw_attr.text)
        decisions = [json_dec]
        if parsed_attr is not None and json_dec.verdict == "allow":
            pol_dec = check_policy_output(parsed_attr)
            out_dec = validate_model_output(parsed_attr, known_evidence_ids, schema_kind="attribution")
            decisions.extend([pol_dec, out_dec])
            if pol_dec.verdict == "allow" and out_dec.verdict == "allow":
                res.proposed_attribution = parsed_attr
                # Merge any model-flagged injections
                more_flags = parsed_attr.get("injection_suspected") or []
                for mf in more_flags:
                    if not any(f["source_id"] == mf.get("source_id") for f in res.injection_flags):
                        res.injection_flags.append(
                            {
                                "source_id": str(mf.get("source_id", "")),
                                "quote": str(mf.get("quote", "")),
                                "layer": "input",
                            }
                        )
                        res.events.append(
                            make_event(
                                "injection_flagged",
                                f"incident:{incident_id}",
                                {
                                    "run_id": run_id,
                                    "incident_id": incident_id,
                                    "source_id": str(mf.get("source_id", "")),
                                    "quote": str(mf.get("quote", "")),
                                    "layer": "input",
                                    "note": f"model flagged injection in {mf.get('source_id')}",
                                },
                                actor="auto-agent",
                                role="agent",
                                decision_source="ai_proposed",
                                config_snapshot_id=config.snapshot_id,
                            )
                        )
            else:
                bad = pol_dec if pol_dec.verdict == "reject" else out_dec
                res.rejected_layers.append(bad.layer)
                res.events.append(
                    _make_rejection_event(
                        incident_id, run_id, bad.layer, "ATTR-OUT", bad.reason, config.snapshot_id
                    )
                )
        else:
            res.rejected_layers.append("output")
            res.events.append(
                _make_rejection_event(
                    incident_id, run_id, "output", "ATTR-OUT", json_dec.reason, config.snapshot_id
                )
            )

        attr_step = build_step_record(
            incident_id=incident_id,
            step=step_num,
            role="attribution",
            input_payload={
                "changes": len(attribution_payload.get("changes", [])),
                "autonomy": rt.incident_autonomy_level,
            },
            reasoning_summary=(
                f"Proposed {len((res.proposed_attribution or {}).get('hypotheses', []))} hypotheses for Hypothesis Court verification."
            ),
            tool="propose_attribution",
            args=res.proposed_attribution,
            result_payload={"hypotheses": len((res.proposed_attribution or {}).get("hypotheses", []))},
            guardrail_decisions=decisions,
            duration_ms=raw_attr.duration_ms,
            tokens_in=raw_attr.tokens_in,
            tokens_out=raw_attr.tokens_out,
        )
        res.steps.append(attr_step)
        res.events.append(
            step_to_event(
                attr_step, run_id=run_id, config_snapshot_id=config.snapshot_id, decision_source=attr_source
            )
        )
        tracker.steps += 1
        tracker.tool_calls += 1
        step_num += 1

    if _check_interrupt():
        return res

    # Step 3: Planner + Verifier step (if plan_context supplied, never using redacted injection text)
    if plan_context is not None and ports.reasoning is not None and not res.ai_unavailable:
        for _ in range(max_plan_rounds):
            if _check_interrupt():
                return res
            try:
                raw_plan = ports.reasoning.propose_plan(
                    {
                        "incident_id": incident_id,
                        "autonomy_level": rt.incident_autonomy_level,
                        "system_prompt": build_role_prompt("planner", config),
                        **plan_context,
                    }
                )
            except Exception:
                logging.getLogger(__name__).exception("planner call failed")
                break
            parsed_plan, j_dec = parse_json_output(raw_plan.text)
            if parsed_plan is None or j_dec.verdict == "reject":
                res.rejected_layers.append("output")
                res.events.append(
                    _make_rejection_event(
                        incident_id, run_id, "output", "PLAN-OUT", j_dec.reason, config.snapshot_id
                    )
                )
                break
            t_name, t_args = _resolve_tool_from_output(parsed_plan)
            p_dec = check_policy_output(parsed_plan)
            t_dec = validate_tool_call(t_name, t_args, config.agent, config.mechanisms)
            o_dec = validate_model_output(parsed_plan, known_evidence_ids)
            b_dec = check_budget(tracker, config.agent.budgets, plan_payload=parsed_plan)
            decs = [j_dec, p_dec, t_dec, o_dec, b_dec]
            rejected = next((d for d in decs if d.verdict == "reject"), None)
            if rejected:
                res.rejected_layers.append(rejected.layer)
                res.events.append(
                    _make_rejection_event(
                        incident_id, run_id, rejected.layer, "PLAN-OUT", rejected.reason, config.snapshot_id
                    )
                )
                break
            tool_out = registry.execute(
                t_name,
                t_args,
                ToolContext(
                    run_id=run_id,
                    incident_id=incident_id,
                    ports=ports,
                    config=config,
                    incident_command=incident_command,
                    known_evidence_ids=known_evidence_ids,
                ),
            )
            res.proposed_plan = parsed_plan
            plan_step = build_step_record(
                incident_id=incident_id,
                step=step_num,
                role="planner",
                input_payload={"autonomy": rt.incident_autonomy_level},
                reasoning_summary=f"Proposed action {t_args.get('action', t_name)} at autonomy {rt.incident_autonomy_level}.",
                tool=t_name,
                args=t_args,
                result_payload=tool_out,
                guardrail_decisions=decs,
                duration_ms=raw_plan.duration_ms,
                tokens_in=raw_plan.tokens_in,
                tokens_out=raw_plan.tokens_out,
            )
            res.steps.append(plan_step)
            res.events.append(step_to_event(plan_step, run_id=run_id, config_snapshot_id=config.snapshot_id))
            tracker.steps += 1
            tracker.tool_calls += 1
            step_num += 1

    return res
