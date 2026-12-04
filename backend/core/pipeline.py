"""Pipes and Filters: typed stages, any of which may end the chain. The runner is the only writer."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from .events import EventBase, incident_stream, make_event
from .lifecycle import State, TransitionContext, transition

STAGE_ORDER = ("collect", "observe", "correlate", "attribute", "decide", "remediate", "verify", "learn")


@dataclass
class ChainEnded:
    stage: str
    reason: str
    # events the stage still wants recorded when it ends the chain (e.g. indicator_computed when nothing is burning)
    events: list[EventBase] = field(default_factory=list)


@dataclass
class LifecycleCommand:
    command: str
    reason: str | None = None
    actor: str = "system"
    role: str = "system"
    decision_source: str = "rule_decided"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class StageResult:
    events: list[EventBase] = field(default_factory=list)
    commands: list[LifecycleCommand] = field(default_factory=list)
    scratch: dict[str, Any] = field(default_factory=dict)
    outbox: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Ports:
    """The driven ports, wired by backend/wiring.py. Core only knows the Protocols."""

    metrics: Any = None
    logs: Any = None
    traces: Any = None
    changes: Any = None
    remediation: Any = None
    reasoning: Any = None
    notification: Any = None
    audit_store: Any = None
    clock: Any = None


@dataclass
class PipelineContext:
    run_id: str
    ports: Ports
    config: Any
    incident_id: str | None = None
    state: State | None = None
    scratch: dict[str, Any] = field(default_factory=dict)

    @property
    def config_snapshot_id(self) -> str | None:
        return getattr(self.config, "snapshot_id", None)


@runtime_checkable
class Stage(Protocol):
    name: str

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded: ...


class StubStage:
    """Placeholder a track replaces. Ends the chain cleanly so the runner works end to end today."""

    def __init__(self, name: str) -> None:
        self.name = name

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        return ChainEnded(stage=self.name, reason="stage not built yet")


Observer = Callable[[str, PipelineContext], None]


class PipelineRunner:
    def __init__(self, stages: dict[str, Stage | list[Stage]]) -> None:
        # a stage key may hold several sub-stages (decide = blast radius + severity, then the plan)
        self.stages = stages
        self.on_stage_start: list[Observer] = []
        self.on_stage_end: list[Observer] = []

    def _stream(self, ctx: PipelineContext) -> str:
        return incident_stream(ctx.incident_id) if ctx.incident_id else f"run:{ctx.run_id}"

    def _persist(self, ctx: PipelineContext, events: list[EventBase], outbox: list[dict[str, Any]]) -> None:
        """One transaction per stage: every stream touched plus the outbox rows commit together."""
        if not events:
            return
        audit = ctx.ports.audit_store
        grouped: dict[str, list[EventBase]] = {}
        for ev in events:
            grouped.setdefault(ev.stream_id, []).append(ev)
        batches = [
            {
                "stream_id": sid,
                "events": evs,
                "expected_seq": audit.last_seq(sid),
                "outbox_rows": outbox if i == 0 else [],
            }
            for i, (sid, evs) in enumerate(grouped.items())
        ]
        audit.append_batch(batches)

    def run(self, ctx: PipelineContext) -> ChainEnded | None:
        """Run every stage in order. Returns the ChainEnded that stopped the run, or None when complete."""
        for key in STAGE_ORDER:
            entry = self.stages.get(key)
            if entry is None:
                continue
            for stage in entry if isinstance(entry, list) else [entry]:
                ended = self._run_stage(stage, ctx)
                if ended is not None:
                    return ended
        return None

    def _run_stage(self, stage: Stage, ctx: PipelineContext) -> ChainEnded | None:
        name = stage.name
        for cb in self.on_stage_start:
            cb(name, ctx)
        t0 = time.perf_counter()
        result = stage.run(ctx)
        ms = int((time.perf_counter() - t0) * 1000)
        base = {"run_id": ctx.run_id, "stage": name, "config_snapshot_id": ctx.config_snapshot_id}
        if isinstance(result, ChainEnded):
            ev = make_event(
                "chain_ended",
                self._stream(ctx),
                {**base, "reason": result.reason, "note": result.reason},
                config_snapshot_id=ctx.config_snapshot_id,
            )
            self._persist(ctx, [*result.events, ev], [])
            for cb in self.on_stage_end:
                cb(name, ctx)
            return result
        events = list(result.events)
        ctx.scratch.update(result.scratch)
        ctx.incident_id = ctx.scratch.get("incident_id", ctx.incident_id)
        if result.scratch.get("state"):
            ctx.state = State(result.scratch["state"])
        for cmd in result.commands:
            if ctx.incident_id is None or ctx.state is None:
                raise RuntimeError(f"stage {name} issued {cmd.command} before an incident existed")
            tctx = TransitionContext(
                incident_id=ctx.incident_id,
                run_id=ctx.run_id,
                actor=cmd.actor,
                role=cmd.role,
                decision_source=cmd.decision_source,
                config_snapshot_id=ctx.config_snapshot_id,
                reason=cmd.reason,
                extra=cmd.extra,
            )
            ctx.state, evs = transition(ctx.state, cmd.command, tctx)
            events.extend(evs)
        events.append(
            make_event(
                "stage_completed",
                self._stream(ctx),
                {**base, "duration_ms": ms, "note": None},
                config_snapshot_id=ctx.config_snapshot_id,
            )
        )
        self._persist(ctx, events, result.outbox)
        for cb in self.on_stage_end:
            cb(name, ctx)
        return None
