"""Track 1 fills this in (spans, metrics, exemplars). Wave 0 ships no-op stubs with the final signatures."""

from __future__ import annotations

from typing import Any


def setup(target: Any = None) -> None:
    """Called once by the API factory and the worker. No-op until Track 1."""
    return None


def wrap_port(port_name: str, adapter_name: str, port: Any) -> Any:
    """Instrument a port call with a span and a latency/error metric. No-op until Track 1."""
    return port
