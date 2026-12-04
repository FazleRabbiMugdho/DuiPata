"""In-process replay helper for the acceptance oracles (A13).

Runs the real pipeline (core stages, sqlite audit store, fixture clock, rules reasoning) and
returns the incident rows plus every event on its streams. Until Tracks 1-3 replace their
Stage stubs the run stops at Collect, so `require_incident` skips with that reason instead of
pretending the oracle ran.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import wiring
from core.events import EventBase
from worker.handlers_pipeline import execute_replay, request_replay

REPO = Path(__file__).resolve().parents[3]
CASES = REPO / "hackathon-materials" / "tests" / "acceptance"
STUB_REASON = (
    "pipeline stops at Collect: Tracks 1-3 still ship Stage stubs, so the oracles are proposed, not measured"
)


def cases(name: str) -> list[dict[str, Any]]:
    return json.loads((CASES / name).read_text(encoding="utf-8"))["cases"]


def replay(
    scenario: str, reading: str = "corrected"
) -> tuple[wiring.App, str, list[dict[str, Any]], list[EventBase]]:
    app = wiring.build_app(overrides={"audit_store": "sqlite_test", "clock": "fixture", "reasoning": "rules"})
    run_id = request_replay(app, scenario, reading=reading, enqueue=False)
    execute_replay({"payload": {"run_id": run_id, "scenario": scenario, "reading": reading}}, app)
    store = app.ports.audit_store
    incidents = [r for r in store.projection("incidents") if r.get("run_id") == run_id]
    events: list[EventBase] = list(store.read(f"run:{run_id}"))
    for row in incidents:
        events += store.read(f"incident:{row['id']}")
    return app, run_id, incidents, events


def require_incident(incidents: list[dict[str, Any]]) -> dict[str, Any]:
    if not incidents:
        pytest.skip(STUB_REASON)
    return incidents[0]


def payloads(events: list[EventBase], kind: str) -> list[dict[str, Any]]:
    return [getattr(e, "payload", {}) for e in events if getattr(e, "type", None) == kind]


def one(events: list[EventBase], kind: str) -> dict[str, Any] | None:
    found = payloads(events, kind)
    return found[-1] if found else None


def object_of(payload: dict[str, Any]) -> dict[str, Any]:
    """Attribution payloads are either the model itself or nested under `attribution`/`cause`."""
    return payload.get("attribution") or payload.get("cause") or payload
