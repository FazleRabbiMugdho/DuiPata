"""Part II (R8): availability, latency, per-merchant and per-route SLIs from 72 h of 1-minute cumulative counters.

The availability join is an [A] assumption stated in the UI: errors = the edge service's destination 5xx PLUS the 5xx its
own calls to downstream services reported at the source, over the destination total. Service names come from config and
the run's edge path, never from code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.config import LadderTier
from core.models.slo import BurnWindow, TierDecision
from core.models.telemetry import MetricSeries

from .counters import Increase, increase, points_for, sum_increase
from .durations import parse_duration
from .ladder import burn_of, evaluate_tiers, window_names

REQ = "istio_requests_total"
BUCKET = "istio_request_duration_milliseconds_bucket"
MERCHANT = "payments_requests_total"
JOIN_NOTE = "[A] Availability = destination 5xx + 5xx reported at the source by the edge service's own calls, over the destination total."


def flatten(x: Any) -> list[str]:
    return [i for e in x for i in flatten(e)] if isinstance(x, list) else [x]


def callees_of(edge_path: Any, edge: str) -> list[str]:
    """Services downstream of the edge service in the run's edge path."""
    flat = flatten(edge_path or [])
    return flat[flat.index(edge) + 1 :] if edge in flat else []


def _is5(s: MetricSeries) -> bool:
    return s.labels.get("response_code", "").startswith("5")


def _dest(series: list[MetricSeries], edge: str) -> list[MetricSeries]:
    return [
        s
        for s in series
        if s.name == REQ
        and s.labels.get("reporter") == "destination"
        and s.labels.get("destination_service") == edge
    ]


def edge_groups(series: list[MetricSeries], edge: str, callees: list[str]) -> dict[str, list[MetricSeries]]:
    dest = [s for s in _dest(series, edge) if "route" not in s.labels and "pod" not in s.labels]
    src = [
        s
        for s in series
        if s.name == REQ
        and s.labels.get("reporter") == "source"
        and _is5(s)
        and s.labels.get("source_workload", edge) == edge
        and (not callees or s.labels.get("destination_service") in callees)
    ]
    return {"total": dest, "errors": [s for s in dest if _is5(s)] + src}


def window_of(name: str, errors: Increase, total: Increase) -> BurnWindow:
    gap = errors.gaps + total.gaps
    nd = total.points == 0
    rate = 0.0 if nd or total.value <= 0 else errors.value / total.value
    t, e = int(round(total.value)), int(round(errors.value))
    return BurnWindow(
        window=name,
        error_rate=round(rate, 6),
        burn=0.0,
        good=max(t - e, 0),
        total=t,
        gap_points=gap,
        no_data=nd,
    )


def _burned(w: BurnWindow, objective: float) -> BurnWindow:
    return w.model_copy(update={"burn": round(burn_of(w.error_rate, objective), 1)})


def windows_over(
    tiers: list[LadderTier], step: int, objective: float, err: list[MetricSeries], tot: list[MetricSeries]
) -> list[BurnWindow]:
    out = []
    for name in window_names(tiers):
        secs = parse_duration(name)
        out.append(
            _burned(window_of(name, sum_increase(err, secs=secs), sum_increase(tot, secs=secs)), objective)
        )
    return out


def availability(
    series: list[MetricSeries],
    edge: str,
    callees: list[str],
    tiers: list[LadderTier],
    step: int,
    objective: float,
):
    g = edge_groups(series, edge, callees)
    w = windows_over(tiers, step, objective, g["errors"], g["total"])
    return w, evaluate_tiers(w, tiers)


@dataclass
class Latency:
    threshold_ms: int
    bucket: str | None
    windows: list[BurnWindow] = field(default_factory=list)
    tiers: list[TierDecision] = field(default_factory=list)
    gap: str | None = None


def latency(
    series: list[MetricSeries],
    edge: str,
    threshold_ms: int,
    tiers: list[LadderTier],
    step: int,
    objective: float,
) -> Latency:
    """Good = observations <= threshold. The fixture buckets are cumulative 'le' counters: 100 / 300 / 1000 / +Inf."""
    b = [
        s
        for s in series
        if s.name == BUCKET
        and s.labels.get("destination_service") == edge
        and s.labels.get("reporter", "destination") == "destination"
    ]
    les = sorted({s.labels["le"] for s in b if s.labels.get("le", "+Inf") != "+Inf"}, key=float)
    ok = [x for x in les if float(x) <= threshold_ms]
    if not b or not ok:
        return Latency(
            threshold_ms,
            None,
            gap=f"no histogram bucket at or below {threshold_ms} ms for {edge}: latency SLI unavailable",
        )
    le = ok[-1]
    good_s = [s for s in b if s.labels.get("le") == le]
    all_s = [s for s in b if s.labels.get("le") == "+Inf"]
    out = []
    for name in window_names(tiers):
        secs = parse_duration(name)
        good, tot = sum_increase(good_s, secs=secs), sum_increase(all_s, secs=secs)
        bad = Increase(max(tot.value - good.value, 0.0), tot.points, tot.gaps + good.gaps, 0)
        out.append(_burned(window_of(name, bad, tot), objective))
    return Latency(threshold_ms, le, out, evaluate_tiers(out, tiers))


