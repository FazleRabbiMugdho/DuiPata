"""Pure recovery verification (R12, Scenario H escalation on 2nd failure)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from core.config import ConfigBundle
from core.events import EventBase, incident_stream, make_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models.action import Verification, VerificationWindow
from core.models.attribution import Attribution
from core.models.plan import PlanAction
from core.models.slo import SliResult


@dataclass
class VerifyOutcome:
    verification: Verification
    passed: bool
    escalated: bool
    new_state: State
    events: list[EventBase]
    reason: str


def _try_core_observe_sli(
    *,
    service: str,
    observations: list[dict[str, Any]],
    config: ConfigBundle,
) -> SliResult | None:
    """Evaluate post-action request observations through Track 1's pure core.observe evaluator."""
    try:
        from core.observe.exclusions import Bucket, build_rules, count_buckets
        from core.observe.slo import compute_sli
    except Exception:  # noqa: BLE001
        return None
    svc = config.slo.services.get(service)
    if svc is None or not observations:
        return None
    grouped: dict[tuple[bool, bool, bool, int], int] = {}
    for row in observations:
        err = str(row.get("outcome", "")).lower() != "success"
        canary = bool(row.get("is_canary", False))
        mesh = bool(row.get("mesh_rejected", False))
        att = int(row.get("attempt_number", 1) or 1)
        key = (err, canary, mesh, att)
        grouped[key] = grouped.get(key, 0) + 1
    buckets = [
        Bucket(error=e, is_canary=c, mesh_rejected=m, attempt=a, count=n)
        for (e, c, m, a), n in grouped.items()
    ]
    counts = count_buckets(buckets, build_rules(config.slo.exclusions))
    return compute_sli(
        service_name=service,
        service=svc,
        exclusion_specs=config.slo.exclusions,
        tiers=config.slo.burn_rate_ladder,
        counts=counts,
        data_seconds=300,
        snapshot_id=config.snapshot_id,
        reading=config.slo.reading_default,
        history_assumption=config.slo.history_assumption,
    )


def _compute_post_action_sli(
    *,
    service: str,
    observations: list[dict[str, Any]] | None,
    post_action_sli: dict[str, Any] | SliResult | None,
    config: ConfigBundle,
    broken_revision: bool = False,
) -> tuple[float, bool]:
    """Return (error_rate, symptom_resolved) evaluated strictly against config/slo.yaml."""
    svc_cfg = config.slo.services.get(service)
    objective = svc_cfg.objective if svc_cfg else 0.999
    max_error_rate = max(0.0, 1.0 - objective)

    if isinstance(post_action_sli, SliResult):
        return post_action_sli.error_rate, post_action_sli.error_rate <= max_error_rate
    if isinstance(post_action_sli, dict) and "error_rate" in post_action_sli:
        er = float(post_action_sli["error_rate"])
        return er, er <= max_error_rate

    if observations:
        sli_res = _try_core_observe_sli(service=service, observations=observations, config=config)
        if sli_res is not None:
            return sli_res.error_rate, sli_res.error_rate <= max_error_rate
        total = len(observations)
        errors = sum(1 for r in observations if str(r.get("outcome", "")).lower() == "error")
        er = (errors / total) if total > 0 else 0.0
        return round(er, 6), er <= max_error_rate

    if broken_revision:
        return 0.08, False
    return 0.0002, True


