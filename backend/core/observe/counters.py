"""R8 evaluator over 1-minute cumulative counters: resets, scrape gaps (None), windows ending at decision time."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from core.models.telemetry import MetricSeries


@dataclass(frozen=True)
class Increase:
    value: float
    points: int  # points that contributed (a None or the first point contributes none)
    gaps: int  # None points inside the window
    resets: int

    @property
    def no_data(self) -> bool:
        return self.points == 0


def increase(values: Sequence[float | None], n: int | None = None) -> Increase:
    """Counter increase over the LAST n intervals (all when None).

    Reset rule (Prometheus): a value lower than the previous one means the counter restarted, so the new value counts in full.
    A None (scrape gap) is skipped and the next real point is compared with the last real one: a gap never reads as zero.
    """
    vals = list(values) if n is None else list(values)[-(n + 1) :]
    total, used, gaps, resets = 0.0, 0, 0, 0
    prev: float | None = None
    for v in vals:
        if v is None:
            gaps += 1
            continue
        if prev is not None:
            if v < prev:
                total += v
                resets += 1
            else:
                total += v - prev
            used += 1
        prev = v
    return Increase(total, used, gaps, resets)


def series_increase(s: MetricSeries, n: int | None = None, secs: int | None = None) -> Increase:
    """Increase over the last n intervals, or over the last `secs` seconds measured by timestamp.

    Timestamp windows give the same answer for contiguous data and stay correct when a source omits the gap points
    altogether (Prometheus does), which is what lets the fixture and live paths agree."""
    if secs is not None and s.points:
        end = s.points[-1].ts
        return increase([p.value for p in s.points if p.ts >= end - timedelta(seconds=secs)])
    return increase([p.value for p in s.points], n)


def sum_increase(series: Sequence[MetricSeries], n: int | None = None, secs: int | None = None) -> Increase:
    parts = [series_increase(s, n, secs) for s in series]
    return Increase(
        sum(p.value for p in parts),
        sum(p.points for p in parts),
        sum(p.gaps for p in parts),
        sum(p.resets for p in parts),
    )


def points_for(window_seconds: int, step_seconds: int) -> int:
    return max(1, window_seconds // step_seconds)
