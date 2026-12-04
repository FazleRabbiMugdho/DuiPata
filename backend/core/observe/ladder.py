"""The multi-window burn ladder (R1, §16 FAQ). A tier fires only when BOTH its long and short window burn >= factor."""

from __future__ import annotations

from core.config import LadderTier
from core.models.slo import BurnWindow, TierDecision

from .durations import parse_duration

ASSUMPTION_NOTE = {
    "sustained": "History assumed sustained: the observed rate is taken to hold for every longer window (statement §17 #5).",
    "clean": "History assumed clean before the data window: a longer window sees the same failures over more traffic (statement §17 #5).",
}


def burn_of(error_rate: float, objective: float) -> float:
    budget = 1.0 - objective
    if budget <= 0:
        raise ValueError("objective must be below 1.0")
    return error_rate / budget


def window_names(tiers: list[LadderTier]) -> list[str]:
    seen: dict[str, int] = {}
    for t in tiers:
        for w in (t.short, t.long):
            seen[w] = parse_duration(w)
    return sorted(seen, key=seen.get)  # type: ignore[arg-type]


def compute_windows(
    errors: int, total: int, data_seconds: int, objective: float, tiers: list[LadderTier], history: str
) -> list[BurnWindow]:
    """Burn per window. Inside the data window the observed rate stands; beyond it the history assumption decides."""
    rate_obs = errors / total if total else 0.0
    rps = total / data_seconds if data_seconds else 0.0
    out: list[BurnWindow] = []
    for w in window_names(tiers):
        secs = parse_duration(w)
        if history == "sustained" or secs <= data_seconds or rps == 0:
            rate = rate_obs
            wt = int(rps * secs) if rps else total
            we = round(rate * wt)
        else:  # clean: only the observed failures, spread over the whole window's traffic
            wt = int(rps * secs)
            we = errors
            rate = errors / wt
        out.append(
            BurnWindow(
                window=w,
                error_rate=round(rate, 6),
                burn=round(burn_of(rate, objective), 1),
                good=wt - we,
                total=wt,
            )
        )
    return out


def evaluate_tiers(windows: list[BurnWindow], tiers: list[LadderTier]) -> list[TierDecision]:
    """Fires only when BOTH windows burn. A window with no usable points is NO_DATA: the tier cannot fire on it, and it says so."""
    by = {w.window: w for w in windows}
    out = []
    for t in tiers:
        lw, sw = by[t.long], by[t.short]
        no_data = lw.no_data or sw.no_data
        fired = (not no_data) and lw.burn >= t.factor and sw.burn >= t.factor
        out.append(
            TierDecision(
                tier=t.tier,
                long=t.long,
                short=t.short,
                factor=t.factor,
                long_burn=lw.burn,
                short_burn=sw.burn,
                fired=fired,
                action=t.action,
                state="no_data" if no_data else ("firing" if fired else "ok"),
            )
        )
    return out
