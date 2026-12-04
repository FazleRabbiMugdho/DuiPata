"""Parametrised contract runner (Track 4 Prompt 1; A19 "Swap live").

Each track registers a Case per port: the same normalised query run against the fixture
adapter and the live adapter over HTTP. If the live backend is unreachable the case skips
with the reason, so `make check` never turns a missing docker stack into a false failure.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import pytest

LIVE_BASE = os.environ.get("DUIPATA_API_BASE", "http://localhost:8080")


def live_get(path: str) -> Any:
    req = urllib.request.Request(f"{LIVE_BASE}{path}")
    with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310 (local demo URL only)
        return json.load(r)


def live_reason() -> str | None:
    try:
        live_get("/healthz")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def normalise(value: Any) -> Any:
    """Drop volatile fields, sort mappings and round floats so two adapters compare on meaning."""
    if isinstance(value, dict):
        return {k: normalise(v) for k, v in sorted(value.items()) if k not in VOLATILE}
    if isinstance(value, list):
        return [normalise(v) for v in value]
    if isinstance(value, float):
        return round(value, 6)
    return value


VOLATILE = {"updated_at", "ts", "started_at", "committed_at", "measured_at", "config_snapshot_id"}


@dataclass
class Case:
    name: str
    fixture: Callable[[], Any]
    live: Callable[[str], Any]
    select: Callable[[Any], Any] = field(default=lambda x: x)
    normalise: Callable[[Any], Any] = normalise


def check(cases: Iterable[Case]) -> None:
    reason = live_reason()
    if reason:
        pytest.skip(f"live backend unreachable at {LIVE_BASE}: {reason}")
    for case in cases:
        expected = case.normalise(case.select(case.fixture()))
        observed = case.normalise(case.select(case.live(LIVE_BASE)))
        assert observed == expected, f"{case.name}: fixture and live disagree"
