from __future__ import annotations

import wiring
from adapters.fixtures.loader import load_bundle
from core.models.ids import new_run_id
from core.pipeline import ChainEnded, PipelineContext, PipelineRunner


def run(world_config, scenario, reading="corrected", store=None, run_id=None):
    app = wiring.build_app(world_config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    if store is not None:
        app.ports.audit_store = store
    ctx = PipelineContext(run_id=run_id or new_run_id(), ports=app.ports, config=app.config)
    ctx.scratch["bundle"] = load_bundle(scenario, reading)
    stages = wiring.build_stages()
    ended = PipelineRunner({k: stages[k] for k in ("collect", "observe")}).run(ctx)
    return app, ctx, ended


def types(store, stream):
    return [e.type for e in store.read(stream)]


def test_a_creates_an_incident_with_generated_id_and_a_severity_hint(config) -> None:
    app, ctx, ended = run(config, "A")
    assert (
        ended is None
        and ctx.incident_id
        and ctx.incident_id.startswith("INC-")
        and ctx.scratch["state"] == "DETECTED"
    )
    evs = app.ports.audit_store.read(f"incident:{ctx.incident_id}")
    assert [e.type for e in evs] == ["incident_detected", "indicator_computed", "stage_completed"]
    assert evs[0].payload["severity"] == "SEV-1" and "14.4" in evs[0].payload["severity_reason"]
    assert (
        evs[1].payload["sli"]["budget"]["consumed_pct"] == 1.64
        and evs[1].config_snapshot_id == config.snapshot_id
    )
    assert app.ports.audit_store.projection("incidents")[0]["severity"] == "SEV-1"


def test_the_collect_stage_records_what_it_collected(config) -> None:
    app, ctx, _ = run(config, "A")
    ev = app.ports.audit_store.read(f"run:{ctx.run_id}")[0]
    assert (
        ev.type == "evidence_collected"
        and ev.payload["counts"]["requests"] == 30_000
        and ev.payload["counts"]["observations"] > 10
    )


def test_replaying_the_same_run_leaves_row_counts_unchanged(config) -> None:
    app, ctx, _ = run(config, "A")
    store = app.ports.audit_store
    before = (len(store.req[ctx.run_id]), sum(len(v) for v in store.obs.values()))
    run(config, "A", store=store, run_id=ctx.run_id)
    assert (len(store.req[ctx.run_id]), sum(len(v) for v in store.obs.values())) == before


def test_nothing_burning_ends_the_chain_but_still_records_the_indicator(config) -> None:
    import copy

    cfg = copy.deepcopy(config)
    cfg.slo.services["payments-api"].objective = 0.5  # a 14.2% error rate is far inside a 50% objective
    app, ctx, ended = run(cfg, "A")
    assert (
        isinstance(ended, ChainEnded)
        and ended.reason == "nothing user-visible is burning"
        and ctx.incident_id is None
    )
    assert types(app.ports.audit_store, f"run:{ctx.run_id}") == [
        "evidence_collected",
        "stage_completed",
        "indicator_computed",
        "chain_ended",
    ]


def test_no_bundle_ends_the_chain_with_a_reason(config) -> None:
    app = wiring.build_app(config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    ctx = PipelineContext(run_id=new_run_id(), ports=app.ports, config=app.config)
    stages = wiring.build_stages()
    ended = PipelineRunner({"collect": stages["collect"]}).run(ctx)
    assert ended.reason == "no telemetry bundle for this run"


def test_both_paths_down_records_the_source_and_ends_the_chain_read_only(config) -> None:
    app = wiring.build_app(config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    ctx = PipelineContext(run_id=new_run_id(), ports=app.ports, config=app.config)
    ctx.scratch["bundle"] = load_bundle("A")
    stages = wiring.build_stages()
    PipelineRunner({"collect": stages["collect"]}).run(ctx)
    app.ports.audit_store.req.clear()  # request path empty

    class Boom:
        def query(self, *a, **k):
            raise RuntimeError("prometheus down")

    app.ports.metrics = Boom()
    ended = PipelineRunner({"observe": stages["observe"]}).run(ctx)
    assert ended.reason == "telemetry unavailable on both paths; read-only"
    kinds = [e.type for e in app.ports.audit_store.read(f"run:{ctx.run_id}")]
    assert "source_status_changed" in kinds and kinds[-1] == "chain_ended"
