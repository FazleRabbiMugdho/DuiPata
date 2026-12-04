"""R7: live adapters over a mocked wire, source status, catch-up without double counting, and the labelled gaps."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx

from adapters.fixtures.loader import load_bundle
from adapters.telemetry.live import LokiLogs, PrometheusMetrics, TempoTraces, probe
from core.collect.dedupe import dedupe_logs, dedupe_spans
from core.collect.ingest import ingest, observation_rows
from core.collect.source_status import SourceMonitor
from core.models.ids import new_run_id
from core.ports.types import FixtureQuery
from worker import handlers_observability as h

T0 = datetime(2026, 12, 2, 20, 0, tzinfo=UTC)


def mock(handler):
    return httpx.MockTransport(handler)


def test_prometheus_adapter_translates_vendor_json_and_returns_the_query_it_ran() -> None:
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen[req.url.path] = dict(req.url.params)
        if req.url.path.endswith("query_range"):
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "result": [
                            {
                                "metric": {"__name__": "http_requests_total", "service": "payments-api"},
                                "values": [[1796241600, "10"], [1796241660, "25"]],
                            }
                        ]
                    },
                },
            )
        return httpx.Response(200, json={"status": "success", "data": []})  # no exemplars

    a = PrometheusMetrics("http://prometheus:9090", mock(handler))
    r = a.query(
        FixtureQuery(
            kind="metric", filters={"name": "http_requests_total", "labels": {"service": "payments-api"}}
        ),
        T0,
        T0 + timedelta(minutes=5),
    )
    assert (
        r.series[0].name == "http_requests_total"
        and [p.value for p in r.series[0].points] == [10.0, 25.0]
        and r.series[0].labels == {"service": "payments-api"}
    )
    assert seen["/api/v1/query_range"]["query"] == 'http_requests_total{service="payments-api"}'
    assert "query_range" in r.query and "http_requests_total" in r.query
    assert [g["kind"] for g in a.gaps] == ["exemplars_dropped"] and "exemplar-storage" in a.gaps[0]["why"]


def test_prometheus_error_raises_so_the_caller_can_label_a_gap() -> None:
    a = PrometheusMetrics(
        "http://p", mock(lambda r: httpx.Response(200, json={"status": "error", "error": "bad query"}))
    )
    try:
        a.query("up", T0, T0 + timedelta(minutes=1))
    except RuntimeError as e:
        assert "bad query" in str(e)
    else:
        raise AssertionError("an error status must raise")
    b = PrometheusMetrics("http://p", mock(lambda r: httpx.Response(503)))
    try:
        b.query("up", T0, T0 + timedelta(minutes=1))
    except httpx.HTTPStatusError:
        pass
    else:
        raise AssertionError("a 503 must raise")


def test_loki_adapter_gives_stable_ids_so_a_redelivery_is_deduped() -> None:
    body = {
        "data": {
            "result": [
                {
                    "stream": {"service_name": "Payments_API", "trace_id": "t1"},
                    "values": [
                        ["1796241600000000000", "upstream overflow"],
                        ["1796241601000000000", "again"],
                    ],
                }
            ]
        }
    }
    a = LokiLogs("http://loki", mock(lambda r: httpx.Response(200, json=body)))
    one, two = (
        a.query('{service_name=~".+"}', T0, T0 + timedelta(minutes=5)),
        a.query('{service_name=~".+"}', T0, T0 + timedelta(minutes=5)),
    )
    assert [x.id for x in one.lines] == [x.id for x in two.lines] and one.lines[0].service == "payments-api"
    assert len(dedupe_logs(one.lines + two.lines)) == 2


def test_tempo_adapter_flattens_otlp_batches_and_keeps_orphan_clients() -> None:
    batch = {
        "batches": [
            {
                "resource": {
                    "attributes": [{"key": "service.name", "value": {"stringValue": "payments-api"}}]
                },
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": "t1",
                                "spanId": "s1",
                                "parentSpanId": "",
                                "name": "call",
                                "kind": 3,
                                "startTimeUnixNano": "1796241600000000000",
                                "endTimeUnixNano": "1796241600040000000",
                                "status": {"code": 2},
                                "attributes": [
                                    {"key": "server.address", "value": {"stringValue": "ledger-service"}},
                                    {"key": "http.status_code", "value": {"intValue": "503"}},
                                ],
                            }
                        ]
                    }
                ],
            }
        ]
    }

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/search":
            return httpx.Response(200, json={"traces": [{"traceID": "t1"}]})
        return httpx.Response(200, json=batch)

    a = TempoTraces("http://tempo", mock(handler))
    r = a.search(
        FixtureQuery(kind="span", filters={"service": "payments-api", "status": "ERROR"}),
        T0,
        T0 + timedelta(minutes=5),
    )
    assert (
        r.query == '{ resource.service.name="payments-api" && status=error }' and r.spans[0].kind == "CLIENT"
    )
    assert (
        r.spans[0].attributes["http.response.status_code"] == 503
    )  # Collector-style ACL applied at the boundary
    assert a.get_trace("missing") is not None


def test_a_missing_trace_is_partial_not_an_error() -> None:
    a = TempoTraces("http://tempo", mock(lambda r: httpx.Response(404)))
    r = a.get_trace("nope")
    assert r.spans == [] and r.partial


def test_source_monitor_walks_ok_degraded_down_and_back_reporting_each_change_once() -> None:
    m = SourceMonitor(degraded_after=1, down_after=3)
    seq = [
        (True, None),
        (False, ("OK", "DEGRADED")),
        (False, None),
        (False, ("DEGRADED", "DOWN")),
        (False, None),
        (True, ("DOWN", "OK")),
    ]
    for i, (ok, change) in enumerate(seq):
        got = m.observe("collector", ok, T0 + timedelta(seconds=i * 5))
        assert (None if got is None else (got.before, got.after)) == change
    m2 = SourceMonitor(1, 3)
    m2.observe("collector", False, datetime(2026, 12, 2, 20, 31, 10, tzinfo=UTC))
    assert m2.label("collector") == "degraded: collector degraded since 02:31:10 BST"


def test_probe_reports_ok_and_failure() -> None:
    assert probe("http://x/ready", mock(lambda r: httpx.Response(200)))[0] is True
    assert probe("http://x/ready", mock(lambda r: httpx.Response(503)))[0] is False

    def boom(r):
        raise httpx.ConnectError("refused")

    ok, detail = probe("http://x/ready", mock(boom))
    assert ok is False and "ConnectError" in detail


def test_collector_outage_labels_the_window_and_recovery_appends_both_events(make_world) -> None:
    w = make_world("A")
    app = w.app
    app.choices = {**app.choices, "metrics": "prometheus"}
    state = {"up": False}
    probe_fn = lambda url: (state["up"], url)  # noqa: E731
    t = datetime(2026, 12, 2, 20, 31, 10, tzinfo=UTC)
    h._monitor = None
    assert set(h.probe_targets(app)) == {"metrics", "collector"}
    assert h.source_health(app, probe_fn, now=t) == ["metrics", "collector"]
    st = app.ports.audit_store.platform_state_get("source_status:collector")
    assert st["status"] == "DEGRADED" and st["label"] == "degraded: collector degraded since 02:31:10 BST"
    for i in range(1, 3):
        h._last.clear()
        h.source_health(app, probe_fn, now=t + timedelta(seconds=5 * i))
    assert app.ports.audit_store.platform_state_get("source_status:collector")["status"] == "DOWN"
    h._last.clear()
    state["up"] = True
    assert "collector" in h.source_health(app, probe_fn, now=t + timedelta(seconds=90))
    types = [e.type for e in app.ports.audit_store.read("platform")]
    assert types.count("source_status_changed") >= 6
    from api import t1_service

    assert {s.name: s.status for s in t1_service.sources(app)}["collector"] == "OK"


def test_ingesting_the_same_telemetry_twice_around_a_90_second_outage_never_double_counts(make_world) -> None:
    w = make_world("I")
    store = w.store
    before = sum(len(v) for v in store.obs.values())
    bundle = load_bundle("I")
    ingest(store, w.run_id, bundle)  # catch-up after the outage re-delivers everything
    ingest(store, w.run_id, bundle)
    assert sum(len(v) for v in store.obs.values()) == before
    rows = observation_rows(bundle)
    assert len({(r["kind"], r["id"]) for r in rows}) == len(rows)
    assert len(dedupe_spans(bundle.trace_spans + bundle.trace_spans)) == len(bundle.trace_spans)
    assert len(dedupe_logs(bundle.log_lines * 2)) == len(bundle.log_lines)


def test_a_partial_delivery_then_the_rest_ends_with_each_record_once(make_world) -> None:
    bundle = load_bundle("I")
    app = make_world("A").app
    store, rid = app.ports.audit_store, new_run_id()
    rows = observation_rows(bundle)
    store.put_observations(rid, rows[: len(rows) // 2])  # the Collector was up for half
    store.put_observations(rid, rows)  # then catch-up sends everything
    assert sum(len(v) for k, v in store.obs.items() if k == rid) == len(rows)


def test_a_split_tail_sampler_marks_incomplete_traces(make_world) -> None:
    from datetime import datetime as dt

    from core.correlate.joins import correlate

    w = make_world("A")
    w.store.platform_state_set("fault:split_sampler", True)
    meta = w.store.platform_state_get(f"run_meta:{w.run_id}")
    r = correlate(
        ports=w.app.ports,
        run_id=w.run_id,
        service="payments-api",
        start=dt.fromisoformat(meta["window_start"]),
        end=dt.fromisoformat(meta["window_end"]),
        cfg=w.app.config,
        context=meta["context"],
        split_sampler=True,
    )
    inc = [g for g in r.evidence.gaps if g.kind == "trace_incomplete"]
    assert inc and "sampling split" in inc[0].what
    assert any(
        x.id == r.callee_missing_spans[0].id for x in r.refs
    )  # the orphan CLIENT span is still evidence


def test_dropped_exemplars_show_up_as_a_gap_in_the_evidence(make_world) -> None:
    from datetime import datetime as dt

    from core.correlate.joins import correlate

    w = make_world("A")

    class Metrics:
        gaps = [{"kind": "exemplars_dropped", "what": "no exemplars", "why": "exemplar-storage disabled"}]

        def query(self, *a, **k):
            return w.app.ports.metrics.query(*a, **k)

    w.app.ports.metrics = Metrics()
    meta = w.store.platform_state_get(f"run_meta:{w.run_id}")
    r = correlate(
        ports=w.app.ports,
        run_id=w.run_id,
        service="payments-api",
        start=dt.fromisoformat(meta["window_start"]),
        end=dt.fromisoformat(meta["window_end"]),
        cfg=w.app.config,
        context=meta["context"],
    )
    assert any(g.kind == "exemplars_dropped" for g in r.evidence.gaps)