@dataclass
class Subject:
    """A merchant or a route judged on its own."""

    name: str
    windows: list[BurnWindow]
    tiers: list[TierDecision]
    long_total: int
    long_errors: int
    low_traffic: bool
    breach: bool

    def describe(self, min_events: int) -> str:
        if self.low_traffic:
            return f"low traffic: {self.long_errors} {self._fail()} in {self.long_total} requests; below {min_events}, so it cannot page"
        return f"{self.long_errors} {self._fail()} in {self.long_total} requests"

    def _fail(self) -> str:
        return "failure" if self.long_errors == 1 else "failures"


def judge(
    name: str,
    err: list[MetricSeries],
    tot: list[MetricSeries],
    tiers: list[LadderTier],
    step: int,
    objective: float,
    min_events: int,
) -> Subject:
    """A subject pages only if some fired tier has at least `min_events` requests in BOTH its windows (the low-traffic guard)."""
    w = windows_over(tiers, step, objective, err, tot)
    t = evaluate_tiers(w, tiers)
    by = {x.window: x for x in w}
    fired = [x for x in t if x.fired]
    qualifying = [x for x in fired if min(by[x.long].total or 0, by[x.short].total or 0) >= min_events]
    pick = max(qualifying or fired, key=lambda x: x.factor, default=None)
    if pick is None:
        last = w[-1]
        return Subject(
            name, w, t, int(last.total or 0), round(last.error_rate * (last.total or 0)), False, False
        )
    sw = by[pick.short]
    return Subject(
        name,
        w,
        t,
        int(sw.total or 0),
        round(sw.error_rate * (sw.total or 0)),
        not qualifying,
        bool(qualifying),
    )


def merchants(
    series: list[MetricSeries],
    label: str,
    tiers: list[LadderTier],
    step: int,
    objective: float,
    min_events: int,
) -> list[Subject]:
    names = sorted({s.labels[label] for s in series if s.name == MERCHANT and label in s.labels})
    out = []
    for m in names:
        mine = [s for s in series if s.name == MERCHANT and s.labels.get(label) == m]
        err = [s for s in mine if s.labels.get("outcome") != "success"]
        out.append(judge(m, err, mine, tiers, step, objective, min_events))
    return out


def routes(
    series: list[MetricSeries],
    edge: str,
    tiers: list[LadderTier],
    step: int,
    objective: float,
    min_events: int,
) -> list[Subject]:
    mine = [s for s in _dest(series, edge) if "route" in s.labels]
    out = []
    for r in sorted({s.labels["route"] for s in mine}):
        rs = [s for s in mine if s.labels["route"] == r]
        out.append(judge(r, [s for s in rs if _is5(s)], rs, tiers, step, objective, min_events))
    return out


def minute_deltas(values: list[float | None]) -> list[float | None]:
    """Per-minute increase with the reset rule; a gap yields None so Timeslices skips it."""
    out: list[float | None] = []
    prev: float | None = None
    for v in values:
        if v is None:
            out.append(None)
            continue
        out.append(None if prev is None else (v if v < prev else v - prev))
        prev = v
    return out


def timeslice_sli(err: list[MetricSeries], tot: list[MetricSeries], n: int, good_threshold: float) -> float:
    """A minute is good when its success ratio >= good_threshold; SLI = good minutes / minutes with traffic."""

    def total_at(group: list[MetricSeries]) -> list[float | None]:
        cols = [minute_deltas([p.value for p in s.points][-(n + 1) :]) for s in group]
        return (
            [
                None if any(c[i] is None for c in cols) else sum(c[i] for c in cols)
                for i in range(len(cols[0]))
            ]
            if cols
            else []
        )

    t, e = total_at(tot), total_at(err)
    good = used = 0
    for tv, ev in zip(t, e if e else [0.0] * len(t), strict=False):
        if tv is None or tv <= 0:
            continue
        used += 1
        good += 1 if (1 - (ev or 0.0) / tv) >= good_threshold else 0
    return good / used if used else 1.0


def _prefix(group: list[MetricSeries]) -> list[float]:
    """Cumulative per-minute increase of a group of series (gaps add nothing). prefix[i] = events up to and including minute i."""
    cols = [minute_deltas([p.value for p in s.points]) for s in group]
    n = len(cols[0]) if cols else 0
    out, acc = [], 0.0
    for i in range(n):
        acc += sum((c[i] or 0.0) for c in cols)
        out.append(acc)
    return out


