"""Edge SLI, budget and burn from stored rows (R1). Pure: it receives counts, never files or a database."""

from __future__ import annotations

from core.config import ExclusionSpec, LadderTier, ServiceSlo
from core.models.slo import BudgetStatus, SliResult

from .budgeting import make_budgeting
from .exclusions import RuleCounts, build_rules, explain_all
from .ladder import ASSUMPTION_NOTE, burn_of, compute_windows, evaluate_tiers


def budget_total(service: ServiceSlo, objective: float, rps: float) -> float:
    """window_days x 86,400 x observed rps x (1 - objective): scenario A at 99.9% is 259,200 failures."""
    return service.window_days * 86_400 * rps * (1.0 - objective)


def compute_sli(
    *,
    service_name: str,
    service: ServiceSlo,
    exclusion_specs: list[ExclusionSpec],
    tiers: list[LadderTier],
    counts: RuleCounts,
    data_seconds: int,
    snapshot_id: str,
    reading: str,
    history_assumption: str,
    objective_override: float | None = None,
    minutes: list[tuple[int, int]] | None = None,
    method_override: str | None = None,
    canary_error_rate: float | None = None,
    served_by: str = "primary",
    path_agreement: bool = True,
    evidence_label: str = "measured",
) -> SliResult:
    objective = objective_override if objective_override is not None else service.objective
    method = method_override or service.budgeting_method
    strategy = make_budgeting(method, service.timeslice_good_threshold)  # type: ignore[arg-type]
    rules = build_rules(exclusion_specs)
    kt, ke = counts.kept_total, counts.kept_errors
    sli = strategy.sli(good=kt - ke, total=kt, minutes=minutes)
    error_rate = 1.0 - sli
    without = {
        r.id: strategy.sli(good=(t := counts.without(r.id))[0] - t[1], total=t[0]) for r in rules if r.enabled
    }
    rps = counts.raw_total / data_seconds if data_seconds else 0.0
    windows = compute_windows(ke, kt, data_seconds, objective, tiers, history_assumption)
    tier_results = evaluate_tiers(windows, tiers)
    total_budget = budget_total(service, objective, rps)
    shed = sum(t for rid, (t, _) in counts.removed.items() if _is_rate_limit(exclusion_specs, rid))
    return SliResult(
        service=service_name,
        reading=reading,
        history_assumption=history_assumption,  # type: ignore[arg-type]
        good=kt - ke,
        total=kt,
        sli=round(sli, 6),
        error_rate=round(error_rate, 6),
        exclusions=explain_all(rules, counts),
        sli_without={k: round(v, 6) for k, v in without.items()},
        single_window_burn=round(burn_of(error_rate, objective), 1),
        windows=windows,
        tiers=tier_results,
        budget=BudgetStatus(
            total=round(total_budget, 2),
            consumed=float(ke),
            remaining=round(total_budget - ke, 2),
            consumed_pct=round(ke / total_budget * 100, 2) if total_budget else 0.0,
        ),
        served_by=served_by,  # type: ignore[arg-type]
        path_agreement=path_agreement,
        assumption_note=ASSUMPTION_NOTE[history_assumption],
        canary_health=None if canary_error_rate is None else round(canary_error_rate, 4),
        shed_rate=round(shed / counts.raw_total, 4) if counts.raw_total else 0.0,
        config_snapshot_id=snapshot_id,
        evidence_label=evidence_label,  # type: ignore[arg-type]
    )


def _is_rate_limit(specs: list[ExclusionSpec], rule_id: str) -> bool:
    """Shed rate (§17 #9) is the share removed by rules that match mesh-rejected requests."""
    return any(s.id == rule_id and s.match.get("mesh_rejected") is True for s in specs)
