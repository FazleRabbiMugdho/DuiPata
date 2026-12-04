"""Track 3: execute_action, saga_step, notify, approval_timeout, gitops_tick. Empty in Wave 0."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

HANDLERS: dict[str, Callable[..., Any]] = {}
PERIODIC: dict[str, tuple[float, Callable[..., Any]]] = {}
