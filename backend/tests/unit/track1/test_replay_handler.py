"""The run_pipeline handler is the seam between files and the pure stages: this is the test that would have caught it missing."""

from __future__ import annotations

import wiring
from worker.handlers_pipeline import request_replay, run_pipeline


def test_a_replay_request_runs_collect_observe_and_correlate_end_to_end(config) -> None:
    app = wiring.build_app(config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    run_id = request_replay(app, "A", "corrected")
    [row] = app.ports.audit_store.outbox_claim("test", 5)
    run_pipeline(row, app)
    store = app.ports.audit_store
    inc = store.projection("incidents")
    assert (
        len(inc) == 1
        and inc[0]["severity"] == "SEV-1"
        and inc[0]["run_id"] == run_id
        and inc[0]["scenario"] == "A"
    )
    kinds = [e.type for e in store.read(f"incident:{inc[0]['id']}")]
    assert kinds[:2] == ["incident_detected", "indicator_computed"] and "evidence_collected" in kinds
    assert store.platform_state_get("latest_run") == run_id
    assert app.ports.clock.now() == app.ports.clock.now() and app.ports.clock.now().isoformat().startswith(
        "2026-12-02T20:05"
    )  # pinned to window.end


def test_a_part_two_replay_creates_the_incident_from_72h_counters(config) -> None:
    app = wiring.build_app(config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
    request_replay(app, "I", "corrected")
    [row] = app.ports.audit_store.outbox_claim("test", 5)
    run_pipeline(row, app)
    [inc] = app.ports.audit_store.projection("incidents")
    assert inc["severity"] == "SEV-1" and inc["scenario"] == "I"
