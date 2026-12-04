"""Budgeting method (R8, Strategy): Occurrences or Timeslices, chosen by config only."""

from __future__ import annotations

from typing import Literal, Protocol


class Budgeting(Protocol):
    name: str

    def sli(self, *, good: int, total: int, minutes: list[tuple[int, int]] | None = None) -> float: ...


class Occurrences:
    name = "occurrences"

    def sli(self, *, good: int, total: int, minutes: list[tuple[int, int]] | None = None) -> float:
        return good / total if total else 1.0


class Timeslices:
    """A minute is good when its success ratio >= threshold; the SLI is good minutes / minutes with traffic."""

    name = "timeslices"

    def __init__(self, good_threshold: float) -> None:
        self.good_threshold = good_threshold

    def sli(self, *, good: int, total: int, minutes: list[tuple[int, int]] | None = None) -> float:
        slices = [(g, t) for g, t in (minutes or []) if t > 0]
        if not slices:
            return good / total if total else 1.0
        ok = sum(1 for g, t in slices if g / t >= self.good_threshold)
        return ok / len(slices)


def make_budgeting(method: Literal["occurrences", "timeslices"], good_threshold: float = 0.999) -> Budgeting:
    return Timeslices(good_threshold) if method == "timeslices" else Occurrences()