def first_fire(
    err: list[MetricSeries],
    tot: list[MetricSeries],
    tier: LadderTier,
    step: int,
    objective: float,
    from_index: int = 0,
) -> int | None:
    """Minute index at which `tier` (long AND short windows) first fires when evaluated minute by minute. Shows ordering."""
    if not tot:
        return None
    pe, pt = _prefix(err), _prefix(tot)
    nl, ns = points_for(parse_duration(tier.long), step), points_for(parse_duration(tier.short), step)

    def burn_at(i: int, n: int) -> float:
        t = pt[i] - (pt[i - n] if i >= n else 0.0)
        e = pe[i] - (pe[i - n] if i >= n else 0.0)
        return burn_of(e / t, objective) if t > 0 else 0.0

    for i in range(max(nl, ns, from_index), len(pt)):
        if burn_at(i, nl) >= tier.factor and burn_at(i, ns) >= tier.factor:
            return i
    return None


def first_increase(series: list[MetricSeries], from_index: int = 0) -> int | None:
    """First minute at which any of these counters grew: for example the first 503 UO."""
    cols = [minute_deltas([p.value for p in s.points]) for s in series]
    for i in range(from_index, len(cols[0]) if cols else 0):
        if any((c[i] or 0) > 0 for c in cols):
            return i
    return None


def first_short_breach(
    bad: list[MetricSeries],
    total: list[MetricSeries],
    window_points: int,
    factor: float,
    objective: float,
    from_index: int = 0,
) -> int | None:
    """First minute at which the short window alone burns >= factor."""
    pb, pt = _prefix(bad), _prefix(total)
    for i in range(max(window_points, from_index), len(pt)):
        t, b = pt[i] - pt[i - window_points], pb[i] - pb[i - window_points]
        if t > 0 and burn_of(b / t, objective) >= factor:
            return i
    return None


def spark(
    err: list[MetricSeries],
    tot: list[MetricSeries],
    window_points: int,
    objective: float,
    buckets: int = 144,
    marks: list[MetricSeries] | None = None,
) -> dict[str, Any]:
    """A rolling burn line for the S3 sparkline, downsampled to `buckets` points, with scrape gaps and counter resets marked.

    A gap is reported as a hatched band by index, never as a zero point; a reset is a marker, not a drop to zero."""
    n = len(tot[0].points) if tot else 0
    if not n:
        return {"points": [], "gaps": [], "resets": [], "n": 0}
    pe, pt = _prefix(err), _prefix(tot)
    step = max(1, n // buckets)
    pts = []
    for i in range(window_points, n, step):
        t, e = pt[i] - pt[i - window_points], pe[i] - pe[i - window_points]
        pts.append([i, round(burn_of(e / t, objective), 2) if t > 0 else None])
    gap_idx = sorted({i for s in [*err, *tot] for i, p in enumerate(s.points) if p.value is None})
    bands: list[list[int]] = []
    for i in gap_idx:
        if bands and i == bands[-1][1] + 1:
            bands[-1][1] = i
        else:
            bands.append([i, i])
    resets = sorted(
        {
            i
            for s in (marks if marks is not None else [*err, *tot])
            for i, (a, b) in enumerate(zip(s.points, s.points[1:], strict=False), start=1)
            if a.value is not None and b.value is not None and b.value < a.value
        }
    )
    return {"points": pts, "gaps": bands, "resets": resets, "n": n}


def bad_series(good: list[MetricSeries], total: list[MetricSeries]) -> list[MetricSeries]:
    """A histogram's 'slower than the threshold' count as a monotonic series: the running sum of per-minute (total - good).

    Subtracting two cumulative counters directly can dip below its previous value and read as a counter reset; subtracting
    their per-minute increases cannot."""
    out = []
    for g, t in zip(good, total, strict=False):
        dg, dt = minute_deltas([p.value for p in g.points]), minute_deltas([p.value for p in t.points])
        acc, pts = 0.0, []
        for p, a, b in zip(t.points, dg, dt, strict=True):
            if a is None or b is None:
                pts.append(p.model_copy(update={"value": None}))
                continue
            acc += max(b - a, 0.0)
            pts.append(p.model_copy(update={"value": acc}))
        out.append(t.model_copy(update={"points": pts}))
    return out


__all__ = [
    "first_increase",
    "first_short_breach",
    "JOIN_NOTE",
    "Latency",
    "Subject",
    "availability",
    "bad_series",
    "callees_of",
    "edge_groups",
    "first_fire",
    "increase",
    "latency",
    "merchants",
    "routes",
    "timeslice_sli",
]
