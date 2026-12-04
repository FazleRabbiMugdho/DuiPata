"""Fallback LLM Reasoning adapter: tries primary (e.g. Groq) and falls back to secondary (e.g. local Ollama)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from adapters.resilience import CircuitBreaker
from core.ports.types import RawModelOutput

logger = logging.getLogger(__name__)


class FallbackReasoningAdapter:
    """Tries `primary` (optionally guarded by `primary_breaker`) and falls back to `fallback` on any error."""

    def __init__(
        self,
        primary: Any,
        fallback: Any,
        *,
        primary_breaker: CircuitBreaker | None = None,
        primary_provider: str = "groq",
        fallback_provider: str = "ollama",
        forced_open: Callable[[], bool] | None = None,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.primary_breaker = primary_breaker
        self.primary_provider = primary_provider
        self.fallback_provider = fallback_provider
        self.forced_open = forced_open  # POST /faults/llm_outage: skip the primary while True
        self._last_used: str = "primary"

    def _call(self, method: str, arg: dict[str, Any]) -> RawModelOutput:
        try:
            if self.forced_open is not None and self.forced_open():
                raise RuntimeError("reasoning forced open by fault injection")
            fn = getattr(self.primary, method)
            if self.primary_breaker is not None:
                out = self.primary_breaker.call(fn, arg)
            else:
                out = fn(arg)
            self._last_used = "primary"
            return out
        except Exception as exc:
            logger.warning(
                "Primary reasoning adapter failed on %s (%s); falling back to local adapter", method, exc
            )
            out = getattr(self.fallback, method)(arg)
            self._last_used = "fallback"
            return out

    def status(self) -> dict[str, Any]:
        pb_state = self.primary_breaker.state if self.primary_breaker is not None else "closed"
        if self.forced_open is not None and self.forced_open():
            pb_state = "open"
        using_fallback = pb_state == "open" or self._last_used == "fallback"
        active_adapter = self.fallback if using_fallback else self.primary
        return {
            "primary_provider": self.primary_provider,
            "primary_model": getattr(self.primary, "model", None),
            "fallback_provider": self.fallback_provider,
            "fallback_model": getattr(self.fallback, "model", None),
            "primary_breaker": pb_state,
            "active_provider": self.fallback_provider if using_fallback else self.primary_provider,
            "active_model": getattr(active_adapter, "model", None),
        }

    def propose_attribution(self, payload: dict[str, Any]) -> RawModelOutput:
        return self._call("propose_attribution", payload)

    def propose_plan(self, payload: dict[str, Any]) -> RawModelOutput:
        return self._call("propose_plan", payload)

    def narrate(self, facts: dict[str, Any]) -> RawModelOutput:
        return self._call("narrate", facts)
