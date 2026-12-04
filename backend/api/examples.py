"""Typed example payloads for the frontend and for contract tests (Wave 0B-Backend).

Every example is a core model instance, so the shapes cannot drift from the API. Numbers that come from the
statement (scenario A: 4,260 of 30,000, 142x burn, 1.64% of budget) are real; everything else is `sample: true`.
`python -m cli export-mocks` writes each one to frontend/src/mocks/<name>.json.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel

from adapters.fixtures.loader import list_available, load_bundle
from core.config import ConfigBundle
from core.models import (
    ActionRecord,
    AdapterChoice,
    AdapterMatrix,
    AlertStatus,
    Attribution,
    BlastRadius,
    BudgetStatus,
    BurnWindow,
    CourtEntry,
    ErrorBody,
    EvidenceSet,
    ExclusionResult,
    FieldChange,
    Gap,
    GuardrailDecision,
    GuardVerdict,
    HealthSnapshot,
    HistoryEntry,
    Hypothesis,
    Incident,
    IncidentDetail,
    NeedsReview,
    Plan,
    PlanAction,
    RuledOut,
    ScenarioInfo,
    Severity,
    SignalCheck,
    SliResult,
    SourceStatus,
    TierDecision,
    TrajectoryStep,
    WorkerStatus,
)
from core.models.errors import (
    ApprovalRequired,
    ControllerConflict,
    InvalidTransition,
    KillSwitchActive,
    RecentHumanChange,
    VerificationRequired,
)
from core.models.ids import new_run_id

TOTAL, FAILED, BUDGET = 30_000, 4_260, 259_200  # statement scenario A and Appendix C
INC, RUN, PLAN, ACT = "INC-A4F3XQ", "RUN-7K2MPQ3D", "PLAN-R7T2KB", "ACT-C5N2WD"
SNAP = "CFG-SNAP-example0000"

_LADDER = [
    (1, "1h", "5m", 14.4, "page"),
    (2, "6h", "30m", 6.0, "page"),
    (3, "1d", "2h", 3.0, "ticket"),
    (4, "3d", "6h", 1.0, "ticket"),
]
_SECS = {"5m": 300, "30m": 1800, "1h": 3600, "2h": 7200, "6h": 21600, "1d": 86400, "3d": 259200}


def _windows(failed: int, rps: float, history: str) -> list[BurnWindow]:
    """Burn per window. sustained: the 5-minute rate is assumed to hold for every longer window.
    clean: nothing failed before the incident, so a longer window sees the same failures over more traffic."""
    out: list[BurnWindow] = []
    for w, secs in _SECS.items():
        total = rps * secs
        bad = failed / (rps * 300) * total if history == "sustained" or secs <= 300 else float(failed)
        rate = bad / total
        out.append(
            BurnWindow(
                window=w,
                error_rate=round(rate, 6),
                burn=round(rate / 0.001, 1),
                good=int(total - bad),
                total=int(total),
            )
        )
    return out


def _tiers(windows: list[BurnWindow]) -> list[TierDecision]:
    by = {w.window: w for w in windows}
    return [
        TierDecision(
            tier=t,
            long=lg,
            short=sh,
            factor=f,
            long_burn=by[lg].burn,
            short_burn=by[sh].burn,
            fired=by[lg].burn >= f and by[sh].burn >= f,
            action=a,
        )
        for t, lg, sh, f, a in _LADDER
    ]


def sli_a(reading: str = "corrected", history: str = "sustained") -> SliResult:
    w = _windows(FAILED, 100, history)
    note = (
        "History assumed sustained: the 5-minute error rate is taken to hold for every longer window."
        if history == "sustained"
        else "History assumed clean before the incident: the 1 h window sees only these 5 minutes (11.8x)."
    )
    return SliResult(
        service="payments-api",
        reading=reading,
        history_assumption=history,
        good=TOTAL - FAILED,
        total=TOTAL,  # type: ignore[arg-type]
        sli=round((TOTAL - FAILED) / TOTAL, 4),
        error_rate=round(FAILED / TOTAL, 4),
        exclusions=[],
        sli_without={},
        single_window_burn=142.0,
        windows=w,
        tiers=_tiers(w),
        budget=BudgetStatus(
            total=BUDGET,
            consumed=FAILED,
            remaining=BUDGET - FAILED,
            consumed_pct=round(FAILED / BUDGET * 100, 2),
        ),
        served_by="primary",
        path_agreement=True,
        request_path_sli=round((TOTAL - FAILED) / TOTAL, 4),
        metric_path_sli=round((TOTAL - FAILED) / TOTAL, 4),
        path_diff_pp=0.0,
        assumption_note=note,
        canary_health=None,
        shed_rate=0.0,
        config_snapshot_id=SNAP,
        evidence_label="measured",
        sample=history == "clean",
    )


def sli_b_corrected() -> SliResult:
    """Scenario B: 14.2% looks like a page, but 4,242 failures are the canary. Excluded, 18 of 25,758 = 0.07%."""
    w = _windows(18, 100 * 0.8586, "sustained")
    return SliResult(
        service="payments-api",
        reading="corrected",
        history_assumption="sustained",
        good=25_740,
        total=25_758,
        sli=round(25_740 / 25_758, 5),
        error_rate=round(18 / 25_758, 5),
        exclusions=[
            ExclusionResult(
                rule_id="canary-route", removed=4_242, explanation="removed 4,242 requests: rollout = canary"
            )
        ],
        sli_without={"canary-route": round(1 - 4_260 / 30_000, 6)},
        single_window_burn=0.7,
        windows=w,
        tiers=_tiers(w),
        budget=BudgetStatus(
            total=BUDGET, consumed=18, remaining=BUDGET - 18, consumed_pct=round(18 / BUDGET * 100, 4)
        ),
        config_snapshot_id=SNAP,
        evidence_label="measured",
        canary_health=round(4_242 / 30_000, 4),
    )


def evidence_set_a() -> EvidenceSet:
    b = load_bundle("A", "corrected")
    by_name = {m.name: m for m in b.metric_series}
    keep = (
        "envoy_cluster_upstream_cx_overflow",
        "envoy_cluster_upstream_rq_pending_overflow",
        "istio_requests_total",
    )
    return EvidenceSet(
        metrics=[by_name[n] for n in keep if n in by_name],
        logs=list(b.log_lines[:2]),
        spans=[s for s in b.trace_spans if s.trace_id == b.log_lines[0].trace_id],
        changes=[c for c in b.change_events if c.field and "connectionPool" in c.field][-2:],
        gaps=[
            Gap(
                kind="orphan_client_span",
                what="payments-api CLIENT span has no ledger-service SERVER span",
                why="the callee never answered: the request was rejected before it reached ledger-service",
            )
        ],
        query_log=[
            "metrics: envoy_cluster_upstream_rq_pending_overflow{workload='payments-api'}",
            "logs: service=payments-api response_flags=UO",
            "traces: trace_id=" + b.log_lines[0].trace_id,
        ],
    )


def _ev(b: Any) -> dict[str, str]:
    m = {x.name: x.id for x in b.metric_series}
    return {
        "cx": m["envoy_cluster_upstream_cx_overflow"],
        "pend": m["envoy_cluster_upstream_rq_pending_overflow"],
        "log": b.log_lines[0].id,
        "span": next(s.id for s in b.trace_spans if s.kind == "CLIENT"),
        "cfg": next(c.id for c in b.change_events if c.field and c.field.endswith("http1MaxPendingRequests")),
        "ready": m["kube_deployment_status_replicas_ready"],
    }


def court_board() -> list[CourtEntry]:
    e = _ev(load_bundle("A", "corrected"))
    pool = Hypothesis(
        id="H1",
        mechanism="connection_pool_exhaustion",
        object_kind="DestinationRule",
        object_name="ledger-service",
        field="trafficPolicy.connectionPool.http.http1MaxPendingRequests",
        claim="A pool limit on ledger-service's DestinationRule was lowered, so calls overflow with 503 UO.",
    )
    crash = Hypothesis(
        id="H2",
        mechanism="dependency_down",
        object_kind="Deployment",
        object_name="ledger-service",
        claim="ledger-service itself is unhealthy, so its callers fail.",
    )
    retry = Hypothesis(
        id="H3",
        mechanism="retry_amplification",
        object_kind="VirtualService",
        object_name="payments-api",
        claim="Retries multiplied the load until the edge failed.",
    )
    return [
        CourtEntry(
            hypothesis=pool,
            verdict="SUPPORTED",
            observed_count=4,
            total_count=5,
            checks=[
                SignalCheck(
                    signal="upstream_cx_overflow rising",
                    expected="> 0 before the 503s",
                    observed_value=4688,
                    verdict="observed",
                    evidence_id=e["cx"],
                ),
                SignalCheck(
                    signal="upstream_rq_pending_overflow equals the 503s",
                    expected="= failed edge requests",
                    observed_value=FAILED,
                    verdict="observed",
                    evidence_id=e["pend"],
                ),
                SignalCheck(
                    signal="proxy log reset reason: overflow",
                    expected="response_flags UO",
                    observed_value="UO",
                    verdict="observed",
                    evidence_id=e["log"],
                ),
                SignalCheck(
                    signal="CLIENT span with no callee SERVER span",
                    expected="orphan client span",
                    observed_value="tr-a01",
                    verdict="observed",
                    evidence_id=e["span"],
                ),
                SignalCheck(
                    signal="callee pods healthy",
                    expected="all replicas ready",
                    observed_value=None,
                    verdict="unavailable",
                    evidence_id=None,
                ),
            ],
        ),
        CourtEntry(
            hypothesis=crash,
            verdict="RULED_OUT",
            observed_count=0,
            total_count=2,
            checks=[
                SignalCheck(
                    signal="ledger replicas ready",
                    expected="fewer than desired",
                    observed_value=8,
                    verdict="contradicted",
                    evidence_id=e["ready"],
                ),
                SignalCheck(
                    signal="ledger SERVER spans erroring",
                    expected="errors on the callee",
                    observed_value=0,
                    verdict="contradicted",
                    evidence_id=e["span"],
                ),
            ],
            note="The dependency is healthy; the failure happens before it.",
        ),
        CourtEntry(
            hypothesis=retry,
            verdict="RULED_OUT",
            observed_count=0,
            total_count=2,
            checks=[
                SignalCheck(
                    signal="attempts per request > 1",
                    expected="attempt_number > 1 rows",
                    observed_value=1,
                    verdict="contradicted",
                    evidence_id=None,
                ),
                SignalCheck(
                    signal="load amplification",
                    expected="> 1.5x",
                    observed_value=1.0,
                    verdict="contradicted",
                    evidence_id=e["pend"],
                ),
            ],
        ),
    ]


def attribution_a() -> Attribution:
    b = load_bundle("A", "corrected")
    e = _ev(b)
    ch = next(c for c in b.change_events if c.id == e["cfg"])
    return Attribution(
        object_kind="DestinationRule",
        object_name="ledger-service",
        change_event=ch,
        mechanism="connection_pool_exhaustion",
        fields=[
            FieldChange(
                field=ch.field or "", previous_value=ch.previous_value, current_value=ch.current_value
            )
        ],
        evidence_ids=[e["cx"], e["pend"], e["log"], e["span"], e["cfg"]],
        support_text="4 of 5 predicted signals observed",
        ruled_out=[
            RuledOut(
                what="ledger-service is down",
                why="all 8 replicas ready; no callee errors",
                evidence_ids=[e["ready"]],
            ),
            RuledOut(what="retry amplification", why="every request has attempt_number 1", evidence_ids=[]),
        ],
        unknowns=["pod health of ledger-service was not queryable in this window"],
        intent="unknown",
    )


def plan_a() -> Plan:
    verdicts = [
        (
            "human_recency",
            "REQUIRE_APPROVAL",
            "last human change was 10 minutes ago, inside the 30-minute hold",
        ),
        ("emergency", "PASS", "no EMERGENCY- marker or change record on the target"),
        ("self_heal_ownership", "PASS", "no self-healing controller owns the path"),
        ("sync_window", "PASS", "no deny window is active"),
        ("idempotency", "PASS", "open_revert_pr is idempotent and reversible"),
        ("blast_radius", "PASS", "1 service touched, limit 1"),
        ("autonomy_level", "REQUIRE_APPROVAL", "action class L1: a named human approves the exact args"),
        ("approval", "REQUIRE_APPROVAL", "no matching approval record yet; holding in AWAITING_APPROVAL"),
    ]
    gv = [
        GuardVerdict(
            guard=g,
            verdict=v,
            reason=r,  # type: ignore[arg-type]
            error_code="RECENT_HUMAN_CHANGE" if g == "human_recency" else None,
            details={"principal": "farhana.akter@kolapata.example", "age_minutes": 10}
            if g == "human_recency"
            else {},
        )
        for g, v, r in verdicts
    ]
    act = PlanAction(
        id=ACT,
        action="open_revert_pr",
        target="DestinationRule/ledger-service",
        args={"field": "trafficPolicy.connectionPool.http.http1MaxPendingRequests", "to_value": "1024"},
        ladder_level=6,
        idempotency_class="idempotent",
        reversibility=True,
        blast_radius=1,
        requires_approval=True,
        guard_verdicts=gv,
    )
    return Plan(id=PLAN, incident_id=INC, actions=[act], approval_state="pending")


def trajectory() -> list[TrajectoryStep]:
    t0 = datetime(2026, 12, 2, 20, 5, 10, tzinfo=UTC)

    def step(
        n: int, role: str, tool: str | None, summary: str, layers: list[tuple[str, str, str]]
    ) -> TrajectoryStep:
        return TrajectoryStep(
            incident_id=INC,
            step=n,
            role=role,
            input_digest=f"sha256:{n:064x}"[:71],
            reasoning_summary=summary,  # type: ignore[arg-type]
            tool=tool,
            args={"service": "ledger-service"} if tool else None,
            result_digest=f"sha256:{n * 7:064x}"[:71],
            guardrail_decisions=[GuardrailDecision(layer=lay, verdict=v, reason=r) for lay, v, r in layers],  # type: ignore[arg-type]
            duration_ms=420 + n * 37,
            tokens_in=900 + n * 120,
            tokens_out=140 + n * 15,
            ts=t0 + timedelta(seconds=n * 6),
            sample=True,
        )

    return [
        step(
            1,
            "triage",
            "query_metrics",
            "Edge burn is 142x; start with the callee's proxy counters.",
            [("tool", "allow", "read tool on the allowlist")],
        ),
        step(
            2,
            "attribution",
            "list_changes",
            "Overflow began right after a DestinationRule change.",
            [("input", "allow", "no instruction-like text in the change message")],
        ),
        step(
            3,
            "attribution",
            "propose_attribution",
            "Hypothesis H1 fits 4 of 5 predicted signals; H2 and H3 are contradicted.",
            [
                ("output", "allow", "every cited evidence id exists"),
                ("policy", "allow", "no autonomy field in the output"),
            ],
        ),
        step(
            4,
            "planner",
            "propose_plan",
            "Open a revert PR for the one field; a human changed it 10 minutes ago, so approval is required.",
            [
                ("tool", "allow", "write tool carries dry_run and a key"),
                ("budget", "allow", "4 of 12 steps used"),
            ],
        ),
    ]


def incident_a() -> Incident:
    return Incident(
        id=INC,
        run_id=RUN,
        scenario="A",
        service="payments-api",
        summary="payments-api is returning 503s; the broken object is ledger-service's DestinationRule",
        severity="SEV-1",
        severity_reason="burn 142x exceeds the 14.4x page threshold on both windows",
        status="AWAITING_APPROVAL",
        pipeline_status="planned",
        decision_status="awaiting_approval",
        autonomy_level="L1",
        error_budget_consumed=FAILED,
        error_budget_remaining=BUDGET - FAILED,
        updated_at=datetime(2026, 12, 2, 20, 5, 40, tzinfo=UTC),
        sample=False,
    )


def incident_detail_a() -> IncidentDetail:
    t = datetime(2026, 12, 2, 20, 5, tzinfo=UTC)
    hist = [
        (1, "incident_detected", "rules", "system", "rule_decided", "tier 1 fired: 142x on 1h and 5m"),
        (2, "cause_attributed", "auto-agent", "agent", "ai_proposed", "4 of 5 predicted signals observed"),
        (3, "severity_changed", "rules", "system", "rule_decided", "SEV-1: user-visible error rate 14.2%"),
        (
            4,
            "plan_proposed",
            "auto-agent",
            "agent",
            "ai_proposed",
            "open_revert_pr on DestinationRule/ledger-service",
        ),
        (
            5,
            "approval_requested",
            "rules",
            "system",
            "rule_decided",
            "human_recency and autonomy_level require approval",
        ),
    ]
    return IncidentDetail(
        incident=incident_a(),
        indicator=sli_a(),
        attribution=attribution_a(),
        severity=Severity(
            level="SEV-1", reason="user-visible error rate 14.2%", threshold="> 5% of edge requests"
        ),
        blast_radius=BlastRadius(
            services=["payments-api", "ledger-service"],
            routes=["/v1/payments/charge"],
            merchants=[],
            user_visible_requests=FAILED,
            user_visible_error_rate=0.142,
            internal_error_rate=0.142,
            amplification=1.0,
            sample=True,
        ),
        plan=plan_a(),
        history=[
            HistoryEntry(
                seq=s, type=ty, actor=a, role=r, decision_source=d, ts=t + timedelta(seconds=s * 4), note=n
            )
            for s, ty, a, r, d, n in hist
        ],
    )


def needs_review_example() -> NeedsReview:
    return NeedsReview(
        question="Two changes landed within 10 minutes; which one was a deliberate mitigation?",
        missing=["audit log for the second change"],
    )


def action_record() -> ActionRecord:
    return ActionRecord(
        id=ACT,
        incident_id=INC,
        plan_id=PLAN,
        action="open_revert_pr",
        target="DestinationRule/ledger-service",
        idempotency_key="revert-ledger-pending-0001",
        status="pending",
        before={"http1MaxPendingRequests": 10},
        after=None,
        replay_count=0,
        evidence_label="simulated",
    )


def health_snapshot() -> HealthSnapshot:
    return HealthSnapshot(
        request_rate_per_min=6_000,
        latency_p95_ms=212,
        own_slo=0.9996,
        per_service_burn={"payments-api": 142.0},
        budget_remaining=BUDGET - FAILED,
        excluded_by_rule={"canary-route": 0, "mesh-local-rate-limit": 0, "retried-attempt": 0},
        sources=[
            SourceStatus(name="metrics", status="OK"),
            SourceStatus(name="logs", status="OK"),
            SourceStatus(
                name="traces",
                status="DEGRADED",
                detail="tail sampler dropped part of one trace",
                gaps=["tr-a01"],
            ),
        ],
        alerts=[
            AlertStatus(id="burn-fast", name="Fast burn", state="firing", evidence=["MET-A2"]),
            AlertStatus(id="deadman", name="Pipeline heartbeat", state="ok", evidence=[]),
        ],
        sample=True,
    )


def worker_status() -> WorkerStatus:
    return WorkerStatus(
        instance="worker@duipata",
        heartbeat_age_s=0.4,
        queue_depth=0,
        oldest_age_s=None,
        done=12,
        failed=0,
        api_instances_seen=["api1", "api2"],
        sample=True,
    )


def adapter_matrix(config: ConfigBundle | None = None) -> AdapterMatrix:
    from core.config import adapter_options

    cur = config.adapters.port_choices() if config else {p: o[0] for p, o in adapter_options().items()}
    return AdapterMatrix(
        ports=[AdapterChoice(port=p, current=cur[p], options=o) for p, o in adapter_options().items()],
        endpoints={
            "prometheus": "http://prometheus:9090",
            "loki": "http://loki:3100",
            "tempo": "http://tempo:3200",
        },
    )


_EXPECT = {
    "A": "SEV-1; ledger-service DestinationRule; approval required",
    "B": "no page: 0.07% once the canary is excluded",
    "C": "mesh rate-limit excluded; SEV-3",
    "D": "retry amplification 1.08x; SEV-2",
    "E": "single pod crash; not the DestinationRule",
    "F": "human changed it 22 min ago: approval required",
    "G": "self-heal controller owns the path: open a Git PR",
    "H": "prior value is also broken: do not roll back",
}


def scenarios() -> list[ScenarioInfo]:
    out = []
    for s in list_available():
        kind = s["kind"]
        out.append(
            ScenarioInfo(
                id=s["id"],
                title=s["title"],
                kind=kind,  # type: ignore[arg-type]
                readings=["corrected", "part1"] if kind == "part1" else ["n/a"],
                summary=_EXPECT.get(s["id"], ""),
                expected={"note": _EXPECT[s["id"]], "sample": True} if s["id"] in _EXPECT else {},
            )
        )
    return out


def error_bodies() -> dict[str, ErrorBody]:
    return {
        "approval_required": ApprovalRequired(
            "approval is required before this action can run",
            approver_role="platform-engineer",
            action_id=ACT,
            state_retained="AWAITING_APPROVAL",
        ).body(),
        "recent_human_change": RecentHumanChange(
            "a person changed this 10 minutes ago",
            principal="farhana.akter@kolapata.example",
            changed_at_bst="01:55 BST",
            age_minutes=10,
            state_left_in="AWAITING_APPROVAL",
            offer="review",
        ).body(),
        "controller_conflict": ControllerConflict(
            "a self-healing controller owns this path",
            controller="argocd/infra-mesh",
            path="destinationrules/ledger-service.yaml",
            evidence_ids=["CFG-014"],
        ).body(),
        "kill_switch_active": KillSwitchActive("the kill switch is on; every incident is at L0").body(),
        "invalid_transition": InvalidTransition("RESOLVED", "approve").body(),
        "verification_required": VerificationRequired(
            "closure needs a recorded verification", incident_id=INC
        ).body(),
    }


def advanced_i() -> dict[str, Any]:
    """The real Part II computation for scenario I, as the GET /sli/{service}/advanced payload (not sample data)."""
    import wiring
    from core.collect.ingest import ingest
    from core.config import load_config
    from core.observe.stage import observe_run

    cfg = load_config(wiring.config_dir())
    app = wiring.build_app(cfg, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    rid = new_run_id()
    ingest(app.ports.audit_store, rid, load_bundle("I"))
    obs = observe_run(store=app.ports.audit_store, metrics=app.ports.metrics, cfg=cfg, run_id=rid)
    return {"run_id": rid, "available": True, **obs.extras}


def all_examples(config: ConfigBundle | None = None) -> dict[str, BaseModel | list[Any] | dict[str, Any]]:
    return {
        "sli_a_corrected_sustained": sli_a("corrected", "sustained"),
        "sli_a_corrected_clean": sli_a("corrected", "clean"),
        "sli_a_part1_sustained": sli_a("part1", "sustained"),
        "sli_a_part1_clean": sli_a("part1", "clean"),
        "sli_b_corrected": sli_b_corrected(),
        "evidence_set_a": evidence_set_a(),
        "court_board_a": court_board(),
        "attribution_a": attribution_a(),
        "needs_review": needs_review_example(),
        "plan_a": plan_a(),
        "trajectory_a": trajectory(),
        "action_a": action_record(),
        "incident_a": incident_a(),
        "incident_detail_a": incident_detail_a(),
        "health": health_snapshot(),
        "worker": worker_status(),
        "adapters": adapter_matrix(config),
        "scenarios": scenarios(),
        "errors": error_bodies(),
        "advanced_i": advanced_i(),
    }
