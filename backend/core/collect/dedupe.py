"""Catch-up without double counting: the same span or log arriving twice (a Collector retry, a replay after an outage) is one record."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from core.models.telemetry import LogLine, TraceSpan


def span_key(s: TraceSpan) -> tuple[str, str]:
    return (s.trace_id, s.span_id)


def log_hash(ln: LogLine) -> str:
    raw = json.dumps([ln.timestamp.isoformat(), ln.service, ln.message, ln.trace_id], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def dedupe_spans(spans: list[TraceSpan]) -> list[TraceSpan]:
    seen: set[tuple[str, str]] = set()
    out = []
    for s in spans:
        if span_key(s) not in seen:
            seen.add(span_key(s))
            out.append(s)
    return out


def dedupe_logs(lines: list[LogLine]) -> list[LogLine]:
    seen: set[str] = set()
    out = []
    for ln in lines:
        h = log_hash(ln)
        if h not in seen:
            seen.add(h)
            out.append(ln)
    return out


def stable_log_id(ln: LogLine) -> str:
    """A log from a live source has no fixture id: derive one from its content, so a re-delivery has the same id."""
    return "LOG-" + log_hash(ln)[:12]


def merge_counts(counts: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    return {k: counts.get(k, 0) + new.get(k, 0) for k in {*counts, *new}}
