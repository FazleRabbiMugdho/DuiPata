"""Unit tests for Part II scenarios (I-P), 6 R10 variants, learning loop, PIR, and Track 2 API/worker (Prompt 4)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

import wiring
from adapters.fixtures.loader import load_bundle
from adapters.reasoning.rules import RulesReasoningAdapter
from api.main import create_app
from core.attribute.grouping import ServiceAlert, group_alert_storm
from core.attribute.stage import AttributeStage
from core.config import ConfigBundle
from core.events import make_event
from core.models.evidence import EvidenceSet
from core.models.ids import new_incident_id
from core.models.slo import BudgetStatus, SliResult
from core.pipeline import ChainEnded, PipelineContext, PipelineRunner, Ports, StageResult
from worker.handlers_attribution import run_agent


def _run_attribute_on_bundle(
    config: ConfigBundle,
    store,
    clock,
    scenario: str,
    variant: str | None = None,
    *,
    error_rate: float = 0.142,
    burn: float = 142.0,
):
    b = load_bundle(scenario, variant=variant) if variant else load_bundle(scenario)
    ev = EvidenceSet(
        metrics=list(b.metric_series or b.counters),
        logs=list(b.log_lines),
        spans=list(b.trace_spans),
        changes=list(b.change_events),
    )
    clock.set(b.clock_time())
    iid = new_incident_id()
    rid = f"RUN-{scenario[:4].upper()}0001"[:12]
    rid = "RUN-PART2001"
    store.append(
        f"incident:{iid}",
        [
            make_event(
                "incident_detected",
                f"incident:{iid}",
                {"incident_id": iid, "run_id": rid, "scenario": scenario, "service": "payments-api"},
            )
        ],
        expected_seq=0,
    )
    for m in ev.metrics:
        store.put_observations(
            rid,
            [
                {
                    "id": m.id,
                    "source": "fixture",
                    "kind": "metric",
                    "entity": "payments-api",
                    "payload": m.model_dump(mode="json"),
                }
            ],
        )
    for c in ev.changes:
        store.put_observations(
            rid,
            [
                {
                    "id": c.id,
                    "source": c.source,
                    "kind": "change",
                    "entity": c.object_name or "mesh",
                    "payload": c.model_dump(mode="json"),
                }
            ],
        )

    class _Obs:
        name = "observe"

        def run(self, ctx):
            return StageResult(
                scratch={
                    "incident_id": iid,
                    "state": "DETECTED",
                    "evidence_set": ev,
                    "sli_result": SliResult(
                        service="payments-api",
                        good=int(30000 * (1 - error_rate)),
                        total=30000,
                        sli=1 - error_rate,
                        error_rate=error_rate,
                        single_window_burn=burn,
                        budget=BudgetStatus(total=259200, consumed=100, remaining=259100, consumed_pct=0.04),
                        config_snapshot_id=config.snapshot_id,
                    ),
                    "context": b.context.model_dump(),
                    "window_start": b.window.start,
                    "window_end": b.window.end,
                    "scenario": scenario,
                }
            )

    ports = Ports(audit_store=store, clock=clock, reasoning=RulesReasoningAdapter(config))
    ended = PipelineRunner({"observe": _Obs(), "attribute": AttributeStage()}).run(
        PipelineContext(rid, ports, config)
    )
    return iid, rid, ended


def test_scenario_i_ranked_and_discriminator_named(config: ConfigBundle, store, clock) -> None:
    iid, _, _ = _run_attribute_on_bundle(config, store, clock, "I")
    ev = store.read_type("cause_attributed")[0]
    assert ev.payload["attribution"]["object_name"] == "ledger-service"
    assert any("UO at reporter=source" in d for d in ev.payload["discriminators"])


def test_scenario_j_latent_risk_when_zero_burn(config: ConfigBundle, store, clock) -> None:
    b = load_bundle("J")
    ev = EvidenceSet(
        metrics=list(b.counters),
        logs=list(b.log_lines),
        spans=list(b.trace_spans),
        changes=list(b.change_events),
    )
    clock.set(b.clock_time())

    class _Obs:
        name = "observe"

        def run(self, ctx):
            return StageResult(
                scratch={
                    "evidence_set": ev,
                    "sli_result": SliResult(
                        service="payments-api",
                        good=30000,
                        total=30000,
                        sli=1.0,
                        error_rate=0.0,
                        single_window_burn=0.0,
                        budget=BudgetStatus(total=259200, consumed=0, remaining=259200, consumed_pct=0.0),
                        config_snapshot_id=config.snapshot_id,
                    ),
                    "context": b.context.model_dump(),
                    "window_start": b.window.start,
                    "window_end": b.window.end,
                }
            )

    ports = Ports(audit_store=store, clock=clock)
    ended = PipelineRunner({"observe": _Obs(), "attribute": AttributeStage()}).run(
        PipelineContext("RUN-JTEST001", ports, config)
    )
    assert isinstance(ended, ChainEnded) and "latent risk" in ended.reason


def test_scenario_k_lists_all_four_sources(config: ConfigBundle, store, clock) -> None:
    _run_attribute_on_bundle(config, store, clock, "K")
    evs = store.read_type("cause_attributed") + store.read_type("cause_declined")
    assert evs
    assert set(evs[0].payload["sources_searched"]) == {"git", "gitops", "k8s_audit", "feature_flag"}


def test_scenario_l_exonerates_mesh_names_upstream_db_pool(config: ConfigBundle, store, clock) -> None:
    _run_attribute_on_bundle(config, store, clock, "L")
    ev = store.read_type("cause_attributed")[0]
    attr = ev.payload["attribution"]
    assert attr["object_kind"] == "UpstreamDependency"
    assert "ledger-service-db-pool" in attr["object_name"]
    assert any("mesh config exonerated" in r["why"].lower() for r in attr["ruled_out"])


def test_scenario_n_latency_only_gray_failure(config: ConfigBundle, store, clock) -> None:
    _run_attribute_on_bundle(config, store, clock, "N", error_rate=0.0, burn=0.0)
    ev = store.read_type("cause_attributed")[0]
    assert ev.payload["attribution"]["mechanism"] == "latency_degradation"


def test_scenario_o_groups_alert_storm_into_one_incident(config: ConfigBundle) -> None:
    t0 = datetime(2026, 12, 3, 2, 4, 0, tzinfo=UTC)
    alerts = [ServiceAlert(service=f"svc-{i}", ts=t0, upstream="ledger-service") for i in range(15)]
    groups = group_alert_storm(
        alerts,
        window_seconds=config.slo.grouping.alert_storm_window_seconds,
        context={"edge_path": ["gateway-edge", "payments-api", "ledger-service"]},
    )
    assert len(groups) == 1
    assert len(groups[0].alerts) == 15


def test_scenario_p_blind_spot_insufficient_needs_review(config: ConfigBundle, store, clock) -> None:
    _run_attribute_on_bundle(config, store, clock, "P")
    declined = store.read_type("cause_declined")[0]
    missing_str = " ".join(declined.payload["needs_review"]["missing"]).lower()
    assert "trace spans" in missing_str and "git history" in missing_str


def test_part2_variants(config: ConfigBundle, store, clock) -> None:
    # 1. stats-missing
    _run_attribute_on_bundle(config, store, clock, "I", variant="stats-missing")
    ev_sm = store.read_type("cause_attributed")[0]
    assert "not in proxyStatsMatcher" in ev_sm.payload["attribution"]["support_text"] or any(
        "proxyStatsMatcher" in u for u in ev_sm.payload["attribution"]["unknowns"]
    )

    # 2. http2: http2MaxRequests wins, tcp.maxConnections in same commit RULED_OUT
    store2 = type(store)()
    _run_attribute_on_bundle(config, store2, clock, "I", variant="http2")
    ev_h2 = store2.read_type("cause_attributed")[0]
    assert ev_h2.payload["attribution"]["mechanism"] == "h2_active_overflow"
    assert any("http2MaxRequests" in f["field"] for f in ev_h2.payload["attribution"]["fields"])
    assert any("maxConnections" in r["what"] for r in ev_h2.payload["attribution"]["ruled_out"])

    # 3. ambient-waypoint
    store3 = type(store)()
    _run_attribute_on_bundle(config, store3, clock, "I", variant="ambient-waypoint")
    ev_aw = store3.read_type("cause_attributed")[0]
    assert any("waypoint" in d for d in ev_aw.payload["discriminators"])

    # 4. outlier-partial vs outlier-full
    store4 = type(store)()
    _run_attribute_on_bundle(config, store4, clock, "I", variant="outlier-partial", error_rate=0.0, burn=0.0)
    assert (
        store4.read_type("cause_attributed")[0].payload["attribution"]["mechanism"]
        == "outlier_partial_ejection"
    )

    store5 = type(store)()
    _run_attribute_on_bundle(config, store5, clock, "I", variant="outlier-full")
    assert (
        store5.read_type("cause_attributed")[0].payload["attribution"]["mechanism"] == "outlier_full_ejection"
    )

    # 5. authorship-ambiguity: k8s_audit kubectl edit by human wins, bot/squash/unsigned ruled out
    store6 = type(store)()
    _run_attribute_on_bundle(config, store6, clock, "I", variant="authorship-ambiguity")
    ev_aa = store6.read_type("cause_attributed")[0]
    assert ev_aa.payload["attribution"]["change_event"]["source"] == "k8s_audit"
    assert "nadia.islam" in ev_aa.payload["attribution"]["change_event"]["author"]


def test_track2_api_correction_reuse_calibration_and_pir(
    config: ConfigBundle, store, clock, monkeypatch
) -> None:
    from adapters.changes.fixture_changes import FixtureChangeAdapter

    app_ = wiring.App(
        config=config,
        ports=Ports(
            audit_store=store,
            clock=clock,
            reasoning=RulesReasoningAdapter(config),
            changes=FixtureChangeAdapter(config, audit_store=store),
        ),
        choices=config.adapters.port_choices(),
    )
    monkeypatch.setattr(wiring, "_app", app_)
    client = TestClient(create_app())

    iid1, _, _ = _run_attribute_on_bundle(config, store, clock, "I")

    # Court, Blast, Trajectory, PIR endpoints return 200
    assert client.get(f"/incidents/{iid1}/court").status_code == 200
    assert client.get(f"/incidents/{iid1}/attribution/detail").status_code == 200
    assert client.get(f"/incidents/{iid1}/blast-radius").status_code == 200
    assert client.get(f"/incidents/{iid1}/trajectory").status_code == 200
    pir = client.get(f"/incidents/{iid1}/pir")
    assert pir.status_code == 200 and "Post-Incident Review" in pir.text and "BST" in pir.text

    # Role guard & validation on POST /attribution
    assert (
        client.post(
            f"/incidents/{iid1}/attribution",
            json={"decision": "confirm"},
            headers={"X-DuiPata-Role": "sre-oncall"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/incidents/INC-NOPE00/attribution",
            json={"decision": "confirm"},
            headers={"X-DuiPata-Role": "service-owner"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/incidents/{iid1}/attribution",
            json={"decision": "correct", "rationale": ""},
            headers={"X-DuiPata-Role": "service-owner"},
        ).status_code
        == 422
    )

    # Record a correction for pending_queue_overflow|DestinationRule|...
    corr_resp = client.post(
        f"/incidents/{iid1}/attribution",
        json={
            "decision": "correct",
            "object_kind": "DestinationRule",
            "object_name": "ledger-service",
            "field": "trafficPolicy.connectionPool.http.http1MaxPendingRequests",
            "mechanism": "pending_queue_overflow",
            "rationale": "Prefer pending limit field on DestinationRule",
        },
        headers={"X-DuiPata-Role": "service-owner", "X-DuiPata-Actor": "owner-demo"},
    )
    assert corr_resp.status_code == 200

    # Replay a reseeded/second I incident -> reused_corrections cites the earlier correction!
    _run_attribute_on_bundle(config, store, clock, "I")
    latest_attr = store.read_type("cause_attributed")[0]
    assert latest_attr.payload["reused_corrections"]
    assert "reused correction" in latest_attr.payload["reused_corrections"][0]

    cal = client.get("/calibration")
    assert cal.status_code == 200
    assert "public oracle" in (cal.json()["note"] or "")

    # Agent enqueue + worker run + takeover + changes/revisions
    enq = client.post(f"/incidents/{iid1}/agent/run")
    assert enq.status_code == 200 and enq.json()["queued"] is True
    for row in store.outbox_claim("test-worker"):
        if row["kind"] == "run_agent":
            run_agent(row, app_)
            store.outbox_done(row["id"])
    assert len(client.get(f"/incidents/{iid1}/trajectory").json()) >= 1
    tk = client.post(f"/incidents/{iid1}/agent/takeover", json={"reason": "human check"})
    assert tk.status_code == 200 and tk.json()["taken_over"] is True
    assert client.get("/changes").status_code == 200
    assert client.get("/revisions").status_code == 200
