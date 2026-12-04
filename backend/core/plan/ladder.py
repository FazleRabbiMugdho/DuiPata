"""Ordered recovery ladder plan builder (R4, §2.6, config/ladder.yaml)."""

from __future__ import annotations

from typing import Any

from core.config import ConfigBundle, LadderLevel
from core.models.attribution import Attribution
from core.models.decide import BlastRadius
from core.models.errors import ValidationFailed
from core.models.ids import IncidentId, new_action_id, new_plan_id
from core.models.plan import Plan, PlanAction
from core.models.telemetry import ChangeEvent

from .revert_conflict import detect_revert_conflict

CONFIG_FIX_MECHANISMS = frozenset(
    {
        "connection_pool_exhaustion",
        "pending_queue_overflow",
        "h2_active_overflow",
        "outlier_full_ejection",
        "outlier_partial_ejection",
        "deadline_exceeded",
        "local_rate_limit",
    }
)


def _action_target(attribution: Attribution | None, default_service: str | None = None) -> str:
    if attribution and attribution.object_kind and attribution.object_name:
        return f"{attribution.object_kind}/{attribution.object_name}"
    if default_service:
        return f"Service/{default_service}"
    return "Service/payments-api"


def _make_action(
    action_name: str,
    level_cfg: LadderLevel,
    target: str,
    args: dict[str, Any],
    blast_services: int,
) -> PlanAction:
    if level_cfg.reversible is not True:
        raise ValidationFailed(
            f"action '{action_name}' lacks a valid reversibility assessment",
            field="reversibility",
            action=action_name,
        )
    return PlanAction(
        id=new_action_id(),
        action=action_name,
        target=target,
        args=args,
        ladder_level=level_cfg.level,
        idempotency_class=level_cfg.idempotency,
        reversibility=level_cfg.reversible,
        blast_radius=0 if action_name == "escalate" else max(1, blast_services),
        requires_approval=False,
        guard_verdicts=[],
    )


