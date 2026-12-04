"""Track 1: periodic alert evaluation, source health, metrics export. Empty in Wave 0."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

HANDLERS: dict[str, Callable[..., Any]] = {}
PERIODIC: dict[str, tuple[float, Callable[..., Any]]] = {}  # name -> (interval_s, fn(store))
