"""Correlate stage (R9): turn the stored telemetry of an incident's window into an EvidenceSet, by query."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from core.events import incident_stream, make_event
from core.pipeline import ChainEnded, PipelineContext, StageResult

from .joins import correlate


class CorrelateStage:
    name = "correlate"

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        if ctx.incident_id is None:
            return ChainEnded(self.name, "no incident to correlate")
        store = ctx.ports.audit_store
        meta = store.platform_state_get(f"run_meta:{ctx.run_id}") or {}
        service = next((n for n, s in ctx.config.slo.services.items() if s.edge_path), "")
        res = correlate(
            ports=ctx.ports,
            run_id=ctx.run_id,
            service=service,
            start=datetime.fromisoformat(meta["window_start"]),
            end=datetime.fromisoformat(meta["window_end"]),
            cfg=ctx.config,
            split_sampler=bool(store.platform_state_get("fault:split_sampler")),
            context=meta.get("context") or {},
        )
        ev = res.evidence
        counts = {
            "metrics": len(ev.metrics),
            "logs": len(ev.logs),
            "spans": len(ev.spans),
            "changes": len(ev.changes),
            "gaps": len(ev.gaps),
        }
        event = make_event(
            "evidence_collected",
            incident_stream(ctx.incident_id),
            {
                "incident_id": ctx.incident_id,
                "run_id": ctx.run_id,
                "stage": "correlate",
                "counts": counts,
                "gaps": [g.model_dump() for g in ev.gaps],
                "queries": [vars(e) for e in res.query_entries],
                "evidence": [r.model_dump() for r in res.refs],
                "callee_missing": [s.id for s in res.callee_missing_spans],
                "note": f"{counts['metrics']} metrics, {counts['logs']} logs, {counts['spans']} spans, {counts['gaps']} gaps from {len(res.query_entries)} queries",
            },
            config_snapshot_id=ctx.config_snapshot_id,
            decision_source="rule_decided",
        )
        ctx_dict = meta.get("context") or {}
        scratch_out: dict[str, Any] = {
            "evidence": ev,
            "evidence_set": ev,
            "evidence_refs": res.refs,
            "evidence_joins": res.joins,
            "callee_missing": res.callee_missing_spans,
            "change_events": list(ev.changes),
            "context": ctx.scratch.get("context") or ctx_dict,
            "scenario_context": ctx.scratch.get("scenario_context") or ctx_dict,
        }
        return StageResult(events=[event], scratch=scratch_out)


STAGE = CorrelateStage()
