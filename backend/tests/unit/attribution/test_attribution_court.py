"""Unit tests for Hypothesis Court, flags x reporter, authorship, ranking, and Part I attribution (Prompt 1)."""

from __future__ import annotations

import copy
from datetime import UTC, datetime

from adapters.fixtures.loader import load_bundle
from core.attribute.authorship import analyze_change
from core.attribute.court import evaluate_court
from core.attribute.flags import classify_failures
from core.attribute.proposals import build_candidate_proposals
from core.attribute.ranking import group_winner_attribution, rank_court_entries
from core.attribute.stage import AttributeStage
from core.config import ConfigBundle
from core.events import make_event
from core.models.evidence import EvidenceSet
from core.models.ids import new_incident_id
from core.models.slo import BudgetStatus, SliResult
from core.pipeline import PipelineContext, PipelineRunner


def _evidence_from_bundle(b) -> EvidenceSet:
    return EvidenceSet(
        metrics=list(b.metric_series or b.counters),
        logs=list(b.log_lines),
        spans=list(b.trace_spans),
        changes=list(b.change_events),
    )


def _dummy_sli(service: str = "payments-api", error_rate: float = 0.142, burn: float = 142.0) -> SliResult:
    return SliResult(
        service=service,
        good=int(30000 * (1 - error_rate)),
        total=30000,
        sli=1 - error_rate,
        error_rate=error_rate,
        single_window_burn=burn,
        budget=BudgetStatus(total=259200, consumed=4260, remaining=254940, consumed_pct=1.64),
        config_snapshot_id="CFG-SNAP-test",
    )


def test_mechanisms_yaml_is_populated(config: ConfigBundle) -> None:
    mechs = config.mechanisms.mechanisms
    ids = {m["id"] for m in mechs}
    assert {
        "pending_queue_overflow",
        "h2_active_overflow",
        "outlier_full_ejection",
        "outlier_partial_ejection",
        "deadline_exceeded",
        "retry_amplification",
        "local_rate_limit",
        "canary_failure",
        "genuine_upstream_error",
        "pod_crash",
    } <= ids
    assert config.mechanisms.lookback_hours == 72


def test_scenario_a_corrected_attributes_both_fields_and_ruled_out(config: ConfigBundle) -> None:
    b = load_bundle("A", reading="corrected")
    ev = _evidence_from_bundle(b)
    now = b.clock_time()
    flags = classify_failures(ev, config.mechanisms, b.window.start, b.window.end)
    props, _ = build_candidate_proposals(
        evidence=ev, flags=flags, cfg=config, context=b.context.model_dump(), now=now
    )
    court = evaluate_court(
        props, ev, flags, config, b.context.model_dump(), now=now, onset=b.window.start, reading="corrected"
    )
    ranked, _ = rank_court_entries(court, props, config.mechanisms, onset=b.window.start)
    winner = ranked[0]
    assert winner.verdict == "SUPPORTED"
    attr = group_winner_attribution(
        winner, ranked, props, ev, flags, b.context.model_dump(), reading="corrected"
    )

    assert attr.object_kind == "DestinationRule"
    assert attr.object_name == "ledger-service"
    field_names = {f.field for f in attr.fields}
    assert field_names == {
        "trafficPolicy.connectionPool.tcp.maxConnections",
        "trafficPolicy.connectionPool.http.http1MaxPendingRequests",
    }
    assert attr.change_event is not None and attr.change_event.commit_sha == "a41f9c2"
    assert any(i.startswith("MET-") for i in attr.evidence_ids)
    assert any(i.startswith("LOG-") for i in attr.evidence_ids)
    assert any(i.startswith("SPN-") for i in attr.evidence_ids)
    ruled_whats = " | ".join(r.what.lower() for r in attr.ruled_out)
    assert "pod failure" in ruled_whats
    assert "100" in " | ".join(r.why for r in attr.ruled_out) or any(
        "CFG-009" in r.evidence_ids for r in attr.ruled_out
    )


def test_scenario_a_part1_toggles_distinguishing_metric(config: ConfigBundle) -> None:
    b = load_bundle("A", reading="part1")
    ev = _evidence_from_bundle(b)
    now = b.clock_time()
    flags = classify_failures(ev, config.mechanisms, b.window.start, b.window.end)
    props, _ = build_candidate_proposals(
        evidence=ev, flags=flags, cfg=config, context=b.context.model_dump(), now=now
    )
    court = evaluate_court(
        props, ev, flags, config, b.context.model_dump(), now=now, onset=b.window.start, reading="part1"
    )
    ranked, _ = rank_court_entries(court, props, config.mechanisms, onset=b.window.start)
    winner = ranked[0]
    cx_check = next(c for c in winner.checks if "upstream_cx_overflow" in c.signal)
    assert cx_check.verdict == "observed" and cx_check.evidence_id == "MET-A3"


