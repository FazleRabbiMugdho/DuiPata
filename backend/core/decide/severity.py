"""Explainable Severity Strategy (R3, §8): severity from impact + burn, never raw report count."""

from __future__ import annotations

from typing import Any

from core.models.attribution import Attribution, NeedsReview
from core.models.decide import BlastRadius, Severity
from core.models.slo import SliResult


def evaluate_severity(
    *,
    sli: SliResult | None,
    attribution: Attribution | None,
    needs_review: NeedsReview | None,
    blast: BlastRadius | None,
    context: dict[str, Any] | None = None,
    is_off_path_only: bool = False,
    subset_reason: str | None = None,
) -> Severity:
    """Determine SEV-1 | SEV-2 | SEV-3 | UNATTRIBUTED purely from burn tier and blast scope."""
    if attribution is None and needs_review is not None:
        burn_txt = f" (SLI burn {sli.single_window_burn:.1f}x)" if sli else ""
        return Severity(
            level="UNATTRIBUTED",
            reason=f"cause declined: {needs_review.question}{burn_txt}",
            threshold="requires SUPPORTED attribution",
        )

    # Subset degradations (E pod crash, B canary, N latency on specific routes, partial outlier ejection)
    if subset_reason:
        return Severity(
            level="SEV-2",
            reason=f"degradation confined to subset: {subset_reason}",
            threshold="subset scope (canary / single pod / route / partial ejection)",
        )

    if attribution is not None and attribution.mechanism in (
        "pod_crash",
        "canary_failure",
        "outlier_partial_ejection",
        "latency_degradation",
    ):
        if attribution.mechanism == "pod_crash":
            sub = f"single crashed replica {attribution.object_name}"
        elif attribution.mechanism == "canary_failure":
            sub = f"canary route {attribution.object_name}"
        elif attribution.mechanism == "outlier_partial_ejection":
            sub = "partial host ejection (latency only)"
        else:
            routes = ", ".join(blast.routes) if blast and blast.routes else "subset routes"
            sub = f"latency SLI breach on {routes}"
        return Severity(
            level="SEV-2",
            reason=f"degradation confined to subset: {sub}",
            threshold="subset impact; availability error budget intact",
        )

    if is_off_path_only:
        return Severity(
            level="SEV-3",
            reason="anomaly confined off the edge request path; no measured user-visible impact",
            threshold="off-edge-path (report count alone never raises severity)",
        )

    if sli is not None:
        page_tiers = [t for t in sli.tiers if t.fired and t.action == "page"]
        ticket_tiers = [t for t in sli.tiers if t.fired and t.action == "ticket"]
        if page_tiers:
            t = page_tiers[0]
            return Severity(
                level="SEV-1",
                reason=f"burn {sli.single_window_burn:g}x >= {t.factor:g}x on {t.long}/{t.short} windows",
                threshold=f"tier {t.tier} ({t.long}/{t.short} >= {t.factor:g}x)",
            )
        if ticket_tiers:
            t = ticket_tiers[0]
            shed = f"; mesh shed rate {sli.shed_rate:.0%}" if sli.shed_rate else ""
            return Severity(
                level="SEV-3",
                reason=f"ticket-tier burn {sli.single_window_burn:g}x >= {t.factor:g}x on {t.long}/{t.short}{shed}",
                threshold=f"tier {t.tier} ticket ({t.long}/{t.short} >= {t.factor:g}x)",
            )

    return Severity(
        level="SEV-3",
        reason="anomaly detected with no page-threshold user-visible budget burn",
        threshold="below page threshold",
    )
