"""Exclusion rules as Specifications (§19): config-driven, composable, each one explains itself.

A request row is removed by the FIRST enabled rule that matches it, in config order, so the per-rule counts add up
to exactly what was removed. A disabled rule removes nothing and says so.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.config import ExclusionSpec
from core.models.slo import ExclusionResult

_KNOWN = {"is_canary", "mesh_rejected", "attempt_number_gt", "route", "labels"}


@dataclass(frozen=True)
class Bucket:
    """Rows that share every dimension the rules can see."""

    error: bool
    is_canary: bool
    mesh_rejected: bool
    attempt: int
    count: int
    route: str | None = None
    minute: Any = None  # for Timeslices; rules never look at it


class ExclusionRule:
    def __init__(self, spec: ExclusionSpec) -> None:
        unknown = set(spec.match) - _KNOWN
        if unknown:
            raise ValueError(
                f"exclusion '{spec.id}': unknown match key(s) {sorted(unknown)}; known: {sorted(_KNOWN)}"
            )
        self.spec = spec

    @property
    def id(self) -> str:
        return self.spec.id

    @property
    def enabled(self) -> bool:
        return self.spec.enabled

    @property
    def match(self) -> dict[str, Any]:
        return self.spec.match

    def matches(self, b: Bucket) -> bool:
        if not self.enabled:
            return False
        m = self.spec.match
        return (
            m.get("is_canary", b.is_canary) == b.is_canary
            and m.get("mesh_rejected", b.mesh_rejected) == b.mesh_rejected
            and b.attempt > m.get("attempt_number_gt", b.attempt - 1)
            and m.get("route", b.route) == b.route
        )

    def explain(self, removed: int) -> str:
        if not self.enabled:
            return f"disabled: {self.spec.explain}"
        return f"removed {removed:,} requests: {self.spec.explain}"


def build_rules(specs: list[ExclusionSpec]) -> list[ExclusionRule]:
    return [ExclusionRule(s) for s in specs]


@dataclass
class RuleCounts:
    """Everything the SLI needs, whichever path produced it (request rows or metric series)."""

    raw_total: int
    raw_errors: int
    removed: dict[str, tuple[int, int]]  # rule id -> (removed requests, removed errors)
    order: list[str]

    @property
    def kept_total(self) -> int:
        return self.raw_total - sum(t for t, _ in self.removed.values())

    @property
    def kept_errors(self) -> int:
        return self.raw_errors - sum(e for _, e in self.removed.values())

    def without(self, rule_id: str) -> tuple[int, int]:
        """(total, errors) if this one rule were off: its rows come back."""
        t, e = self.removed.get(rule_id, (0, 0))
        return self.kept_total + t, self.kept_errors + e


def count_buckets(buckets: list[Bucket], rules: list[ExclusionRule]) -> RuleCounts:
    removed = {r.id: (0, 0) for r in rules}
    raw_total = raw_errors = 0
    for b in buckets:
        raw_total += b.count
        raw_errors += b.count if b.error else 0
        for r in rules:  # first match wins, in config order
            if r.matches(b):
                t, e = removed[r.id]
                removed[r.id] = (t + b.count, e + (b.count if b.error else 0))
                break
    return RuleCounts(raw_total, raw_errors, removed, [r.id for r in rules])


def explain_all(rules: list[ExclusionRule], counts: RuleCounts) -> list[ExclusionResult]:
    return [
        ExclusionResult(
            rule_id=r.id, removed=counts.removed[r.id][0], explanation=r.explain(counts.removed[r.id][0])
        )
        for r in rules
    ]