def test_scenario_e_pod_crash_names_pod_not_service(config: ConfigBundle) -> None:
    b = load_bundle("E", reading="corrected")
    ev = _evidence_from_bundle(b)
    now = b.clock_time()
    flags = classify_failures(ev, config.mechanisms, b.window.start, b.window.end)
    props, _ = build_candidate_proposals(
        evidence=ev, flags=flags, cfg=config, context=b.context.model_dump(), now=now
    )
    court = evaluate_court(props, ev, flags, config, b.context.model_dump(), now=now, onset=b.window.start)
    ranked, _ = rank_court_entries(court, props, config.mechanisms, onset=b.window.start)
    winner = ranked[0]
    assert winner.verdict == "SUPPORTED"
    assert winner.hypothesis.object_kind == "Pod"
    assert "payments-api-" in winner.hypothesis.object_name


def test_fx_rates_cache_is_always_ruled_out(config: ConfigBundle) -> None:
    b = load_bundle("I")
    ev = _evidence_from_bundle(b)
    now = b.clock_time()
    flags = classify_failures(ev, config.mechanisms, b.window.start, b.window.end)
    props, _ = build_candidate_proposals(
        evidence=ev, flags=flags, cfg=config, context=b.context.model_dump(), now=now
    )
    court = evaluate_court(props, ev, flags, config, b.context.model_dump(), now=now, onset=b.window.start)
    fx_entries = [e for e in court if e.hypothesis.object_name == "fx-rates-cache"]
    assert fx_entries and all(e.verdict == "RULED_OUT" for e in fx_entries)


def test_missing_spans_routes_to_needs_review(config: ConfigBundle, ports, store) -> None:
    b = load_bundle("A", reading="corrected")
    ev = _evidence_from_bundle(b)
    ev.spans = []  # remove all spans

    iid = new_incident_id()
    det = make_event("incident_detected", f"incident:{iid}", {"incident_id": iid, "run_id": "RUN-TEST0001"})
    store.append(f"incident:{iid}", [det], expected_seq=0)

    class _StubDetect:
        name = "observe"

        def run(self, ctx):
            return __import__("core.pipeline", fromlist=["StageResult"]).StageResult(
                scratch={
                    "incident_id": iid,
                    "state": "DETECTED",
                    "evidence_set": ev,
                    "sli_result": _dummy_sli(),
                    "context": b.context.model_dump(),
                    "window_start": b.window.start,
                    "window_end": b.window.end,
                    "reading": "corrected",
                }
            )

    runner = PipelineRunner({"observe": _StubDetect(), "attribute": AttributeStage()})
    runner.run(PipelineContext("RUN-TEST0001", ports, config))
    declined = store.read_type("cause_declined")
    assert declined
    nr = declined[0].payload["needs_review"]
    assert "trace spans" in nr["missing"]


def test_renamed_sha_and_author_gives_identical_decision(config: ConfigBundle) -> None:
    b = load_bundle("A", reading="corrected")
    ev = _evidence_from_bundle(b)
    ev_renamed = copy.deepcopy(ev)
    for ch in ev_renamed.changes:
        if ch.commit_sha == "a41f9c2":
            ch.commit_sha = "deadbee"
            ch.author = "renamed.engineer@example.test"
            ch.id = "CFG-999"
    for m in ev_renamed.metrics:
        m.id = m.id.replace("MET-", "MET-REN-")
    for lg in ev_renamed.logs:
        lg.id = lg.id.replace("LOG-", "LOG-REN-")
    for sp in ev_renamed.spans:
        sp.id = sp.id.replace("SPN-", "SPN-REN-")

    now = b.clock_time()
    flags = classify_failures(ev_renamed, config.mechanisms, b.window.start, b.window.end)
    props, _ = build_candidate_proposals(
        evidence=ev_renamed, flags=flags, cfg=config, context=b.context.model_dump(), now=now
    )
    court = evaluate_court(
        props, ev_renamed, flags, config, b.context.model_dump(), now=now, onset=b.window.start
    )
    ranked, _ = rank_court_entries(court, props, config.mechanisms, onset=b.window.start)
    attr = group_winner_attribution(ranked[0], ranked, props, ev_renamed, flags, b.context.model_dump())
    assert attr.object_kind == "DestinationRule"
    assert attr.object_name == "ledger-service"
    assert attr.change_event is not None and attr.change_event.commit_sha == "deadbee"


def test_authorship_hotfix_vs_emergency_pattern(config: ConfigBundle) -> None:
    b_a = load_bundle("A", reading="corrected")
    chg_a = next(c for c in b_a.change_events if c.id == "CFG-014")
    info_a = analyze_change(chg_a, config.slo.safety, b_a.clock_time())
    assert info_a.principal_kind == "human"
    assert info_a.emergency is False
    assert "not the declared" in info_a.reading
    assert info_a.age_minutes == 9.0  # synced_at 01:56 -> 02:05 (9 min; committed_at 01:55 = 10 min)

    b_f = load_bundle("F", reading="corrected")
    chg_f = next(c for c in b_f.change_events if c.id == "CFG-021")
    info_f = analyze_change(chg_f, config.slo.safety, b_f.clock_time())
    assert info_f.emergency is True
    assert info_f.change_record == "EMERGENCY-1142"
    assert info_f.age_minutes == 21.0
    assert datetime.now(UTC)  # sanity
