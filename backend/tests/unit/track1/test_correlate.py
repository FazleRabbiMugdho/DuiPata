from __future__ import annotations

import copy
from datetime import datetime

import pytest

from core.correlate.joins import correlate
from core.correlate.normalise import callee_of, normalise_service, same_entity


def evidence(w, cap=None, cfg=None):
    meta = w.store.platform_state_get(f"run_meta:{w.run_id}")
    return correlate(
        ports=w.app.ports,
        run_id=w.run_id,
        service="payments-api",
        start=datetime.fromisoformat(meta["window_start"]),
        end=datetime.fromisoformat(meta["window_end"]),
        cfg=cfg or w.app.config,
        context=meta["context"],
        cap=cap,
    )


def test_a_has_metric_log_and_span_evidence_each_with_an_openable_query(make_world) -> None:
    r = evidence(make_world("A"))
    ev = r.evidence
    assert ev.metrics and ev.logs and ev.spans
    assert (
        {x.kind for x in r.refs} >= {"metric", "log", "span"}
        and all(x.query for x in r.refs)
        and all(x.label == "measured" for x in r.refs)
    )
    names = {m.name for m in ev.metrics}
    assert {"envoy_cluster_upstream_cx_overflow", "envoy_cluster_upstream_rq_pending_overflow"} <= names
    assert any("upstream_rq_pending_overflow" in q for q in ev.query_log) and ev.query_log


def test_ids_are_the_fixture_ids_not_rewritten(make_world) -> None:
    w = make_world("A")
    r = evidence(w)
    assert {x.id for x in r.refs} >= {
        m.id for m in w.bundle.metric_series if m.name == "envoy_cluster_upstream_cx_overflow"
    }
    assert {ln.id for ln in r.evidence.logs} == {ln.id for ln in w.bundle.log_lines}


def test_corrected_a_logs_carry_response_flags_uo_and_reporter_source(make_world) -> None:
    logs = {ln.id: ln for ln in evidence(make_world("A", "corrected")).evidence.logs}
    uo = [ln for ln in logs.values() if ln.attributes.get("response_flags") == "UO"]
    assert uo and all(ln.attributes.get("reporter") == "source" for ln in uo)


def test_missing_callee_server_span_is_kept_as_evidence_and_as_a_gap(make_world) -> None:
    r = evidence(make_world("A"))
    assert (
        len(r.callee_missing_spans) == 1
        and r.callee_missing_spans[0].service == "payments-api"
        and r.callee_missing_spans[0].kind == "CLIENT"
    )
    assert any(x.id == r.callee_missing_spans[0].id for x in r.refs)  # evidence, not only a gap
    g = next(g for g in r.evidence.gaps if g.kind == "callee_server_span_missing")
    assert "callee SERVER span missing" in g.why and "UO" in g.why


def test_failed_joins_are_gaps(make_world) -> None:
    kinds = {g.kind for g in evidence(make_world("A")).evidence.gaps}
    assert "log_without_spans" in kinds  # LOG-A2 names a trace with no spans
    assert "signal_absent" in kinds  # counters the fixture does not carry are named, not zero


def test_absent_counters_are_gaps_never_zero_series(make_world) -> None:
    r = evidence(make_world("A"))
    absent = [g for g in r.evidence.gaps if g.kind == "signal_absent"]
    assert absent and all("zero" in g.why or "proxyStatsMatcher" in g.why for g in absent)
    assert not any(m.name in {g.what.split()[0] for g in absent} for m in r.evidence.metrics)


def test_the_query_budget_caps_and_records_the_stop(make_world) -> None:
    r = evidence(make_world("A"), cap=3)
    assert len(r.query_entries) == 3
    assert any(g.kind == "query_budget" and "query budget reached" in g.what for g in r.evidence.gaps)
    assert len([g for g in r.evidence.gaps if g.kind == "query_budget"]) == 1


def test_the_cap_comes_from_agent_yaml_by_default(make_world, config) -> None:
    cfg = copy.deepcopy(config)
    cfg.agent.budgets.max_queries_per_cycle = 2
    w = make_world("A", cfg=cfg)
    assert len(evidence(w, cfg=cfg).query_entries) == 2


def test_a_failing_source_is_a_gap_not_a_crash(make_world) -> None:
    w = make_world("A")

    class Boom:
        def query(self, *a, **k):
            raise RuntimeError("loki down")

    w.app.ports.logs = Boom()
    r = evidence(w)
    assert (
        any(g.kind == "query_failed" and "loki down" in g.why for g in r.evidence.gaps) and r.evidence.metrics
    )


def test_fx_rates_cache_never_appears_in_a_evidence_for_ledger(make_world) -> None:
    r = evidence(make_world("A"))
    blob = " ".join(
        [
            *(m.model_dump_json() for m in r.evidence.metrics),
            *(ln.model_dump_json() for ln in r.evidence.logs),
            *(s.model_dump_json() for s in r.evidence.spans),
        ]
    )
    assert "fx-rates-cache" not in blob


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("ledger-service", "Ledger_Service", True),
        ("fx-rates-service", "fx-rates-cache", False),
        ("fx-rates", "fx-rates-cache", False),
    ],
)
def test_identity_is_exact_after_normalisation(a, b, same) -> None:
    assert same_entity(a, b) is same


def test_callee_comes_from_the_span_attributes() -> None:
    assert callee_of({"server.address": "ledger-service"}) == "ledger-service"
    assert (
        callee_of({"upstream_cluster": "outbound|8080||kyc-service.payments.svc.cluster.local"})
        == "kyc-service"
    )
    assert callee_of({}) is None and normalise_service(None) is None


def test_correlate_stage_records_counts_gaps_and_queries(make_world, config) -> None:
    import wiring
    from adapters.fixtures.loader import load_bundle
    from core.models.ids import new_run_id
    from core.pipeline import PipelineContext, PipelineRunner

    app = wiring.build_app(config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    ctx = PipelineContext(run_id=new_run_id(), ports=app.ports, config=app.config)
    ctx.scratch["bundle"] = load_bundle("A")
    st = wiring.build_stages()
    PipelineRunner({k: st[k] for k in ("collect", "observe", "correlate")}).run(ctx)
    ev = [
        e for e in app.ports.audit_store.read(f"incident:{ctx.incident_id}") if e.type == "evidence_collected"
    ][0]
    assert (
        ev.payload["counts"]["spans"] == 5
        and ev.payload["queries"]
        and ev.payload["gaps"]
        and ev.payload["callee_missing"]
    )
    assert ctx.scratch["evidence"].metrics and ctx.scratch["evidence_refs"]
