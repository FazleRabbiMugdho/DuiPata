"""Decide stage (R3): computes BlastRadius, retry AmplificationReport, and Severity, then hands off to Plan."""

from __future__ import annotations

from typing import Any

from core.events import make_event
from core.models.attribution import Attribution, NeedsReview
from core.models.evidence import EvidenceSet
from core.models.slo import SliResult
from core.pipeline import ChainEnded, PipelineContext, StageResult

from .amplification import compute_amplification
from .blast import compute_blast_radius
from .severity import evaluate_severity


class DecideStage:
    name = "decide"

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        sli: SliResult | None = ctx.scratch.get("sli_result")
        attribution: Attribution | None = ctx.scratch.get("attribution")
        needs_review: NeedsReview | None = ctx.scratch.get("needs_review")
        evidence: EvidenceSet = ctx.scratch.get("evidence_set") or EvidenceSet()
        requests = ctx.scratch.get("requests") or []
        context: dict[str, Any] = ctx.scratch.get("context") or {}
        reading = ctx.scratch.get("reading", "corrected")

        amp = compute_amplification(evidence=evidence, requests=requests, sli=sli)
        int_rate = amp.part1_internal_error_rate if reading == "part1" else amp.corrected_failed_attempt_rate
        amp_val = amp.part1_amplification_factor if reading == "part1" else amp.corrected_load_amplification

        blast = compute_blast_radius(
            sli=sli,
            attribution=attribution,
            evidence=evidence,
            requests=requests,
            context=context,
            cfg=ctx.config,
            internal_error_rate=int_rate if amp.upstream_rq_retry > 0 else (sli.error_rate if sli else 0.0),
            amplification=amp_val if amp.upstream_rq_retry > 0 else 1.0,
            affected_routes=ctx.scratch.get("affected_routes"),
            affected_merchants=ctx.scratch.get("affected_merchants"),
        )
        sev = evaluate_severity(
            sli=sli,
            attribution=attribution,
            needs_review=needs_review,
            blast=blast,
            context=context,
            is_off_path_only=bool(ctx.scratch.get("is_off_path_only", False)),
            subset_reason=ctx.scratch.get("subset_reason"),
        )

        events = []
        if ctx.incident_id:
            prev_sev = ctx.scratch.get("severity", "UNATTRIBUTED")
            events.append(
                make_event(
                    "severity_changed",
                    f"incident:{ctx.incident_id}",
                    {
                        "run_id": ctx.run_id,
                        "incident_id": ctx.incident_id,
                        "before": prev_sev,
                        "after": sev.level,
                        "threshold": sev.threshold,
                        "blast_radius": blast.model_dump(mode="json"),
                        "amplification": {
                            "upstream_rq_total": amp.upstream_rq_total,
                            "upstream_rq_retry": amp.upstream_rq_retry,
                            "part1_internal_error_rate": amp.part1_internal_error_rate,
                            "part1_amplification_factor": amp.part1_amplification_factor,
                            "corrected_failed_attempt_rate": amp.corrected_failed_attempt_rate,
                            "corrected_attempts_per_failed_request": amp.corrected_attempts_per_failed_request,
                            "corrected_load_amplification": amp.corrected_load_amplification,
                            "counter_ids": amp.counter_ids,
                        },
                        "note": sev.reason,
                    },
                    decision_source="rule_decided",
                    config_snapshot_id=ctx.config_snapshot_id,
                )
            )

        return StageResult(
            events=events,
            scratch={
                "blast_radius": blast,
                "amplification": amp,
                "severity": sev.level,
                "severity_obj": sev,
            },
        )


STAGE = DecideStage()
