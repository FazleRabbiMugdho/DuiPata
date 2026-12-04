"""Collect stage. The run's bundle comes in through ctx.scratch['bundle'] (set by the adapter side that read the files)."""

from __future__ import annotations

from core.events import make_event
from core.pipeline import ChainEnded, PipelineContext, StageResult

from .ingest import ingest


class CollectStage:
    name = "collect"

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        bundle = ctx.scratch.get("bundle")
        if bundle is None:
            return ChainEnded(self.name, "no telemetry bundle for this run")
        counts = ingest(ctx.ports.audit_store, ctx.run_id, bundle)
        ctx_dict = bundle.context.model_dump(mode="json") if hasattr(bundle.context, "model_dump") else {}
        onset_raw = ctx_dict.get("decision_time") if bundle.kind in ("advanced", "variant") else None
        ev = make_event(
            "evidence_collected",
            f"run:{ctx.run_id}",
            {
                "run_id": ctx.run_id,
                "stage": "collect",
                "counts": counts,
                "note": f"collected {counts['observations']} observations and {counts['requests']} requests",
            },
            config_snapshot_id=ctx.config_snapshot_id,
            decision_source="rule_decided",
        )
        return StageResult(
            events=[ev],
            scratch={
                "scenario": bundle.scenario,
                "kind": bundle.kind,
                "reading": bundle.reading,
                "window_start": bundle.window.start,
                "window_end": bundle.window.end,
                "onset": onset_raw or bundle.window.end,
                "context": ctx_dict,
                "scenario_context": ctx_dict,
                "requests": list(bundle.requests),
                "change_events": list(bundle.change_events),
            },
        )


STAGE = CollectStage()
