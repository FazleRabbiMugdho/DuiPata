"""R13: DuiPata observes itself: spans per stage, llm.call, metrics series, alerts through the API, health, blind state."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

import wiring
from adapters.fixtures.loader import load_bundle
from api import health_checks
from api.main import create_app
from core.events import make_event
from core.models.ids import new_run_id
from core.pipeline import PipelineContext, PipelineRunner, Ports
from observability import metrics, otel


@pytest.fixture()
def spans():
    exp = InMemorySpanExporter()
    otel.configure(exp, simple=True)
    yield exp
    exp.clear()


def test_every_stage_gets_a_span_with_its_attributes(config, spans) -> None:
    app = wiring.build_app(config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    ctx = PipelineContext(run_id=new_run_id(), ports=app.ports, config=app.config)
    ctx.scratch["bundle"] = load_bundle("A")
    st = wiring.build_stages()
    runner = otel.instrument_runner(PipelineRunner({k: st[k] for k in ("collect", "observe", "correlate")}))
    runner.run(ctx)
    got = {s.name: s for s in spans.get_finished_spans()}
    assert {"stage.collect", "stage.observe", "stage.correlate"} <= set(got)
    obs = got["stage.observe"].attributes
    assert (
        obs["run_id"] == ctx.run_id
        and obs["incident_id"] == ctx.incident_id
        and obs["stage"] == "observe"
        and obs["outcome"] == "ok"
    )
    assert metrics.STAGE_DURATION.labels("observe")._sum.get() > 0  # noqa: SLF001
    root = got["pipeline.run"]
    assert all(
        got[f"stage.{n}"].parent.span_id == root.context.span_id for n in ("collect", "observe", "correlate")
    )  # one trace per run
    assert root.attributes["outcome"] == "complete" and root.attributes["incident_id"] == ctx.incident_id
    port_spans = [s for s in spans.get_finished_spans() if s.name.startswith("port.")]
    assert port_spans and all(s.parent is not None for s in port_spans)  # port calls hang under a stage


def test_a_reasoning_call_is_an_llm_call_span_with_model_tokens_and_outcome(spans) -> None:
    class Rules:
        def propose_attribution(self, payload):
            class Out:
                model, tokens_in, tokens_out, text = "qwen3:8b", 120, 30, "{}"

            return Out()

    port = otel.wrap_port("reasoning", "llm", Rules())
    before = metrics.LLM_CALLS.labels("llm", "ok")._value.get()  # noqa: SLF001
    port.propose_attribution({})
    sp = next(s for s in spans.get_finished_spans() if s.name == "llm.call")
    a = sp.attributes
    assert (a["adapter"], a["model"], a["tokens_in"], a["tokens_out"], a["outcome"]) == (
        "llm",
        "qwen3:8b",
        120,
        30,
        "ok",
    )
    assert metrics.LLM_CALLS.labels("llm", "ok")._value.get() == before + 1  # noqa: SLF001


def test_a_failing_port_call_records_the_error_and_the_exception(spans) -> None:
    class Boom:
        def query(self, *a):
            raise RuntimeError("loki down")

    with pytest.raises(RuntimeError):
        otel.wrap_port("logs", "loki", Boom()).query()
    sp = next(s for s in spans.get_finished_spans() if s.name == "port.logs.query")
    assert sp.attributes["outcome"] == "error" and sp.events and sp.status.status_code.name == "ERROR"


def test_agent_tools_get_their_own_span_name(spans) -> None:
    with otel.agent_tool_span("query_metrics"):
        pass
    assert any(s.name == "agent.tool.query_metrics" for s in spans.get_finished_spans())


def test_audit_store_and_clock_are_not_spanned(store) -> None:
    assert (
        otel.wrap_port("audit_store", "postgres", store) is store
        and otel.wrap_port("clock", "fixture", object()) is not None
    )


def test_json_logs_carry_the_trace_and_span_ids(spans) -> None:
    import json
    import logging

    rec = logging.LogRecord("duipata", logging.INFO, "f", 1, "hello %s", ("x",), None)
    with otel.tracer().start_as_current_span("t"):
        out = json.loads(otel.JsonFormatter().format(rec))
    assert (
        out["msg"] == "hello x"
        and len(out["trace_id"]) == 32
        and len(out["span_id"]) == 16
        and out["level"] == "INFO"
    )


@pytest.fixture()
def api(config, store, clock, monkeypatch):
    app = wiring.App(
        config=config,
        ports=Ports(
            audit_store=store,
            clock=clock,
            metrics=wiring.build_app(config, overrides={"audit_store": "sqlite_test"}).ports.metrics,
        ),
        choices=config.adapters.port_choices(),
    )
    app.ports.metrics.store = store  # fixture adapter reads the same store
    monkeypatch.setattr(wiring, "_app", app)
    from api import t1_service

    t1_service._CACHE.clear()
    t1_service._OBS_CACHE.clear()
    return app, TestClient(create_app())


def heartbeat(store, ago=1.0):
    store.platform_state_set(
        "worker_heartbeat", {"instance": "w", "ts": (datetime.now(UTC) - timedelta(seconds=ago)).isoformat()}
    )


def test_metrics_endpoint_exposes_every_listed_series(api) -> None:
    app, c = api
    heartbeat(app.ports.audit_store)
    c.get("/ready")
    text = c.get("/metrics").text
    for name in (
        "duipata_http_requests_total",
        "duipata_http_request_duration_seconds",
        "duipata_stage_duration_seconds",
        "duipata_outbox_depth",
        "duipata_outbox_oldest_age_seconds",
        "duipata_actions_total",
        "duipata_agent_steps_total",
        "duipata_llm_calls_total",
        "duipata_sli_burn",
        "duipata_worker_heartbeat_timestamp",
        "duipata_self_heal_reverts_total",
        "duipata_query_load_total",
    ):
        assert name in text, name
    assert (
        'route="/ready"' in text
        and "/metrics" not in text.split("duipata_http_requests_total")[1].split("# HELP")[0]
    )


def test_burn_gauge_follows_the_latest_run(api) -> None:
    from adapters.fixtures.loader import load_bundle
    from core.collect.ingest import ingest

    app, c = api
    ingest(app.ports.audit_store, new_run_id(), load_bundle("A"))
    text = c.get("/metrics").text
    assert 'duipata_sli_burn{service="payments-api",window="5m"} 142.0' in text


def test_alerts_endpoint_lists_the_three_alerts_and_the_watchdog_with_conditions(api) -> None:
    app, c = api
    heartbeat(app.ports.audit_store)
    j = {a["id"]: a for a in c.get("/alerts").json()}
    assert set(j) == {"DuiPataBurnPage", "DuiPataWorkerStalled", "DuiPataSelfHealRevert", "DuiPataWatchdog"}
    assert j["DuiPataWatchdog"]["state"] == "firing" and j["DuiPataWorkerStalled"]["state"] == "ok"
    for a in j.values():
        assert a["condition"] and a["recovery"] and a["window"]


def test_burn_page_fires_for_a_burning_run_and_clears_when_the_run_recovers(api) -> None:
    from adapters.fixtures.loader import load_bundle
    from api import t1_service
    from core.collect.ingest import ingest

    app, c = api
    store = app.ports.audit_store
    heartbeat(store)
    ingest(store, new_run_id(), load_bundle("A"))
    a = {x["id"]: x for x in c.get("/alerts").json()}
    assert a["DuiPataBurnPage"]["state"] == "firing" and a["DuiPataBurnPage"]["value"]["burn_5m"] == 142.0
    fired = [
        e
        for e in store.read("platform")
        if e.type == "alert_fired" and e.payload["alert"] == "DuiPataBurnPage"
    ]
    assert len(fired) == 1 and fired[0].payload["window"] == "1h and 5m" and fired[0].payload["evidence_ids"]
    c.get("/alerts")
    assert (
        len(
            [
                e
                for e in store.read("platform")
                if e.type == "alert_fired" and e.payload["alert"] == "DuiPataBurnPage"
            ]
        )
        == 1
    )  # no duplicate while firing
    ingest(store, new_run_id(), load_bundle("E"))  # the latest run is now healthy (0.4x)
    t1_service._OBS_CACHE.clear()
    a = {x["id"]: x for x in c.get("/alerts").json()}
    assert a["DuiPataBurnPage"]["state"] == "ok"
    cleared = [e for e in store.read("platform") if e.type == "alert_cleared"]
    assert cleared and cleared[0].payload["cleared_by"].startswith("burn(5m) <")


def test_worker_stalled_fires_within_45_seconds_of_the_worker_stopping_and_clears_on_restart(api) -> None:
    app, c = api
    store = app.ports.audit_store
    t0 = datetime.now(UTC)
    heartbeat(store, ago=20)  # the worker stopped 20 s ago
    health_checks.evaluate_alerts(app, t0)
    assert store.platform_state_get("alert:DuiPataWorkerStalled")["state"] == "pending"
    heartbeat(store, ago=46)
    health_checks.evaluate_alerts(app, t0 + timedelta(seconds=26))
    assert store.platform_state_get("alert:DuiPataWorkerStalled")["state"] == "firing"
    assert any(
        e.type == "alert_fired" and e.payload["alert"] == "DuiPataWorkerStalled"
        for e in store.read("platform")
    )
    heartbeat(store, ago=1)
    health_checks.evaluate_alerts(app, t0 + timedelta(seconds=41))
    assert store.platform_state_get("alert:DuiPataWorkerStalled")["state"] == "ok"
    assert any(
        e.type == "alert_cleared" and e.payload["alert"] == "DuiPataWorkerStalled"
        for e in store.read("platform")
    )


def test_self_heal_revert_alert_follows_the_event_and_two_evaluators_write_one_fired_event(api) -> None:
    app, c = api
    store = app.ports.audit_store
    heartbeat(store)
    store.append(
        "incident:INC-AAAAAA",
        [
            make_event(
                "self_heal_reverted",
                "incident:INC-AAAAAA",
                {"incident_id": "INC-AAAAAA", "controller": "argocd"},
            )
        ],
        expected_seq=0,
    )
    now = datetime.now(UTC)
    health_checks.evaluate_alerts(app, now)
    store.platform_state_set(
        "alert:DuiPataSelfHealRevert", {}
    )  # a second evaluator that has not seen the state yet
    health_checks.evaluate_alerts(app, now)
    fired = [
        e
        for e in store.read("platform")
        if e.type == "alert_fired" and e.payload["alert"] == "DuiPataSelfHealRevert"
    ]
    assert (
        len(fired) == 1
    )  # the same instant gives the same episode key, so the second evaluator writes nothing
    keys = {e.payload["alert"] for e in fired}
    assert keys == {"DuiPataSelfHealRevert"}


def test_platform_health_reports_every_14b_field(api) -> None:
    from adapters.fixtures.loader import load_bundle
    from core.collect.ingest import ingest

    app, c = api
    store = app.ports.audit_store
    heartbeat(store)
    ingest(store, new_run_id(), load_bundle("B"))
    for _ in range(5):
        c.get("/ready")
    health_checks.flush_own_stats(store, "api1")
    j = c.get("/platform/health").json()
    s = j["services"][0]
    assert (
        s["service"] == "payments-api"
        and s["user_visible_error_rate"] > 0
        and "5m" in s["burn"]
        and s["excluded_by_rule"]["canary-route"] == 4_242
    )
    assert (
        j["worker"]["heartbeat_age_s"] < 5
        and "queue_depth" in j["worker"]
        and set(j["worker"]["actions"]) == {"action_executed", "action_refused", "action_replayed"}
    )
    assert (
        j["own"]["requests"] >= 5
        and "histogram" not in j["own"]["method"]
        and "p50/p95" in j["own"]["method"]
        and j["own"]["slo_met"] in (True, False)
    )
    assert (
        j["llm"]["breaker"] in ("closed", "open", "half_open")
        and j["instances_seen"][0]["instance"] == "api1"
    )
    assert {a["id"] for a in j["alerts"]} >= {"DuiPataWatchdog"}


def test_monitoring_blind_is_set_when_prometheus_is_unreachable_and_clears_when_it_returns(
    api, monkeypatch
) -> None:
    import httpx

    app, _ = api
    monkeypatch.setenv("DUIPATA_EXPECT_PROMETHEUS", "1")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("refused")))
    b = health_checks.check_blind(app)
    assert b and b["reason"] == "Prometheus unreachable"

    class R:
        def json(self):
            return {"data": {"result": [{"metric": {"alertname": "DuiPataWatchdog"}}]}}

    monkeypatch.setattr(httpx, "get", lambda *a, **k: R())
    assert (
        health_checks.check_blind(app) is None
        and app.ports.audit_store.platform_state_get("monitoring_blind") is None
    )


def test_a_prometheus_without_the_watchdog_is_also_blind(api, monkeypatch) -> None:
    import httpx

    app, _ = api
    monkeypatch.setenv("DUIPATA_EXPECT_PROMETHEUS", "1")

    class R:
        def json(self):
            return {"data": {"result": []}}

    monkeypatch.setattr(httpx, "get", lambda *a, **k: R())
    assert "watchdog" in health_checks.check_blind(app)["reason"].lower()


def test_blind_is_not_evaluated_unless_prometheus_is_expected(api) -> None:
    assert health_checks.check_blind(api[0]) is None


def test_a_chain_that_ends_marks_the_stage_and_the_run_with_the_reason(config, spans) -> None:
    from core.pipeline import StubStage

    app = wiring.build_app(config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    ctx = PipelineContext(run_id=new_run_id(), ports=app.ports, config=app.config)
    ctx.scratch["bundle"] = load_bundle("A")
    stages = {**wiring.build_stages(), "attribute": StubStage("attribute")}
    runner = otel.instrument_runner(PipelineRunner(stages))
    runner.run(ctx)
    got = {s.name: s for s in spans.get_finished_spans()}
    assert (
        got["stage.attribute"].attributes["outcome"] == "chain_ended"
        and got["stage.attribute"].attributes["chain_ended_reason"] == "stage not built yet"
    )
    assert got["pipeline.run"].attributes["chain_ended_stage"] == "attribute"


def test_a_501_not_built_is_not_an_own_slo_failure_but_a_500_is() -> None:
    from observability.metrics import OwnStats

    o = OwnStats()
    for code in (200, 200, 501, 501, 500, 503):
        o.add(0.01, code)
    assert o.summary()["errors_5xx"] == 2
