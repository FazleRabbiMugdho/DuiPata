from __future__ import annotations

import pytest
import yaml
from fastapi.testclient import TestClient

import wiring
from adapters.fixtures.loader import load_bundle
from api import t1_service
from api.main import create_app
from core.models.ids import new_run_id
from core.pipeline import PipelineContext, PipelineRunner


@pytest.fixture()
def env(config, monkeypatch, tmp_path):
    app = wiring.build_app(config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    monkeypatch.setattr(wiring, "_app", app)
    t1_service._CACHE.clear()
    monkeypatch.setattr(wiring, "config_dir", lambda: tmp_path)
    return app, TestClient(create_app())


def replay(app, scenario="A", reading="corrected"):
    ctx = PipelineContext(run_id=new_run_id(), ports=app.ports, config=app.config)
    ctx.scratch["bundle"] = load_bundle(scenario, reading)
    stages = wiring.build_stages()
    PipelineRunner({k: stages[k] for k in ("collect", "observe")}).run(ctx)
    return ctx


def test_sli_endpoint_returns_the_oracle(env) -> None:
    app, c = env
    ctx = replay(app)
    r = c.get("/sli/payments-api", params={"run_id": ctx.run_id})
    assert r.status_code == 200
    j = r.json()
    assert (
        j["single_window_burn"] == 142.0
        and j["budget"]["consumed_pct"] == 1.64
        and j["config_snapshot_id"].startswith("CFG-SNAP-")
        and j["evidence_label"] == "measured"
    )


def test_latest_run_is_the_default_and_unknown_service_is_404(env) -> None:
    app, c = env
    assert c.get("/sli/payments-api").json()["error"] == "NOT_FOUND"
    replay(app)
    assert c.get("/sli/payments-api").status_code == 200
    r = c.get("/sli/nope")
    assert r.status_code == 404 and r.json()["detail"]["kind"] == "service"


def test_objective_override_previews_without_saving(env) -> None:
    app, c = env
    replay(app)
    j = c.get("/sli/payments-api", params={"objective": 0.99}).json()
    assert j["single_window_burn"] == 14.2 and [t["fired"] for t in j["tiers"]] == [False, True, True, True]
    assert c.get("/sli/payments-api").json()["single_window_burn"] == 142.0  # not saved


def test_put_slo_recomputes_open_incidents_without_reingesting(env) -> None:
    app, c = env
    ctx = replay(app)
    store = app.ports.audit_store
    rows_before = (len(store.req[ctx.run_id]), sum(len(v) for v in store.obs.values()))
    doc = yaml.safe_load(c.get("/slo").json()["yaml"])
    doc["services"]["payments-api"]["objective"] = 0.99
    r = c.put(
        "/slo",
        json={"yaml": yaml.safe_dump(doc), "rationale": "preview"},
        headers={"X-DuiPata-Role": "platform-engineer"},
    )
    assert r.status_code == 200 and r.json()["recomputed_incidents"] == [ctx.incident_id]
    assert (len(store.req[ctx.run_id]), sum(len(v) for v in store.obs.values())) == rows_before
    ev = [e for e in store.read(f"incident:{ctx.incident_id}") if e.type == "indicator_computed"][-1]
    assert (
        ev.payload["sli"]["single_window_burn"] == 14.2 and ev.config_snapshot_id == r.json()["snapshot_id"]
    )
    j = c.get("/sli/payments-api").json()
    assert j["single_window_burn"] == 14.2 and [t["fired"] for t in j["tiers"]][:2] == [False, True]
    assert c.get("/slo").json()["config"]["services"]["payments-api"]["objective"] == 0.99


def test_put_slo_is_platform_engineer_only_and_validates(env) -> None:
    app, c = env
    replay(app)
    body = {"yaml": c.get("/slo").json()["yaml"]}
    assert c.put("/slo", json=body).status_code == 403
    r = c.put("/slo", json={"yaml": "services: nope"}, headers={"X-DuiPata-Role": "platform-engineer"})
    assert r.status_code == 422 and r.json()["error"] == "VALIDATION_FAILED"
    assert (
        c.get("/slo").json()["config"]["services"]["payments-api"]["objective"] == 0.999
    )  # nothing was saved


def test_reading_toggle_collects_the_other_reading_once(env) -> None:
    app, c = env
    ctx = replay(app, "B", "corrected")
    a = c.get("/sli/payments-api", params={"run_id": ctx.run_id, "reading": "part1"}).json()
    assert a["reading"] == "part1" and a["single_window_burn"] == 7.0
    n = len(app.ports.audit_store.req)
    b = c.get("/sli/payments-api", params={"run_id": ctx.run_id, "reading": "part1"}).json()
    assert len(app.ports.audit_store.req) == n and b == a
    assert (
        c.get("/sli/payments-api", params={"run_id": ctx.run_id, "reading": "corrected"}).json()[
            "single_window_burn"
        ]
        == 0.7
    )


def test_services_and_observations(env) -> None:
    app, c = env
    ctx = replay(app)
    svcs = {s["name"]: s for s in c.get("/services").json()}
    assert (
        svcs["payments-api"]["objective"] == 0.999
        and svcs["fx-rates-cache"]["edge_path"] is False
        and svcs["ledger-service"]["owner"] == "TEAM-LEDGER"
    )
    page = c.get("/observations", params={"run_id": ctx.run_id, "kind": "request", "limit": 3}).json()
    assert len(page["items"]) == 3 and page["next_offset"] == 3 and page["items"][0]["id"] == "REQ-00001"
    assert c.get("/observations", params={"run_id": ctx.run_id, "kind": "metric", "limit": 50}).json()[
        "items"
    ]
    assert c.get("/observations", params={"run_id": "RUN-AAAAAAAA"}).status_code == 404


def test_telemetry_query_returns_rows_and_the_real_query_text(env) -> None:
    app, c = env
    ctx = replay(app)
    r = c.post(
        "/telemetry/query",
        json={
            "port": "metrics",
            "query": "name=envoy_cluster_upstream_rq_pending_overflow",
            "run_id": ctx.run_id,
        },
    )
    j = r.json()
    assert r.status_code == 200 and j["count"] == 1 and j["rows"][0]["points"][0]["value"] == 4260.0
    assert (
        j["query_text"].startswith("sum(envoy_cluster_upstream_rq_pending_overflow") and j["duration_ms"] >= 0
    )
    logs = c.post(
        "/telemetry/query", json={"port": "logs", "query": "response_flags=UO", "run_id": ctx.run_id}
    ).json()
    assert logs["count"] == 2 and "response_flags" in logs["query_text"]
    spans = c.post("/telemetry/query", json={"port": "traces", "query": '{"kind": "CLIENT"}'}).json()
    assert spans["count"] == 2 and "kind=client" in spans["query_text"]


def test_telemetry_query_rejects_nonsense(env) -> None:
    app, c = env
    replay(app)
    r = c.post("/telemetry/query", json={"port": "metrics", "query": "not a pair"})
    assert r.status_code == 422 and r.json()["error"] == "VALIDATION_FAILED"
    assert (
        c.post(
            "/telemetry/query", json={"port": "metrics", "query": "name=x", "run_id": "RUN-AAAAAAAA"}
        ).status_code
        == 404
    )


def test_sources_are_ok_for_the_fixture_adapters(env) -> None:
    _, c = env
    j = c.get("/sources").json()
    assert [s["name"] for s in j] == ["metrics", "logs", "traces", "changes"] and {
        s["status"] for s in j
    } == {"OK"}


def test_a_query_printed_by_the_platform_runs_as_shown(env) -> None:
    """Evidence links show PromQL/LogQL/TraceQL text; pasting it into the explorer returns the same rows."""
    app, c = env
    ctx = replay(app)
    for port, q in (
        ("metrics", "name=http_requests_errors_total label.service=payments-api"),
        ("logs", "response_flags=UO"),
        ("traces", '{"kind": "CLIENT"}'),
    ):
        first = c.post("/telemetry/query", json={"port": port, "query": q, "run_id": ctx.run_id}).json()
        again = c.post(
            "/telemetry/query", json={"port": port, "query": first["query_text"], "run_id": ctx.run_id}
        )
        assert again.status_code == 200, (port, first["query_text"], again.text)
        assert [r["id"] for r in again.json()["rows"]] == [r["id"] for r in first["rows"]] and first[
            "count"
        ] > 0


def test_exports_parse_and_describe_the_four_tiers(env) -> None:
    import yaml

    app, c = env
    os_ = c.get("/export/openslo/payments-api")
    assert os_.status_code == 200 and os_.headers["content-type"].startswith("application/yaml")
    doc = yaml.safe_load(os_.text)
    assert (
        doc["apiVersion"] == "openslo/v1"
        and doc["kind"] == "SLO"
        and doc["spec"]["budgetingMethod"] == "Occurrences"
    )
    assert (
        doc["spec"]["objectives"][0]["target"] == 0.999 and doc["spec"]["timeWindow"][0]["duration"] == "30d"
    )
    assert "ratioMetric" in doc["spec"]["indicator"]["spec"]
    rules = yaml.safe_load(c.get("/export/prometheus-rules/payments-api").text)
    alerts = [r for g in rules["groups"] for r in g["rules"] if "alert" in r]
    recs = [r for g in rules["groups"] for r in g["rules"] if "record" in r]
    assert (
        len(alerts) == 4
        and {r["labels"]["severity"] for r in alerts} == {"page", "ticket"}
        and len(recs) == 7
    )
    assert " and " in alerts[0]["expr"] and "14.4" in alerts[0]["expr"]
    assert c.get("/export/openslo/nope").status_code == 404


def test_timeslices_export_names_the_slice_target(env) -> None:
    import yaml

    from core.config import with_slo

    app, c = env
    doc = yaml.safe_load(app.config.snapshots["slo"].yaml)
    doc["services"]["payments-api"]["budgeting_method"] = "timeslices"
    t1_service.save_slo(app, yaml.safe_dump(doc), "platform-demo", "platform-engineer")
    o = yaml.safe_load(c.get("/export/openslo/payments-api").text)
    assert (
        o["spec"]["budgetingMethod"] == "Timeslices"
        and o["spec"]["objectives"][0]["timeSliceTarget"] == 0.999
    )
    _ = with_slo


def test_advanced_endpoint_serves_the_72h_findings(env) -> None:
    app, c = env
    ctx = replay(app, "I")
    j = c.get("/sli/payments-api/advanced", params={"run_id": ctx.run_id}).json()
    assert j["available"] and j["latency"]["bucket_le"] == "300" and j["merchants"][0]["breach"]
    s = j["spark"]["availability"]["5m"]
    assert len(s["points"]) >= 100 and s["gaps"] and s["resets"] and s["n"] == 4320
    assert all(p[1] is None or p[1] >= 0 for p in s["points"])
    part1 = replay(app, "A")
    assert c.get("/sli/payments-api/advanced", params={"run_id": part1.run_id}).json()["available"] is False