def build_plan(
    *,
    incident_id: IncidentId,
    config: ConfigBundle,
    attribution: Attribution | None,
    blast_radius: BlastRadius | None = None,
    change_events: list[ChangeEvent] | None = None,
    scenario_context: dict[str, Any] | None = None,
    remediation_adapter: str = "simulated",
    requested_actions: list[str] | None = None,
    mode: str | None = None,
    edited_from: str | None = None,
) -> Plan:
    """Build an ordered Plan (least -> most invasive) from config/ladder.yaml."""
    ladder_cfg = config.ladder
    levels_by_action: dict[str, LadderLevel] = {lv.action: lv for lv in ladder_cfg.levels}
    forbidden_first = set(ladder_cfg.forbidden_first_step)
    ctx = scenario_context or {}
    events = list(change_events or [])

    if requested_actions is not None:
        if not requested_actions:
            raise ValidationFailed("actions list cannot be empty", field="actions")
        if requested_actions[0] in forbidden_first:
            raise ValidationFailed(
                f"forbidden first step: '{requested_actions[0]}' cannot be the first action in a recovery plan",
                field="actions",
                forbidden_first_step=list(forbidden_first),
            )
        for name in requested_actions:
            if name not in levels_by_action:
                raise ValidationFailed(
                    f"unknown or unassessed ladder action '{name}'",
                    field="actions",
                    valid_actions=list(levels_by_action),
                )

    blast_count = len(blast_radius.services) if blast_radius and blast_radius.services else 1
    primary_route = blast_radius.routes[0] if blast_radius and blast_radius.routes else "/v1/payments/charge"
    target = _action_target(
        attribution, blast_radius.services[0] if blast_radius and blast_radius.services else None
    )
    conflict = detect_revert_conflict(
        target,
        attribution,
        events,
        config,
        declared_pattern=ctx.get("declared_emergency_pattern"),
    )

    candidate_names: list[str]
    if requested_actions is not None:
        candidate_names = list(requested_actions)
        if "escalate" not in candidate_names:
            candidate_names.append("escalate")
    elif mode == "controller_conflict":
        candidate_names = ["roll_back", "escalate"]
    elif mode == "metastable_hold":
        candidate_names = ["shed_load", "escalate"]
    elif attribution is None:
        candidate_names = ["escalate"]
    elif attribution.mechanism == "pod_crash":
        candidate_names = ["refresh", "escalate"]
    elif attribution.mechanism == "genuine_upstream_error":
        candidate_names = ["shed_load", "escalate"]
    elif attribution.mechanism in CONFIG_FIX_MECHANISMS or attribution.change_event is not None:
        git_action = "field_level_change" if conflict.has_conflict else "open_revert_pr"
        candidate_names = ["circuit_break_single_route", git_action]
        # Include out-of-band roll_back only when simulated adapter is active and not pure-git mode,
        # so the safety chain can evaluate/rewrite/refuse out-of-band actions visibly.
        if remediation_adapter == "simulated":
            candidate_names.append("roll_back")
        candidate_names.append("escalate")
    else:
        candidate_names = ["shed_load", "escalate"]

    # Sort least -> most invasive by ladder level (keeping escalate strictly last).
    non_escalate = [n for n in candidate_names if n != "escalate"]
    non_escalate.sort(key=lambda n: levels_by_action[n].level)
    ordered = non_escalate + (["escalate"] if "escalate" in candidate_names else [])

    if ordered and ordered[0] in forbidden_first:
        raise ValidationFailed(
            f"forbidden first step '{ordered[0]}' cannot lead the plan",
            field="actions",
        )

    actions: list[PlanAction] = []
    for name in ordered:
        lv = levels_by_action[name]
        args = _build_action_args(
            name=name,
            lv=lv,
            target=target,
            primary_route=primary_route,
            attribution=attribution,
            conflict=conflict,
            config=config,
        )
        act_target = primary_route if name == "circuit_break_single_route" else target
        actions.append(_make_action(name, lv, act_target, args, blast_count))

    return Plan(
        id=new_plan_id(),
        incident_id=incident_id,
        actions=actions,
        approval_state="pending",
        edited_from=edited_from,
    )


def _build_action_args(
    *,
    name: str,
    lv: LadderLevel,
    target: str,
    primary_route: str,
    attribution: Attribution | None,
    conflict: Any,
    config: ConfigBundle,
) -> dict[str, Any]:
    fields = conflict.fields or []
    first_field = fields[0] if fields else {}
    ce = attribution.change_event if attribution else None

    if name in ("open_revert_pr", "field_level_change", "roll_back"):
        args: dict[str, Any] = {
            "target": target,
            "field": first_field.get("field", ce.field if ce else ""),
            "from_value": first_field.get("from_value", ce.current_value if ce else ""),
            "to_value": first_field.get("to_value", ce.previous_value if ce else ""),
            "fields": fields,
            "via": lv.via or ("git" if name != "roll_back" else "out_of_band"),
        }
        if ce and ce.commit_sha:
            args["commit_sha"] = ce.commit_sha
        if name == "field_level_change" and conflict.has_conflict:
            args["field_level_only"] = True
            args["preserved_records"] = conflict.preserved_records
            args["preserved_commits"] = conflict.preserved_commits
            args["conflict_reason"] = conflict.reason
        return args

    if name == "circuit_break_single_route":
        return {"route": primary_route, "max_pending_requests": 256, "via": "route_local"}

    if name == "shed_load":
        return {
            "service": target.partition("/")[2] or "payments-api",
            "shed_percent": 25,
            "hold": True,
            "hold_minutes": config.slo.verification.hold_minutes,
        }

    if name == "refresh":
        return {"target": target, "scope": "pod"}

    if name == "escalate":
        return {"reason": "human review or handoff required", "target": target}

    return {"target": target}
