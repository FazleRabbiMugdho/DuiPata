"""Incident detection (§2.2): a tier fires, or a subset breaches while the user-visible SLI does not."""

from __future__ import annotations

from dataclasses import dataclass

from core.models.slo import SliResult

from .exclusions import Bucket, ExclusionRule


@dataclass(frozen=True)
class Detection:
    severity: str
    reason: str
    subset: str | None = None


def route_rates(buckets: list[Bucket], rules: list[ExclusionRule]) -> dict[str, tuple[int, int]]:
    """route -> (kept requests, kept errors)."""
    out: dict[str, list[int]] = {}
    for b in buckets:
        if any(r.matches(b) for r in rules):
            continue
        t = out.setdefault(b.route or "?", [0, 0])
        t[0] += b.count
        t[1] += b.count if b.error else 0
    return {k: (v[0], v[1]) for k, v in out.items()}


def canary_rate(buckets: list[Bucket]) -> tuple[int, int]:
    n = sum(b.count for b in buckets if b.is_canary)
    e = sum(b.count for b in buckets if b.is_canary and b.error)
    return n, e


def detect(
    sli: SliResult,
    *,
    objective: float,
    buckets: list[Bucket],
    rules: list[ExclusionRule],
    not_ready_pods: list[str],
    min_events: int,
) -> Detection | None:
    fired = [t for t in sli.tiers if t.fired]
    pages = [t for t in fired if t.action == "page"]
    if pages:
        t = max(pages, key=lambda x: x.factor)
        return Detection("SEV-1", f"burn {t.long_burn:g}× ≥ {t.factor:g}× on {t.long}/{t.short}")
    if fired:
        t = max(fired, key=lambda x: x.factor)
        return Detection(
            "SEV-3",
            f"below page threshold; ticket (burn {t.long_burn:g}× ≥ {t.factor:g}× on {t.long}/{t.short})",
        )
    allowed = 1.0 - objective
    n, e = canary_rate(buckets)
    if n >= min_events and e / n > allowed:
        return Detection(
            "SEV-2",
            f"canary subset failing: {e:,} of {n:,} canary requests ({e / n:.1%}) while users see {sli.error_rate:.2%}",
            "canary",
        )
    if not_ready_pods:
        return Detection(
            "SEV-2",
            f"pod not ready: {', '.join(sorted(not_ready_pods))}; users see {sli.error_rate:.2%}, inside the objective",
            "pod",
        )
    for route, (t, er) in sorted(route_rates(buckets, rules).items()):
        if t >= min_events and er / t > allowed and sli.error_rate <= allowed:
            return Detection(
                "SEV-2",
                f"route {route} failing: {er:,} of {t:,} ({er / t:.1%}) while the service total is inside the objective",
                f"route:{route}",
            )
    return None
