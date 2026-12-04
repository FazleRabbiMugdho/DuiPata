"""run_pipeline: executes the core pipeline for a replay run. W0A creates it, Track 4 owns it afterwards."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import wiring
from core.events import make_event
from core.models.ids import new_run_id
from core.pipeline import PipelineContext


def request_replay(
    app: wiring.App,
    scenario: str,
    reading: str = "corrected",
    variant: str | None = None,
    actor: str = "sre-demo",
    role: str = "sre-oncall",
) -> str:
    """Append scenario_replay_requested plus a run_pipeline outbox row in ONE transaction. Returns the run_id."""
    run_id = new_run_id()
    store = app.ports.audit_store
    stream = f"run:{run_id}"
    ev = make_event(
        "scenario_replay_requested",
        stream,
        {
            "run_id": run_id,
            "scenario": scenario,
            "reading": reading,
            "variant": variant,
            "note": f"replay {scenario}",
        },
        actor=actor,
        role=role,
        decision_source="human_confirmed",
        config_snapshot_id=app.config.snapshot_id,
    )
    store.append(
        stream,
        [ev],
        expected_seq=0,
        outbox_rows=[
            {
                "kind": "run_pipeline",
                "payload": {"run_id": run_id, "scenario": scenario, "reading": reading, "variant": variant},
                "idempotency_key": f"run_pipeline:{run_id}",
            }
        ],
    )
    return run_id


def run_pipeline(row: dict[str, Any], app: wiring.App) -> None:
    payload = row["payload"]
    ctx = PipelineContext(run_id=payload["run_id"], ports=app.ports, config=app.config)
    ctx.scratch.update(
        scenario=payload.get("scenario"), reading=payload.get("reading"), variant=payload.get("variant")
    )
    # adapter side: read the fixture files once and hand the typed bundle to the (pure) Collect stage; pin the clock
    from adapters.fixtures.loader import load_bundle

    bundle = load_bundle(payload["scenario"], payload.get("reading") or "corrected", payload.get("variant"))
    ctx.scratch.update(bundle=bundle, kind=bundle.kind)
    if hasattr(app.ports.clock, "set"):
        app.ports.clock.set(bundle.clock_time())
    app.runner().run(ctx)


HANDLERS: dict[str, Callable[..., Any]] = {"run_pipeline": run_pipeline}
PERIODIC: dict[str, tuple[float, Callable[..., Any]]] = {}