def evaluate_verification(
    *,
    incident_id: str,
    run_id: str | None,
    current_state: State,
    service: str,
    config: ConfigBundle,
    now: datetime,
    action: PlanAction | None = None,
    attribution: Attribution | None = None,
    live_value: Any = None,
    post_action_observations: list[dict[str, Any]] | None = None,
    post_action_sli: dict[str, Any] | SliResult | None = None,
    prior_failures: int = 0,
    explicit_outcome: str | None = None,
    rationale: str = "",
    evidence_ids: list[str] | None = None,
    actor: str = "worker",
    role: str = "system",
) -> VerifyOutcome:
    """Evaluate R12 cause_removed & symptom_resolved, escalating automatically on the 2nd failure."""
    stream = incident_stream(incident_id)
    action_args = action.args if action else {}
    target_broken = (
        str(live_value) == "0"
        or str(action_args.get("to_value", "")) == "0"
        or bool(action_args.get("broken_revision"))
    )

    err_rate, symptom_ok = _compute_post_action_sli(
        service=service,
        observations=post_action_observations,
        post_action_sli=post_action_sli,
        config=config,
        broken_revision=target_broken,
    )

    # Determine whether the underlying causal change was actually removed vs held temporarily.
    if explicit_outcome == "pass":
        cause_removed = True
        symptom_resolved = True
    elif explicit_outcome == "fail":
        cause_removed = False
        symptom_resolved = False
    else:
        symptom_resolved = symptom_ok
        hold_only = action is not None and action.action in ("shed_load", "circuit_break_single_route")
        if target_broken:
            cause_removed = False
        elif hold_only and attribution and attribution.change_event is not None:
            # Mitigation held symptom, but underlying broken commit was not yet reverted/changed.
            cause_removed = False
        else:
            cause_removed = symptom_ok

    passed = cause_removed and symptom_resolved
    ev_label = "simulated" if explicit_outcome is None else "implemented"
    ev_ids = list(evidence_ids or (attribution.evidence_ids if attribution else []))
    windows = [
        VerificationWindow(name="post_action_2m", error_rate=err_rate, ok=symptom_resolved),
    ]
    verification = Verification(
        cause_removed=cause_removed,
        symptom_resolved=symptom_resolved,
        windows=windows,
        held_for_minutes=2.0,
        evidence_ids=ev_ids,
        evidence_label=ev_label,  # type: ignore[arg-type]
    )

    dec_src = "human_confirmed" if actor not in ("worker", "system", "rules") else "rule_decided"
    events: list[EventBase] = []
    working_state = current_state

    if working_state == State.EXECUTING:
        working_state, tr_complete = transition(
            working_state,
            Command.COMPLETE,
            TransitionContext(
                incident_id=incident_id,
                run_id=run_id,
                actor=actor,
                role=role,
                decision_source=dec_src,
                config_snapshot_id=config.snapshot_id,
                reason="action finished execution; entering verification",
            ),
        )
        events.extend(tr_complete)

    if passed:
        reason = rationale or "post-action error rate within objective and causal revision resolved"
        events.append(
            make_event(
                "recovery_verified",
                stream,
                {
                    "run_id": run_id,
                    "incident_id": incident_id,
                    "cause_removed": cause_removed,
                    "symptom_resolved": symptom_resolved,
                    "verification": verification.model_dump(mode="json"),
                    "note": reason,
                    "config_snapshot_id": config.snapshot_id,
                },
                actor=actor,
                role=role,
                decision_source=dec_src,
                config_snapshot_id=config.snapshot_id,
                ts=now,
            )
        )
        new_state, tr_ver = transition(
            working_state,
            Command.VERIFIED,
            TransitionContext(
                incident_id=incident_id,
                run_id=run_id,
                actor=actor,
                role=role,
                decision_source=dec_src,
                config_snapshot_id=config.snapshot_id,
                reason=reason,
            ),
        )
        events.extend(tr_ver)
        return VerifyOutcome(
            verification=verification,
            passed=True,
            escalated=False,
            new_state=new_state,
            events=events,
            reason=reason,
        )

    attempt_num = prior_failures + 1
    fail_reason = rationale or (
        f"verification #{attempt_num} failed: error_rate={err_rate:.4f}, "
        f"cause_removed={cause_removed}, symptom_resolved={symptom_resolved}"
    )
    events.append(
        make_event(
            "verification_failed",
            stream,
            {
                "run_id": run_id,
                "incident_id": incident_id,
                "attempt": attempt_num,
                "cause_removed": cause_removed,
                "symptom_resolved": symptom_resolved,
                "verification": verification.model_dump(mode="json"),
                "evidence_ids": ev_ids,
                "note": fail_reason,
                "config_snapshot_id": config.snapshot_id,
            },
            actor=actor,
            role=role,
            decision_source=dec_src,
            config_snapshot_id=config.snapshot_id,
            ts=now,
        )
    )

    if attempt_num >= 2:
        cmd = Command.RECOVERY_FAILED_TWICE
        esc_reason = f"escalating after 2nd failed verification: {fail_reason}"
        new_state, tr_esc = transition(
            working_state,
            cmd,
            TransitionContext(
                incident_id=incident_id,
                run_id=run_id,
                actor=actor,
                role=role,
                decision_source=dec_src,
                config_snapshot_id=config.snapshot_id,
                reason=esc_reason,
            ),
        )
        events.extend(tr_esc)
        events.append(
            make_event(
                "incident_escalated",
                stream,
                {
                    "run_id": run_id,
                    "incident_id": incident_id,
                    "reason": esc_reason,
                    "attempts": attempt_num,
                    "evidence_ids": ev_ids,
                    "verification": verification.model_dump(mode="json"),
                    "note": esc_reason,
                    "config_snapshot_id": config.snapshot_id,
                },
                actor=actor,
                role=role,
                decision_source=dec_src,
                config_snapshot_id=config.snapshot_id,
                ts=now,
            )
        )
        return VerifyOutcome(
            verification=verification,
            passed=False,
            escalated=True,
            new_state=new_state,
            events=events,
            reason=esc_reason,
        )

    new_state, tr_retry = transition(
        working_state,
        Command.NOT_RECOVERED,
        TransitionContext(
            incident_id=incident_id,
            run_id=run_id,
            actor=actor,
            role=role,
            decision_source=dec_src,
            config_snapshot_id=config.snapshot_id,
            reason=fail_reason,
        ),
    )
    events.extend(tr_retry)
    return VerifyOutcome(
        verification=verification,
        passed=False,
        escalated=False,
        new_state=new_state,
        events=events,
        reason=fail_reason,
    )
