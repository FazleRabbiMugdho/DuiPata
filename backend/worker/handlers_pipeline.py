"""run_pipeline: executes the core pipeline for a replay run. Track 4 owns this handler."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import wiring
from adapters.fixtures.loader import REPO_ROOT, load_bundle
from adapters.reasoning.fault import FaultReasoningAdapter
from core.events import make_event
from core.models.ids import new_run_id
from core.pipeline import PipelineContext

log = logging.getLogger("duipata.pipeline")


def _fixture_root(seed_dir: str | None) -> Path | None:
    """A reseeded directory may be given relative to the repository root (data/fixtures-seed-<n>)."""
    if not seed_dir:
        return None
    root = Path(seed_dir)
    return root if root.is_absolute() or root.exists() else REPO_ROOT / root


def request_replay(
    app: wiring.App,
    scenario: str,
    reading: str = "corrected",
    variant: str | None = None,
    actor: str = "sre-demo",
    role: str = "sre-oncall",
    seed_dir: str | None = None,
    enqueue: bool = True,
) -> str:
    """Append scenario_replay_requested, plus a run_pipeline outbox row when enqueue=True. Returns the run_id.

    enqueue=False is used by the API when it runs the pipeline inline, so a worker never runs it twice.
    """
    run_id = new_run_id()
    store = app.ports.audit_store
    stream = f"run:{run_id}"
    payload = {
        "run_id": run_id,
        "scenario": scenario,
        "reading": reading,
        "variant": variant,
        "seed_dir": seed_dir,
        "note": f"replay {scenario}",
    }
    ev = make_event(
        "scenario_replay_requested",
        stream,
        payload,
        actor=actor,
        role=role,
        decision_source="human_confirmed",
        config_snapshot_id=app.config.snapshot_id,
    )
    outbox = (
        [
            {
                "kind": "run_pipeline",
                "payload": payload,
                "idempotency_key": f"run_pipeline:{run_id}",
            }
        ]
        if enqueue
        else []
    )
    store.append(stream, [ev], expected_seq=0, outbox_rows=outbox)
    return run_id


def execute_replay(row: dict[str, Any], app: wiring.App) -> None:
    """Load the bundle, pin the fixture clock, run the pipeline. A stage error is recorded, never swallowed silently."""
    payload = row["payload"]
    run_id = payload["run_id"]
    ctx = PipelineContext(run_id=run_id, ports=app.ports, config=app.config)
    ctx.scratch.update(
        scenario=payload.get("scenario"),
        reading=payload.get("reading"),
        variant=payload.get("variant"),
        seed_dir=payload.get("seed_dir"),
    )
    try:
        bundle = load_bundle(
            payload["scenario"],
            reading=payload.get("reading") or "corrected",
            variant=payload.get("variant"),
            root=_fixture_root(payload.get("seed_dir")),
        )
        ctx.scratch.update(bundle=bundle, kind=bundle.kind)
        if bundle.llm_faults is not None:
            ctx.scratch["fault_mode"] = True
            if not isinstance(ctx.ports.reasoning, FaultReasoningAdapter):
                ctx.ports = replace(ctx.ports, reasoning=FaultReasoningAdapter(app.config))
        clock = app.ports.clock
        if hasattr(clock, "set"):
            clock.set(bundle.clock_time())
        app.runner().run(ctx)
    except Exception as exc:  # noqa: BLE001 (the run must stay inspectable after any failure)
        log.exception("pipeline failed for run %s", run_id)
        stream = f"incident:{ctx.incident_id}" if ctx.incident_id else f"run:{run_id}"
        ev = make_event(
            "chain_ended",
            stream,
            {
                "run_id": run_id,
                "incident_id": ctx.incident_id,
                "stage": "worker",
                "reason": f"{type(exc).__name__}: {exc}",
                "note": str(exc)[:200],
                "config_snapshot_id": app.config.snapshot_id,
                "ts": datetime.now(UTC).isoformat(),
            },
            config_snapshot_id=app.config.snapshot_id,
        )
        app.ports.audit_store.append(stream, [ev], expected_seq=app.ports.audit_store.last_seq(stream))


def run_pipeline(row: dict[str, Any], app: wiring.App) -> None:
    execute_replay(row, app)


HANDLERS: dict[str, Callable[..., Any]] = {"run_pipeline": run_pipeline}
PERIODIC: dict[str, tuple[float, Callable[..., Any]]] = {}
