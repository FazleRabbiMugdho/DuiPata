"""Preferred SLI path: the stored request rows, aggregated by the store (SQL GROUP BY, milliseconds for 30k rows)."""

from __future__ import annotations

from typing import Any

from .exclusions import Bucket

GROUP = ["minute", "route", "outcome", "is_canary", "mesh_rejected", "attempt_number"]


def load_buckets(store: Any, run_id: str) -> list[Bucket]:
    rows = store.aggregate_requests(run_id, GROUP)
    return [
        Bucket(
            error=b.bucket["outcome"] != "success",
            is_canary=bool(b.bucket["is_canary"]),
            mesh_rejected=bool(b.bucket["mesh_rejected"]),
            attempt=int(b.bucket["attempt_number"]),
            count=b.count,
            route=b.bucket["route"],
            minute=b.bucket["minute"],
        )
        for b in rows
    ]


def minute_slices(buckets: list[Bucket], keep) -> list[tuple[int, int]]:  # type: ignore[no-untyped-def]
    """(good, total) per minute over the rows `keep` accepts, for the Timeslices strategy."""
    per: dict[Any, list[int]] = {}
    for b in buckets:
        if not keep(b):
            continue
        g = per.setdefault(b.minute, [0, 0])
        g[1] += b.count
        g[0] += 0 if b.error else b.count
    return [(g, t) for _, (g, t) in sorted(per.items(), key=lambda kv: str(kv[0]))]
