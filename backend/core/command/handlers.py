"""IncidentCommand port implementation (Track 3)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core.config import ConfigBundle
from core.events import EventBase, incident_stream, make_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models import (
    Approval,
    Attribution,
    BlastRadius,
    Closure,
    HistoryEntry,
    Incident,
    IncidentDetail,
    NeedsReview,
    Plan,
    PlanAction,
    Severity,
    SliResult,
    Verification,
)
from core.models.errors import (
    ApprovalRequired,
    ControllerConflict,
    IdempotencyKeyReused,
    InvalidTransition,
    KillSwitchActive,
    NotFound,
    RecentHumanChange,
    ValidationFailed,
    VerificationRequired,
)
from core.models.telemetry import ChangeEvent
from core.pipeline import Ports
from core.plan.ladder import build_plan
from core.safety import (
    SafetyChain,
    SafetyContext,
    effective_autonomy,
    ensure_store_reachable,
    read_with_cache,
)
from core.safety.guards.helpers import canonical_args_hash
from core.verify import count_identical_plans, escalate_on_loop_limit, evaluate_verification

from .projections_remediation import register_track3_reducers, sync_views_for_events
from .validate import (
    check_idempotency,
    require_non_empty,
    resolve_incident_row,
    resolve_plan_row,
    store_lock,
)

register_track3_reducers()

TOTAL_30D_BUDGET_DEFAULT = 259_200.0


def _row_to_incident(row: dict[str, Any]) -> Incident:
    """Project an incidents_view row (which includes extra view columns) to Incident."""
    data = {k: v for k, v in row.items() if k in Incident.model_fields}
    data.setdefault("summary", f"{data.get('service') or 'service'} incident")
    data.setdefault("severity_reason", "burn rate threshold")
    data.setdefault("pipeline_status", "complete")
    data.setdefault("decision_status", "awaiting_approval")
    return Incident.model_validate(data)


class IncidentCommandHandler:
    """Pure domain command/query handler implementing the IncidentCommand port."""

    def __init__(self, ports: Ports, config: ConfigBundle) -> None:
        self.ports = ports
        self.config = config

    @property
    def store(self) -> Any:
        return self.ports.audit_store

    def _now(self) -> datetime:
        return self.ports.clock.now() if self.ports.clock else datetime.now(UTC)

    def _append_and_project(
        self,
        stream_id: str,
        events: list[EventBase],
        outbox_rows: list[dict[str, Any]] | None = None,
    ) -> list[int]:
        expected = self.store.last_seq(stream_id)
        try:
            ids = self.store.append(stream_id, events, expected_seq=expected, outbox_rows=outbox_rows)
        except RuntimeError as exc:
            if type(exc).__name__ == "ConcurrencyError":
                if stream_id.startswith("incident:"):
                    iid = stream_id.split(":", 1)[1]
                    cur = resolve_incident_row(self.store, iid)["status"]
                    raise InvalidTransition(cur, "concurrent_write") from exc
                raise InvalidTransition("UNKNOWN", "concurrent_write") from exc
            raise
        sync_views_for_events(self.store, events, last_seq=expected + len(events))
        return ids

    @staticmethod
    def _find_action_in_plan(
        store: Any, incident_id: str, plan_id: str, parsed_plan: Plan | None, action_id: str
    ) -> tuple[Plan, PlanAction]:
        plan = parsed_plan
        if plan is None or plan.id != plan_id:
            pr = resolve_plan_row(store, incident_id, plan_id)
            plan = Plan(
                id=pr["id"],
                incident_id=incident_id,
                actions=[PlanAction.model_validate(a) for a in pr["actions"]],
                approval_state=pr["approval_state"],
                edited_from=pr.get("edited_from"),
            )
        act = next((a for a in plan.actions if a.id == action_id), None)
        if act is None:
            raise NotFound(
                f"action '{action_id}' was not found in plan '{plan_id}'", kind="action", id=action_id
            )
        return plan, act

    def _incident_events(self, incident_id: str) -> list[EventBase]:
        return list(self.store.read(incident_stream(incident_id)))

    def _load_autonomy_state(self) -> dict[str, Any]:
        ks = self.store.platform_state_get("kill_switch") or {"on": False}
        auto = self.store.platform_state_get("autonomy") or {
            "default": self.config.agent.autonomy.default,
            "per_incident": {},
        }
        return {
            "default": auto.get("default", self.config.agent.autonomy.default),
            "per_incident": dict(auto.get("per_incident") or {}),
            "kill_switch": bool(ks.get("on")),
        }

    def _effective_level(self, incident_id: str) -> tuple[str, bool]:
        st = self._load_autonomy_state()
        ks = bool(st["kill_switch"])
        eff = effective_autonomy(
            self.config,
            kill_switch=ks,
            default_level=st["default"],
            incident_level=st["per_incident"].get(incident_id),
        )
        return eff, ks

    def _extract_from_events(
        self, incident_id: str, events: list[EventBase], row: dict[str, Any]
    ) -> dict[str, Any]:
        """Reconstruct incident detail artifacts purely from the event stream."""
        sli: SliResult | None = None
        attribution: Attribution | None = None
        needs_review: NeedsReview | None = None
        blast: BlastRadius | None = None
        severity: Severity | None = None
        plan: Plan | None = None
        approvals: list[Approval] = []
        verification: Verification | None = None
        closure: Closure | None = None
        scenario_ctx: dict[str, Any] = {}
        change_events: list[ChangeEvent] = []
        verification_recorded = False
        user_visible_errors: float | None = None

        for ev in events:
            t = ev.type  # type: ignore[attr-defined]
            p = ev.payload
            if t == "incident_detected":
                if p.get("scenario_context"):
                    scenario_ctx = dict(p["scenario_context"])
                if p.get("change_events"):
                    change_events = [ChangeEvent.model_validate(c) for c in p["change_events"]]
            elif t == "indicator_computed":
                if p.get("sli"):
                    sli = SliResult.model_validate(p["sli"])
                    user_visible_errors = float(sli.total - sli.good)
            elif t == "cause_attributed" or t == "attribution_confirmed" or t == "attribution_corrected":
                if p.get("attribution"):
                    attribution = Attribution.model_validate(p["attribution"])
                if p.get("blast_radius"):
                    blast = BlastRadius.model_validate(p["blast_radius"])
                    user_visible_errors = float(blast.user_visible_requests)
            elif t == "cause_declined" or t == "review_requested":
                if p.get("needs_review"):
                    needs_review = NeedsReview.model_validate(p["needs_review"])
                elif p.get("note"):
                    needs_review = NeedsReview(question=str(p["note"]), missing=list(p.get("missing") or []))
            elif t == "severity_changed":
                severity = Severity(
                    level=p.get("after", row.get("severity", "UNATTRIBUTED")),
                    reason=p.get("note") or row.get("severity_reason", ""),
                    threshold=p.get("threshold"),
                )
            elif t == "plan_proposed" or t == "plan_edited":
                if p.get("plan"):
                    plan = Plan.model_validate(p["plan"])
            elif t == "approval_granted":
                approvals.append(
                    Approval(
                        plan_id=p["plan_id"],
                        action_id=p.get("action_id"),
                        decision="approve",
                        approver=ev.actor,
                        role=ev.role,
                        args_hash=p.get("args_hash"),
                        rationale=p.get("note") or "",
                        ts=ev.ts,
                    )
                )
                if plan and p.get("plan_id") == plan.id:
                    plan = plan.model_copy(update={"approval_state": "approved"})
            elif t == "approval_rejected":
                if plan and p.get("plan_id") == plan.id:
                    plan = plan.model_copy(update={"approval_state": "rejected"})
            elif t == "approval_timed_out":
                if plan and p.get("plan_id") == plan.id:
                    plan = plan.model_copy(update={"approval_state": "escalated"})
            elif t == "recovery_verified":
                if p.get("verification"):
                    verification = Verification.model_validate(p["verification"])
                verification_recorded = bool(
                    verification is None or (verification.cause_removed and verification.symptom_resolved)
                )
            elif t == "verification_failed":
                if p.get("verification"):
                    verification = Verification.model_validate(p["verification"])
                verification_recorded = False
            elif t == "incident_reopened":
                verification_recorded = False
            elif t == "incident_resolved":
                closure = Closure(
                    recovery=p.get("recovery", "recovered"),
                    budget_consumed=float(p.get("budget_consumed", 0.0)),
                    budget_consumed_pct=float(p.get("budget_consumed_pct", 0.0)),
                    closer=ev.actor,
                    rationale=p.get("note") or "",
                )

        if not change_events and row.get("run_id"):
            raw_changes = self.store.query_observations(row["run_id"], "change")
            for c in raw_changes:
                payload = c.get("payload") or c
                change_events.append(ChangeEvent.model_validate(payload))

        if attribution is None and row.get("attributed_cause"):
            attribution = Attribution.model_validate(row["attributed_cause"])
        if blast is None and row.get("blast_radius"):
            blast = BlastRadius.model_validate(row["blast_radius"])
        if severity is None:
            severity = Severity(level=row["severity"], reason=row["severity_reason"])
        if plan is None:
            plan_rows = [pr for pr in self.store.projection("plans") if pr.get("incident_id") == incident_id]
            if plan_rows:
                pr = sorted(plan_rows, key=lambda x: str(x.get("updated_at", "")))[-1]
                plan = Plan(
                    id=pr["id"],
                    incident_id=incident_id,
                    actions=[PlanAction.model_validate(a) for a in pr["actions"]],
                    approval_state=pr["approval_state"],
                    edited_from=pr.get("edited_from"),
                )
        return {
            "sli": sli,
            "attribution": attribution,
            "needs_review": needs_review,
            "blast": blast,
            "severity": severity,
            "plan": plan,
            "approvals": approvals,
            "verification": verification,
            "verification_recorded": verification_recorded,
            "closure": closure,
            "scenario_context": scenario_ctx,
            "change_events": change_events,
            "user_visible_errors": user_visible_errors,
        }

    # ---- Queries ---------------------------------------------------------------------------------
    def list_incidents(
        self,
        *,
        severity: str | None = None,
        status: str | None = None,
        service: str | None = None,
    ) -> list[Incident]:
        def _load() -> list[Incident]:
            rows = self.store.projection("incidents")
            out: list[Incident] = []
            for r in rows:
                if severity and r.get("severity") != severity:
                    continue
                if status and r.get("status") != status:
                    continue
                if service and r.get("service") != service:
                    continue
                out.append(_row_to_incident(r))
            return out

        return read_with_cache(
            self.store,
            self._now(),
            f"list_incidents:{severity}:{status}:{service}",
            _load,
        )

    def get_incident_detail(self, incident_id: str) -> IncidentDetail:
        def _load() -> IncidentDetail:
            row = resolve_incident_row(self.store, incident_id)
            events = self._incident_events(incident_id)
            parsed = self._extract_from_events(incident_id, events, row)
            eff_level, _ = self._effective_level(incident_id)
            inc_data = dict(row)
            if inc_data.get("status") != "RESOLVED":
                inc_data["autonomy_level"] = eff_level
            history = [
                HistoryEntry(
                    seq=i,
                    type=ev.type,  # type: ignore[attr-defined]
                    actor=ev.actor,
                    role=ev.role,
                    decision_source=ev.decision_source,
                    ts=ev.ts,
                    note=ev.payload.get("note"),
                    payload=ev.payload,
                )
                for i, ev in enumerate(events, start=1)
            ]
            return IncidentDetail(
                incident=_row_to_incident(inc_data),
                indicator=parsed["sli"],
                attribution=parsed["attribution"],
                needs_review=parsed["needs_review"],
                blast_radius=parsed["blast"],
                severity=parsed["severity"],
                plan=parsed["plan"],
                history=history,
            )

        return read_with_cache(self.store, self._now(), f"incident_detail:{incident_id}", _load)

    def get_history(self, entity_id: str) -> list[HistoryEntry]:
        def _load() -> list[HistoryEntry]:
            if entity_id.startswith("INC-"):
                resolve_incident_row(self.store, entity_id)
                events = self._incident_events(entity_id)
            elif entity_id.startswith("PLAN-"):
                plan_rows = [p for p in self.store.projection("plans") if p.get("id") == entity_id]
                if not plan_rows:
                    raise NotFound(f"plan '{entity_id}' was not found", kind="plan", id=entity_id)
                iid = plan_rows[0]["incident_id"]
                events = [
                    e
                    for e in self._incident_events(iid)
                    if e.payload.get("plan_id") == entity_id
                    or (e.payload.get("plan") or {}).get("id") == entity_id
                ]
            elif entity_id.startswith("ACT-"):
                act_rows = [a for a in self.store.projection("actions") if a.get("id") == entity_id]
                if not act_rows:
                    raise NotFound(f"action '{entity_id}' was not found", kind="action", id=entity_id)
                iid = act_rows[0]["incident_id"]
                events = [e for e in self._incident_events(iid) if e.payload.get("action_id") == entity_id]
            else:
                raise NotFound(f"entity '{entity_id}' was not found", kind="entity", id=entity_id)

            return [
                HistoryEntry(
                    seq=i,
                    type=ev.type,  # type: ignore[attr-defined]
                    actor=ev.actor,
                    role=ev.role,
                    decision_source=ev.decision_source,
                    ts=ev.ts,
                    note=ev.payload.get("note"),
                    payload=ev.payload,
                )
                for i, ev in enumerate(events, start=1)
            ]

        return read_with_cache(self.store, self._now(), f"history:{entity_id}", _load)

    # ---- Incident mutations ----------------------------------------------------------------------
    def patch_incident(
        self,
        incident_id: str,
        *,
        severity: str | None = None,
        status: str | None = None,
        reason: str,
        actor: str,
        role: str,
    ) -> Incident:
        ensure_store_reachable(self.store, self._now())
        reason = require_non_empty(reason, "reason")
        if severity is None and status is None:
            raise ValidationFailed("provide severity or status to patch", field="severity")
        row = resolve_incident_row(self.store, incident_id)
        events = self._incident_events(incident_id)
        parsed = self._extract_from_events(incident_id, events, row)
        now = self._now()
        stream = incident_stream(incident_id)
        to_append: list[EventBase] = []

        if severity is not None:
            before_sev = row["severity"]
            to_append.append(
                make_event(
                    "severity_changed",
                    stream,
                    {
                        "run_id": row.get("run_id"),
                        "incident_id": incident_id,
                        "before": before_sev,
                        "after": severity,
                        "note": reason,
                        "config_snapshot_id": self.config.snapshot_id,
                    },
                    actor=actor,
                    role=role,
                    decision_source="human_confirmed",
                    config_snapshot_id=self.config.snapshot_id,
                    ts=now,
                )
            )
            attr: Attribution | None = parsed["attribution"]
            mech = attr.mechanism if attr else "unknown"
            okind = attr.object_kind if attr else "Service"
            field_name = attr.fields[0].field if attr and attr.fields else "severity"
            corr_id = f"COR-{canonical_args_hash(incident_id, 'severity', {'s': severity, 'ts': now.isoformat()})[:8].upper()}"
            to_append.append(
                make_event(
                    "correction_recorded",
                    stream,
                    {
                        "run_id": row.get("run_id"),
                        "incident_id": incident_id,
                        "correction_id": corr_id,
                        "kind": "severity_change",
                        "pattern_key": f"{mech}:{okind}:{field_name}",
                        "before": {"severity": before_sev},
                        "after": {"severity": severity},
                        "note": reason,
                        "config_snapshot_id": self.config.snapshot_id,
                    },
                    actor=actor,
                    role=role,
                    decision_source="human_confirmed",
                    config_snapshot_id=self.config.snapshot_id,
                    ts=now,
                )
            )

        if status == "NEEDS_REVIEW":
            cur_state = State(row["status"])
            cmd = Command.REJECT if cur_state == State.AWAITING_APPROVAL else Command.DECLINE
            _, tr_evs = transition(
                cur_state,
                cmd,
                TransitionContext(
                    incident_id=incident_id,
                    run_id=row.get("run_id"),
                    actor=actor,
                    role=role,
                    decision_source="human_confirmed",
                    config_snapshot_id=self.config.snapshot_id,
                    reason=reason,
                ),
            )
            to_append.extend(tr_evs)
            to_append.append(
                make_event(
                    "review_requested",
                    stream,
                    {
                        "run_id": row.get("run_id"),
                        "incident_id": incident_id,
                        "note": reason,
                        "config_snapshot_id": self.config.snapshot_id,
                    },
                    actor=actor,
                    role=role,
                    decision_source="human_confirmed",
                    config_snapshot_id=self.config.snapshot_id,
                    ts=now,
                )
            )

        self._append_and_project(stream, to_append)
        return _row_to_incident(resolve_incident_row(self.store, incident_id))

    def create_plan(
        self,
        incident_id: str,
        *,
        actions: list[str] | None = None,
        rationale: str = "",
        actor: str = "system",
        role: str = "system",
        demo_override: bool = False,
        **kw: Any,
    ) -> dict[str, Any]:
        ensure_store_reachable(self.store, self._now())
        row = resolve_incident_row(self.store, incident_id)
        cur_state = State(row["status"])
        if cur_state not in (
            State.ATTRIBUTED,
            State.PLANNING,
            State.ESCALATED,
            State.VERIFYING,
            State.AWAITING_APPROVAL,
        ):
            raise InvalidTransition(cur_state.value, "plan")

        events = self._incident_events(incident_id)
        parsed = self._extract_from_events(incident_id, events, row)
        now = self._now()
        eff_level, ks = self._effective_level(incident_id)

        remediation_adapter = kw.get("remediation_adapter") or self.config.adapters.remediation
        plan = build_plan(
            incident_id=incident_id,
            config=self.config,
            attribution=parsed["attribution"],
            blast_radius=parsed["blast"],
            change_events=parsed["change_events"],
            scenario_context=parsed["scenario_context"],
            remediation_adapter=remediation_adapter,
            requested_actions=actions,
            mode=kw.get("mode"),
        )
        demo_flag = bool(demo_override or parsed["scenario_context"].get("demo_override"))
        chain = SafetyChain(self.config)
        sctx = SafetyContext(
            incident_id=incident_id,
            config=self.config,
            now=now,
            effective_autonomy=eff_level,
            kill_switch=ks,
            attribution=parsed["attribution"],
            change_events=parsed["change_events"],
            scenario_context=parsed["scenario_context"],
            approvals=parsed["approvals"],
            blast_services_count=len(parsed["blast"].services)
            if parsed["blast"] and parsed["blast"].services
            else 1,
            is_explicit_oob=bool(actions and "roll_back" in actions),
            demo_override=demo_flag,
            remediation_adapter=remediation_adapter,
        )
        evaluated, outcomes = chain.evaluate_plan(plan, sctx, audit_store=self.store)

        stream = incident_stream(incident_id)
        if (
            actions is None
            and cur_state in (State.PLANNING, State.VERIFYING, State.AWAITING_APPROVAL)
            and count_identical_plans(events, evaluated) >= self.config.agent.budgets.max_identical_plans
        ):
            loop_reason = (
                f"max_identical_plans ({self.config.agent.budgets.max_identical_plans}) reached; "
                "escalating instead of repeating identical plan"
            )
            new_st, esc_evs = escalate_on_loop_limit(
                incident_id=incident_id,
                run_id=row.get("run_id"),
                current_state=cur_state,
                config=self.config,
                now=now,
                reason=loop_reason,
            )
            self._append_and_project(stream, esc_evs)
            return evaluated.model_copy(update={"approval_state": "escalated"}).model_dump(mode="json")

        to_append: list[EventBase] = []
        dec_src = "human_confirmed" if actor != "system" and role != "system" else "rule_decided"

        if cur_state == State.ATTRIBUTED:
            cur_state, tr1 = transition(
                cur_state,
                Command.PLAN,
                TransitionContext(
                    incident_id=incident_id,
                    run_id=row.get("run_id"),
                    actor=actor,
                    role=role,
                    decision_source=dec_src,
                    config_snapshot_id=self.config.snapshot_id,
                    reason=rationale or "plan built from recovery ladder",
                ),
            )
            to_append.extend(tr1)

        to_append.append(
            make_event(
                "plan_proposed",
                stream,
                {
                    "run_id": row.get("run_id"),
                    "incident_id": incident_id,
                    "plan_id": evaluated.id,
                    "plan": evaluated.model_dump(mode="json"),
                    "note": rationale or f"proposed {len(evaluated.actions)} ladder steps",
                    "config_snapshot_id": self.config.snapshot_id,
                },
                actor=actor,
                role=role,
                decision_source=dec_src,
                config_snapshot_id=self.config.snapshot_id,
                ts=now,
            )
        )

        for out in outcomes:
            if out.refused_by is not None:
                to_append.append(
                    make_event(
                        "action_refused",
                        stream,
                        {
                            "run_id": row.get("run_id"),
                            "incident_id": incident_id,
                            "plan_id": evaluated.id,
                            "action_id": out.action.id,
                            "guard": out.refused_by.guard,
                            "error_code": out.refused_by.error_code,
                            "reason": out.refused_by.reason,
                            "details": out.refused_by.details,
                            "note": out.refused_by.reason,
                            "config_snapshot_id": self.config.snapshot_id,
                        },
                        actor="safety-chain",
                        role="system",
                        decision_source="system_refused",
                        config_snapshot_id=self.config.snapshot_id,
                        ts=now,
                    )
                )

        runnable = [a for a in evaluated.actions if a.action != "escalate"]
        needs_app = [a for a in runnable if a.requires_approval]
        auto_ok = [
            a
            for a in runnable
            if not a.requires_approval and not any(v.verdict == "REFUSE" for v in a.guard_verdicts)
        ]
        refused = [a for a in runnable if any(v.verdict == "REFUSE" for v in a.guard_verdicts)]

        if cur_state == State.PLANNING:
            if needs_app and not auto_ok:
                first_req = needs_app[0]
                app_v = next(
                    (v for v in reversed(first_req.guard_verdicts) if v.verdict == "REQUIRE_APPROVAL"), None
                )
                details = app_v.details if app_v else {}
                to_append.append(
                    make_event(
                        "approval_requested",
                        stream,
                        {
                            "run_id": row.get("run_id"),
                            "incident_id": incident_id,
                            "plan_id": evaluated.id,
                            "action_id": first_req.id,
                            "approver_role": details.get("approver_role", "platform-engineer"),
                            "args_hash": canonical_args_hash(
                                first_req.action, first_req.target, first_req.args
                            ),
                            "timeout_at": details.get("timeout_at"),
                            "note": app_v.reason if app_v else "approval required",
                            "config_snapshot_id": self.config.snapshot_id,
                        },
                        actor="safety-chain",
                        role="system",
                        decision_source="rule_decided",
                        config_snapshot_id=self.config.snapshot_id,
                        ts=now,
                    )
                )
                _, tr2 = transition(
                    cur_state,
                    Command.NEEDS_APPROVAL,
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=row.get("run_id"),
                        actor="safety-chain",
                        role="system",
                        decision_source="rule_decided",
                        config_snapshot_id=self.config.snapshot_id,
                        reason=app_v.reason if app_v else "approval required",
                    ),
                )
                to_append.extend(tr2)
            elif auto_ok:
                _, tr2 = transition(
                    cur_state,
                    Command.AUTO_ALLOWED,
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=row.get("run_id"),
                        actor="safety-chain",
                        role="system",
                        decision_source="rule_decided",
                        config_snapshot_id=self.config.snapshot_id,
                        reason="safety chain allowed automatic execution",
                    ),
                )
                to_append.extend(tr2)
            elif refused:
                _, tr2 = transition(
                    cur_state,
                    Command.REFUSE,
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=row.get("run_id"),
                        actor="safety-chain",
                        role="system",
                        decision_source="system_refused",
                        config_snapshot_id=self.config.snapshot_id,
                        reason=refused[0].guard_verdicts[-1].reason,
                    ),
                )
                to_append.extend(tr2)

        self._append_and_project(stream, to_append)
        return evaluated.model_dump(mode="json")

    def approve(
        self,
        incident_id: str,
        plan_id: str,
        decision: str,
        *,
        action_id: str | None = None,
        edited_args: dict[str, Any] | None = None,
        rationale: str = "",
        actor: str = "platform-demo",
        role: str = "platform-engineer",
        **kw: Any,
    ) -> dict[str, Any]:
        ensure_store_reachable(self.store, self._now())
        rationale = require_non_empty(rationale, "rationale")
        row = resolve_incident_row(self.store, incident_id)
        resolve_plan_row(self.store, incident_id, plan_id)
        events = self._incident_events(incident_id)
        parsed = self._extract_from_events(incident_id, events, row)
        plan: Plan | None = parsed["plan"]
        if plan is None or plan.id != plan_id:
            # Fall back to projection if events belonged to an earlier edit
            pr = resolve_plan_row(self.store, incident_id, plan_id)
            plan = Plan(
                id=pr["id"],
                incident_id=incident_id,
                actions=[PlanAction.model_validate(a) for a in pr["actions"]],
                approval_state=pr["approval_state"],
                edited_from=pr.get("edited_from"),
            )

        cur_state = State(row["status"])
        if cur_state not in (State.AWAITING_APPROVAL, State.PLANNING):
            raise InvalidTransition(cur_state.value, decision)

        now = self._now()
        stream = incident_stream(incident_id)
        to_append: list[EventBase] = []

        target_action = (
            next((a for a in plan.actions if a.id == action_id), None)
            if action_id
            else next((a for a in plan.actions if a.requires_approval), plan.actions[0])
        )
        if target_action is None:
            raise NotFound(
                f"action '{action_id}' was not found in plan '{plan_id}'", kind="action", id=action_id
            )

        if decision == "reject":
            to_append.append(
                make_event(
                    "approval_rejected",
                    stream,
                    {
                        "run_id": row.get("run_id"),
                        "incident_id": incident_id,
                        "plan_id": plan_id,
                        "action_id": target_action.id,
                        "note": rationale,
                        "config_snapshot_id": self.config.snapshot_id,
                    },
                    actor=actor,
                    role=role,
                    decision_source="human_confirmed",
                    config_snapshot_id=self.config.snapshot_id,
                    ts=now,
                )
            )
            if cur_state == State.AWAITING_APPROVAL:
                new_state, tr_evs = transition(
                    cur_state,
                    Command.REJECT,
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=row.get("run_id"),
                        actor=actor,
                        role=role,
                        decision_source="human_confirmed",
                        config_snapshot_id=self.config.snapshot_id,
                        reason=rationale,
                    ),
                )
            else:
                new_state, tr_evs = transition(
                    cur_state,
                    Command.REFUSE,
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=row.get("run_id"),
                        actor=actor,
                        role=role,
                        decision_source="human_confirmed",
                        config_snapshot_id=self.config.snapshot_id,
                        reason=rationale,
                    ),
                )
            to_append.extend(tr_evs)
            self._append_and_project(stream, to_append)
            return {
                "incident_id": incident_id,
                "plan_id": plan_id,
                "action_id": target_action.id,
                "approval_state": "rejected",
                "status": new_state.value,
            }

        if decision == "escalate":
            cmd = Command.ESCALATE if cur_state == State.AWAITING_APPROVAL else Command.REFUSE
            new_state, tr_evs = transition(
                cur_state,
                cmd,
                TransitionContext(
                    incident_id=incident_id,
                    run_id=row.get("run_id"),
                    actor=actor,
                    role=role,
                    decision_source="human_confirmed",
                    config_snapshot_id=self.config.snapshot_id,
                    reason=rationale,
                ),
            )
            to_append.extend(tr_evs)
            self._append_and_project(stream, to_append)
            return {
                "incident_id": incident_id,
                "plan_id": plan_id,
                "action_id": target_action.id,
                "approval_state": "escalated",
                "status": new_state.value,
            }

        # decision == "approve"
        if edited_args is not None:
            before_args = dict(target_action.args)
            after_args = {**before_args, **edited_args}
            updated_action = target_action.model_copy(update={"args": after_args})
            new_actions = [updated_action if a.id == target_action.id else a for a in plan.actions]
            edited_plan = plan.model_copy(update={"actions": new_actions, "edited_from": plan.id})
            eff_level, ks = self._effective_level(incident_id)
            chain = SafetyChain(self.config)
            sctx = SafetyContext(
                incident_id=incident_id,
                config=self.config,
                now=now,
                effective_autonomy=eff_level,
                kill_switch=ks,
                attribution=parsed["attribution"],
                change_events=parsed["change_events"],
                scenario_context=parsed["scenario_context"],
                approvals=parsed["approvals"],
                blast_services_count=len(parsed["blast"].services)
                if parsed["blast"] and parsed["blast"].services
                else 1,
                remediation_adapter=self.config.adapters.remediation,
            )
            edited_plan, _ = chain.evaluate_plan(edited_plan, sctx, audit_store=self.store)
            target_action = next(a for a in edited_plan.actions if a.id == target_action.id)
            plan = edited_plan

            to_append.append(
                make_event(
                    "plan_edited",
                    stream,
                    {
                        "run_id": row.get("run_id"),
                        "incident_id": incident_id,
                        "plan_id": plan.id,
                        "action_id": target_action.id,
                        "edited_from": plan.edited_from,
                        "before": before_args,
                        "after": after_args,
                        "plan": plan.model_dump(mode="json"),
                        "note": rationale,
                        "config_snapshot_id": self.config.snapshot_id,
                    },
                    actor=actor,
                    role=role,
                    decision_source="human_confirmed",
                    config_snapshot_id=self.config.snapshot_id,
                    ts=now,
                )
            )
            attr: Attribution | None = parsed["attribution"]
            mech = attr.mechanism if attr else "unknown"
            okind = attr.object_kind if attr else "Service"
            field_name = attr.fields[0].field if attr and attr.fields else "args"
            corr_id = f"COR-{canonical_args_hash(plan.id, target_action.id, after_args)[:8].upper()}"
            to_append.append(
                make_event(
                    "correction_recorded",
                    stream,
                    {
                        "run_id": row.get("run_id"),
                        "incident_id": incident_id,
                        "correction_id": corr_id,
                        "kind": "plan_edit",
                        "pattern_key": f"{mech}:{okind}:{field_name}",
                        "before": before_args,
                        "after": after_args,
                        "note": rationale,
                        "config_snapshot_id": self.config.snapshot_id,
                    },
                    actor=actor,
                    role=role,
                    decision_source="human_confirmed",
                    config_snapshot_id=self.config.snapshot_id,
                    ts=now,
                )
            )

        args_hash = canonical_args_hash(target_action.action, target_action.target, target_action.args)
        approval_rec = Approval(
            plan_id=plan.id,
            action_id=target_action.id,
            decision="approve",
            approver=actor,
            role=role,
            args_hash=args_hash,
            edited_args=edited_args,
            rationale=rationale,
            ts=now,
        )

        # Re-check safety chain with this approval granted (kill switch or controller conflict still blocks!)
        eff_level, ks = self._effective_level(incident_id)
        chain = SafetyChain(self.config)
        res = chain.evaluate_action(
            target_action,
            SafetyContext(
                incident_id=incident_id,
                config=self.config,
                now=now,
                effective_autonomy=eff_level,
                kill_switch=ks,
                attribution=parsed["attribution"],
                change_events=parsed["change_events"],
                scenario_context=parsed["scenario_context"],
                approvals=[*parsed["approvals"], approval_rec],
                blast_services_count=len(parsed["blast"].services)
                if parsed["blast"] and parsed["blast"].services
                else 1,
                is_explicit_oob=target_action.action == "roll_back",
                demo_override=bool(kw.get("demo_override", False)),
                remediation_adapter=self.config.adapters.remediation,
            ),
            audit_store=self.store,
        )
        if res.refused_by is not None:
            ref = res.refused_by
            to_append.append(
                make_event(
                    "action_refused",
                    stream,
                    {
                        "run_id": row.get("run_id"),
                        "incident_id": incident_id,
                        "plan_id": plan.id,
                        "action_id": target_action.id,
                        "guard": ref.guard,
                        "error_code": ref.error_code,
                        "reason": ref.reason,
                        "details": ref.details,
                        "note": ref.reason,
                        "config_snapshot_id": self.config.snapshot_id,
                    },
                    actor="safety-chain",
                    role="system",
                    decision_source="system_refused",
                    config_snapshot_id=self.config.snapshot_id,
                    ts=now,
                )
            )
            self._append_and_project(stream, to_append)
            self._raise_guard_refusal(ref, cur_state.value)

        to_append.append(
            make_event(
                "approval_granted",
                stream,
                {
                    "run_id": row.get("run_id"),
                    "incident_id": incident_id,
                    "plan_id": plan.id,
                    "action_id": target_action.id,
                    "args_hash": args_hash,
                    "note": rationale,
                    "config_snapshot_id": self.config.snapshot_id,
                },
                actor=actor,
                role=role,
                decision_source="human_confirmed",
                config_snapshot_id=self.config.snapshot_id,
                ts=now,
            )
        )
        cmd = Command.APPROVE if cur_state == State.AWAITING_APPROVAL else Command.AUTO_ALLOWED
        new_state, tr_evs = transition(
            cur_state,
            cmd,
            TransitionContext(
                incident_id=incident_id,
                run_id=row.get("run_id"),
                actor=actor,
                role=role,
                decision_source="human_confirmed",
                config_snapshot_id=self.config.snapshot_id,
                reason=rationale,
                verification_recorded=True,
            ),
        )
        to_append.extend(tr_evs)
        self._append_and_project(stream, to_append)
        return {
            "incident_id": incident_id,
            "plan_id": plan.id,
            "action_id": target_action.id,
            "approval_state": "approved",
            "args_hash": args_hash,
            "edited_from": plan.edited_from,
            "status": new_state.value,
            "plan": plan.model_dump(mode="json"),
        }

    def _raise_guard_refusal(self, verdict: Any, state_str: str) -> None:
        code = verdict.error_code
        d = dict(verdict.details or {})
        if code == "KILL_SWITCH_ACTIVE":
            raise KillSwitchActive(verdict.reason, **d)
        if code == "RECENT_HUMAN_CHANGE":
            raise RecentHumanChange(
                verdict.reason,
                principal=d.get("principal"),
                changed_at_bst=d.get("changed_at_bst"),
                age_minutes=d.get("age_minutes"),
                state_left_in=state_str,
                offer="review",
            )
        if code == "CONTROLLER_CONFLICT":
            raise ControllerConflict(verdict.reason, **d)
        raise ApprovalRequired(verdict.reason, state_retained=state_str, **d)

    # ---- Autonomy & Kill switch ------------------------------------------------------------------
    def get_autonomy(self) -> dict[str, Any]:
        return read_with_cache(self.store, self._now(), "autonomy", self._load_autonomy_state)

    def set_autonomy(
        self,
        level: str,
        incident_id: str | None = None,
        *,
        rationale: str = "",
        actor: str = "sre-demo",
        role: str = "sre-oncall",
        **kw: Any,
    ) -> dict[str, Any]:
        ensure_store_reachable(self.store, self._now())
        if incident_id:
            resolve_incident_row(self.store, incident_id)
        st = self._load_autonomy_state()
        now = self._now()
        if incident_id:
            before = st["per_incident"].get(incident_id, st["default"])
            st["per_incident"][incident_id] = level
            stream = incident_stream(incident_id)
        else:
            before = st["default"]
            st["default"] = level
            stream = "platform"

        self.store.platform_state_set(
            "autonomy", {"default": st["default"], "per_incident": st["per_incident"]}
        )
        ev = make_event(
            "autonomy_changed",
            stream,
            {
                "run_id": None,
                "incident_id": incident_id,
                "before": before,
                "after": level,
                "note": rationale or f"autonomy {before} -> {level}",
                "config_snapshot_id": self.config.snapshot_id,
            },
            actor=actor,
            role=role,
            decision_source="human_confirmed",
            config_snapshot_id=self.config.snapshot_id,
            ts=now,
        )
        self._append_and_project(stream, [ev])
        return st

    def kill_switch(
        self,
        on: bool,
        rationale: str,
        *,
        actor: str = "sre-demo",
        role: str = "sre-oncall",
        **kw: Any,
    ) -> dict[str, Any]:
        ensure_store_reachable(self.store, self._now())
        rationale = require_non_empty(rationale, "rationale")
        now = self._now()
        prev = self.store.platform_state_get("kill_switch") or {"on": False}
        self.store.platform_state_set(
            "kill_switch",
            {"on": on, "rationale": rationale, "actor": actor, "role": role, "ts": now.isoformat()},
        )
        ev = make_event(
            "kill_switch_toggled",
            "platform",
            {
                "run_id": None,
                "on": on,
                "before": bool(prev.get("on")),
                "after": on,
                "note": rationale,
                "config_snapshot_id": self.config.snapshot_id,
            },
            actor=actor,
            role=role,
            decision_source="human_confirmed",
            config_snapshot_id=self.config.snapshot_id,
            ts=now,
        )
        self._append_and_project("platform", [ev])
        return {
            "on": on,
            "rationale": rationale,
            "actor": actor,
            "role": role,
            "effective_level": "L0" if on else self._load_autonomy_state()["default"],
        }

    # ---- Prompt 2 methods (implemented cleanly alongside Prompt 1) -------------------------------
    def run_scenario(self, scenario_id: str, reading: str, variant: str | None = None) -> dict[str, Any]:
        raise ValidationFailed("scenario replay is owned by Track 4", field="scenario_id")

    def confirm_attribution(self, incident_id: str, decision: str, **kw: Any) -> dict[str, Any]:
        raise ValidationFailed("attribution confirmation is owned by Track 2", field="decision")

    def execute_action(
        self,
        incident_id: str,
        plan_id: str,
        action_id: str,
        *,
        action: str | None = None,
        target: str | None = None,
        actor: str = "sre-demo",
        role: str = "sre-oncall",
        idempotency_key: str = "",
        dry_run: bool = False,
        demo_override: bool = False,
        **kw: Any,
    ) -> dict[str, Any]:
        """§12 validation order: presence -> resolve -> idempotency (before state!) -> safety -> state + outbox."""
        ensure_store_reachable(self.store, self._now())
        idempotency_key = require_non_empty(idempotency_key, "idempotency_key")
        plan_id = require_non_empty(plan_id, "plan_id")
        action_id = require_non_empty(action_id, "action_id")

        row = resolve_incident_row(self.store, incident_id)
        resolve_plan_row(self.store, incident_id, plan_id)
        events = self._incident_events(incident_id)
        parsed = self._extract_from_events(incident_id, events, row)
        plan, target_action = self._find_action_in_plan(
            self.store, incident_id, plan_id, parsed["plan"], action_id
        )

        req_body = {
            "incident_id": incident_id,
            "plan_id": plan.id,
            "action_id": target_action.id,
            "action": action or target_action.action,
            "target": target or target_action.target,
            "actor": actor,
        }
        now = self._now()
        stream = incident_stream(incident_id)

        # Step 3: Idempotency BEFORE field-match validation, safety guards & state preconditions (replay returns 200 even after RESOLVED).
        seen, stored_resp, req_hash = check_idempotency(self.store, idempotency_key, req_body)
        if seen and stored_resp is not None:
            replay_ev = make_event(
                "action_replayed",
                stream,
                {
                    "run_id": row.get("run_id"),
                    "incident_id": incident_id,
                    "plan_id": plan.id,
                    "action_id": target_action.id,
                    "idempotency_key": idempotency_key,
                    "note": f"replayed idempotent key {idempotency_key}",
                    "config_snapshot_id": self.config.snapshot_id,
                },
                actor=actor,
                role=role,
                decision_source="rule_decided",
                config_snapshot_id=self.config.snapshot_id,
                ts=now,
            )
            self._append_and_project(stream, [replay_ev])
            return {**stored_resp, "replayed": True}

        if action and action != target_action.action:
            raise ValidationFailed(
                f"action '{action}' does not match plan action '{target_action.action}'",
                field="action",
            )
        if target and target != target_action.target:
            raise ValidationFailed(
                f"target '{target}' does not match plan action target '{target_action.target}'",
                field="target",
            )

        # Step 4: Authorization & SafetyChain auto-execute gate
        expected_hash = canonical_args_hash(target_action.action, target_action.target, target_action.args)
        has_matching_approval = any(
            a.decision == "approve"
            and (a.action_id is None or a.action_id == target_action.id)
            and (not a.args_hash or a.args_hash == expected_hash)
            for a in parsed["approvals"]
        )
        eff_level, ks = self._effective_level(incident_id)
        chain = SafetyChain(self.config)
        out = chain.evaluate_action(
            target_action,
            SafetyContext(
                incident_id=incident_id,
                config=self.config,
                now=now,
                effective_autonomy=eff_level,
                kill_switch=ks,
                attribution=parsed["attribution"],
                change_events=parsed["change_events"],
                scenario_context=parsed["scenario_context"],
                approvals=parsed["approvals"],
                blast_services_count=len(parsed["blast"].services)
                if parsed["blast"] and parsed["blast"].services
                else 1,
                is_auto_execute=(not has_matching_approval),
                is_explicit_oob=(target_action.action == "roll_back"),
                demo_override=bool(demo_override or parsed["scenario_context"].get("demo_override")),
                remediation_adapter=self.config.adapters.remediation,
            ),
            audit_store=self.store,
        )
        if out.refused_by is not None:
            ref = out.refused_by
            ref_ev = make_event(
                "action_refused",
                stream,
                {
                    "run_id": row.get("run_id"),
                    "incident_id": incident_id,
                    "plan_id": plan.id,
                    "action_id": target_action.id,
                    "guard": ref.guard,
                    "error_code": ref.error_code,
                    "reason": ref.reason,
                    "details": ref.details,
                    "note": ref.reason,
                    "config_snapshot_id": self.config.snapshot_id,
                },
                actor="safety-chain",
                role="system",
                decision_source="system_refused",
                config_snapshot_id=self.config.snapshot_id,
                ts=now,
            )
            self._append_and_project(stream, [ref_ev])
            self._raise_guard_refusal(ref, row["status"])

        # Step 5: State precondition + atomic same-tx idempotency + outbox write (with ConcurrencyError re-read).
        for _attempt in range(3):
            row = resolve_incident_row(self.store, incident_id)
            cur_state = State(row["status"])
            if cur_state not in (State.EXECUTING, State.PLANNING, State.AWAITING_APPROVAL):
                raise InvalidTransition(cur_state.value, "execute")

            dec_src = "human_confirmed" if parsed["approvals"] else "rule_decided"
            to_append: list[EventBase] = [
                make_event(
                    "stage_completed",
                    stream,
                    {
                        "run_id": row.get("run_id"),
                        "incident_id": incident_id,
                        "stage": "execute_queued",
                        "plan_id": plan.id,
                        "action_id": target_action.id,
                        "idempotency_key": idempotency_key,
                        "note": f"queued action {target_action.action} ({idempotency_key})",
                        "config_snapshot_id": self.config.snapshot_id,
                    },
                    actor=actor,
                    role=role,
                    decision_source=dec_src,
                    config_snapshot_id=self.config.snapshot_id,
                    ts=now,
                )
            ]
            if cur_state == State.PLANNING:
                cur_state, tr = transition(
                    cur_state,
                    Command.AUTO_ALLOWED,
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=row.get("run_id"),
                        actor=actor,
                        role=role,
                        decision_source=dec_src,
                        config_snapshot_id=self.config.snapshot_id,
                        reason=f"executing action {target_action.action}",
                    ),
                )
                to_append.extend(tr)
            elif cur_state == State.AWAITING_APPROVAL:
                cur_state, tr = transition(
                    cur_state,
                    Command.APPROVE,
                    TransitionContext(
                        incident_id=incident_id,
                        run_id=row.get("run_id"),
                        actor=actor,
                        role=role,
                        decision_source="human_confirmed",
                        config_snapshot_id=self.config.snapshot_id,
                        reason=f"executing approved action {target_action.action}",
                    ),
                )
                to_append.extend(tr)

            outbox_row = {
                "kind": "execute_action",
                "idempotency_key": idempotency_key,
                "event_index": 0,
                "payload": {
                    "incident_id": incident_id,
                    "run_id": row.get("run_id"),
                    "service": row.get("service") or "payments-api",
                    "plan_id": plan.id,
                    "plan": plan.model_dump(mode="json"),
                    "action_id": target_action.id,
                    "action": out.action.model_dump(mode="json"),
                    "idempotency_key": idempotency_key,
                    "actor": actor,
                    "role": role,
                    "dry_run": bool(dry_run),
                    "scenario_context": parsed["scenario_context"],
                },
            }
            resp: dict[str, Any] = {
                "incident_id": incident_id,
                "plan_id": plan.id,
                "action_id": target_action.id,
                "action": out.action.action,
                "target": out.action.target,
                "idempotency_key": idempotency_key,
                "status": "queued",
                "incident_status": cur_state.value,
                "replayed": False,
            }

            with store_lock(self.store):
                existing = self.store.idempotency_get(idempotency_key)
                if existing is not None:
                    if existing["request_hash"] != req_hash:
                        raise IdempotencyKeyReused(
                            f"idempotency key '{idempotency_key}' was already used with a different request body",
                            idempotency_key=idempotency_key,
                        )
                    return {**dict(existing["response"]), "replayed": True}

                won = self.store.idempotency_put(idempotency_key, req_hash, 200, resp, stream)
                if not won:
                    existing2 = self.store.idempotency_get(idempotency_key)
                    if existing2 is None or existing2["request_hash"] != req_hash:
                        raise IdempotencyKeyReused(
                            f"idempotency key '{idempotency_key}' was already used with a different request body",
                            idempotency_key=idempotency_key,
                        )
                    return {**dict(existing2["response"]), "replayed": True}

                try:
                    expected = self.store.last_seq(stream)
                    self.store.append(stream, to_append, expected_seq=expected, outbox_rows=[outbox_row])
                    sync_views_for_events(self.store, to_append, last_seq=expected + len(to_append))
                    return resp
                except RuntimeError as exc:
                    if type(exc).__name__ == "ConcurrencyError":
                        continue
                    raise

        raise InvalidTransition(resolve_incident_row(self.store, incident_id)["status"], "execute")

    def record_verification(
        self,
        incident_id: str,
        *,
        outcome: str = "pass",
        rationale: str = "",
        evidence_ids: list[str] | None = None,
        post_action_sli: Any = None,
        post_action_observations: list[dict[str, Any]] | None = None,
        live_value: Any = None,
        action: PlanAction | None = None,
        actor: str = "sre-demo",
        role: str = "sre-oncall",
        **kw: Any,
    ) -> dict[str, Any]:
        ensure_store_reachable(self.store, self._now())
        rationale = require_non_empty(rationale, "rationale")
        row = resolve_incident_row(self.store, incident_id)
        cur_state = State(row["status"])
        if cur_state not in (State.EXECUTING, State.VERIFYING):
            raise InvalidTransition(cur_state.value, "verify")

        events = self._incident_events(incident_id)
        parsed = self._extract_from_events(incident_id, events, row)
        prior_failures = sum(1 for e in events if e.type == "verification_failed")  # type: ignore[attr-defined]
        now = self._now()

        ver_out = evaluate_verification(
            incident_id=incident_id,
            run_id=row.get("run_id"),
            current_state=cur_state,
            service=row.get("service") or "payments-api",
            config=self.config,
            now=now,
            action=action
            or (parsed["plan"].actions[0] if parsed["plan"] and parsed["plan"].actions else None),
            attribution=parsed["attribution"],
            live_value=live_value,
            post_action_observations=post_action_observations,
            post_action_sli=post_action_sli,
            prior_failures=prior_failures,
            explicit_outcome=(
                "pass"
                if outcome in ("recorded", "pass")
                else ("fail" if outcome in ("not_recovered", "fail") else None)
            ),
            rationale=rationale,
            evidence_ids=evidence_ids,
            actor=actor,
            role=role,
        )
        self._append_and_project(incident_stream(incident_id), ver_out.events)
        return {
            "incident_id": incident_id,
            "status": ver_out.new_state.value,
            "passed": ver_out.passed,
            "escalated": ver_out.escalated,
            "verification": ver_out.verification.model_dump(mode="json"),
        }

    def close(
        self,
        incident_id: str,
        *,
        recovery: str = "recovered",
        rationale: str = "",
        actor: str = "sre-demo",
        role: str = "sre-oncall",
        **kw: Any,
    ) -> dict[str, Any]:
        ensure_store_reachable(self.store, self._now())
        rationale = require_non_empty(rationale, "rationale")
        row = resolve_incident_row(self.store, incident_id)
        cur_state = State(row["status"])
        if cur_state == State.RESOLVED:
            raise InvalidTransition(cur_state.value, "close")

        events = self._incident_events(incident_id)
        parsed = self._extract_from_events(incident_id, events, row)
        now = self._now()
        stream = incident_stream(incident_id)

        if not parsed["verification_recorded"]:
            ref_ev = make_event(
                "closure_refused",
                stream,
                {
                    "run_id": row.get("run_id"),
                    "incident_id": incident_id,
                    "reason": "closure requires a recorded passing verification",
                    "note": rationale,
                    "config_snapshot_id": self.config.snapshot_id,
                },
                actor=actor,
                role=role,
                decision_source="system_refused",
                config_snapshot_id=self.config.snapshot_id,
                ts=now,
            )
            self._append_and_project(stream, [ref_ev])
            raise VerificationRequired(
                "closure needs a recorded passing verification",
                incident_id=incident_id,
                current_status=cur_state.value,
            )

        if cur_state != State.VERIFYING:
            raise InvalidTransition(cur_state.value, "close")

        sli: SliResult | None = parsed["sli"]
        service = row.get("service") or (sli.service if sli else "payments-api")
        svc_cfg = self.config.slo.services.get(service)
        objective = svc_cfg.objective if svc_cfg else 0.999
        window_days = svc_cfg.window_days if svc_cfg else 30

        if sli is not None:
            b_total = float(sli.budget.total)
            b_consumed = float(sli.budget.consumed)
            b_pct = round(float(sli.budget.consumed_pct), 2)
        else:
            b_total = TOTAL_30D_BUDGET_DEFAULT
            b_consumed = float(row.get("error_budget_consumed") or 0.0)
            b_pct = round((b_consumed / b_total) * 100.0, 2) if b_total else 0.0
        b_remaining = max(0.0, round(b_total - b_consumed, 2))

        res_ev = make_event(
            "incident_resolved",
            stream,
            {
                "run_id": row.get("run_id"),
                "incident_id": incident_id,
                "service": service,
                "recovery": recovery,
                "objective": objective,
                "window_days": window_days,
                "budget_total": b_total,
                "budget_consumed": b_consumed,
                "budget_remaining": b_remaining,
                "budget_consumed_pct": b_pct,
                "note": rationale,
                "config_snapshot_id": self.config.snapshot_id,
            },
            actor=actor,
            role=role,
            decision_source="human_confirmed",
            config_snapshot_id=self.config.snapshot_id,
            ts=now,
        )
        new_state, tr_evs = transition(
            cur_state,
            Command.CLOSE,
            TransitionContext(
                incident_id=incident_id,
                run_id=row.get("run_id"),
                actor=actor,
                role=role,
                decision_source="human_confirmed",
                config_snapshot_id=self.config.snapshot_id,
                reason=rationale,
                verification_recorded=True,
            ),
        )
        self._append_and_project(stream, [res_ev, *tr_evs])
        return {
            "incident_id": incident_id,
            "status": new_state.value,
            "recovery": recovery,
            "budget_consumed": b_consumed,
            "budget_remaining": b_remaining,
            "budget_consumed_pct": b_pct,
            "closer": actor,
            "rationale": rationale,
        }

    def reopen(
        self,
        incident_id: str,
        reason: str,
        *,
        actor: str = "sre-demo",
        role: str = "sre-oncall",
        **kw: Any,
    ) -> dict[str, Any]:
        ensure_store_reachable(self.store, self._now())
        reason = require_non_empty(reason, "reason")
        row = resolve_incident_row(self.store, incident_id)
        cur_state = State(row["status"])
        new_state, tr_evs = transition(
            cur_state,
            Command.REOPEN,
            TransitionContext(
                incident_id=incident_id,
                run_id=row.get("run_id"),
                actor=actor,
                role=role,
                decision_source="human_confirmed",
                config_snapshot_id=self.config.snapshot_id,
                reason=reason,
            ),
        )
        now = self._now()
        stream = incident_stream(incident_id)
        reopen_ev = make_event(
            "incident_reopened",
            stream,
            {
                "run_id": row.get("run_id"),
                "incident_id": incident_id,
                "note": reason,
                "config_snapshot_id": self.config.snapshot_id,
            },
            actor=actor,
            role=role,
            decision_source="human_confirmed",
            config_snapshot_id=self.config.snapshot_id,
            ts=now,
        )
        self._append_and_project(stream, [reopen_ev, *tr_evs])
        return {
            "incident_id": incident_id,
            "status": new_state.value,
            "reason": reason,
            "closure_preserved": True,
        }

    def resume(
        self,
        incident_id: str,
        reason: str,
        *,
        actor: str = "sre-demo",
        role: str = "sre-oncall",
        **kw: Any,
    ) -> dict[str, Any]:
        ensure_store_reachable(self.store, self._now())
        reason = require_non_empty(reason, "reason")
        row = resolve_incident_row(self.store, incident_id)
        cur_state = State(row["status"])
        events = self._incident_events(incident_id)
        prev_esc = next(
            (
                str(e.payload.get("reason") or e.payload.get("note") or "")
                for e in reversed(events)
                if e.type in ("incident_escalated", "approval_timed_out")  # type: ignore[attr-defined]
            ),
            "",
        )
        new_state, tr_evs = transition(
            cur_state,
            Command.HUMAN_RESUME,
            TransitionContext(
                incident_id=incident_id,
                run_id=row.get("run_id"),
                actor=actor,
                role=role,
                decision_source="human_confirmed",
                config_snapshot_id=self.config.snapshot_id,
                reason=reason,
            ),
        )
        now = self._now()
        stream = incident_stream(incident_id)
        resume_ev = make_event(
            "incident_resumed",
            stream,
            {
                "run_id": row.get("run_id"),
                "incident_id": incident_id,
                "previous_escalation_reason": prev_esc,
                "note": reason,
                "config_snapshot_id": self.config.snapshot_id,
            },
            actor=actor,
            role=role,
            decision_source="human_confirmed",
            config_snapshot_id=self.config.snapshot_id,
            ts=now,
        )
        self._append_and_project(stream, [resume_ev, *tr_evs])
        return {
            "incident_id": incident_id,
            "status": new_state.value,
            "reason": reason,
            "previous_escalation_reason": prev_esc,
        }
