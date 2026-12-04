"""Learn stage (R14): computes calibration metrics and records learning summary."""

from __future__ import annotations

from core.events import make_event
from core.pipeline import ChainEnded, PipelineContext, StageResult

from .calibration import compute_calibration


class LearnStage:
    name = "learn"

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        audit = ctx.ports.audit_store
        if audit is None:
            return StageResult()
        breakdown = compute_calibration(audit)
        ev = make_event(
            "calibration_computed",
            "platform",
            {
                "run_id": ctx.run_id,
                "report": breakdown.report.model_dump(mode="json"),
                "numerators_denominators": breakdown.numerators_denominators,
                "note": breakdown.report.note,
            },
            decision_source="rule_decided",
            config_snapshot_id=ctx.config_snapshot_id,
        )
        return StageResult(events=[ev], scratch={"calibration": breakdown})


STAGE = LearnStage()
