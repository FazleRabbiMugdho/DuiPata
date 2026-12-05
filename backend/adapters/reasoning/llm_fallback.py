"""Fallback LLM Reasoning adapter: ordered chain (e.g. Groq -> local Ollama -> OpenRouter)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from adapters.resilience import CircuitBreaker
from core.ports.types import RawModelOutput

logger = logging.getLogger(__name__)


class FallbackReasoningAdapter:
    """Tries `primary` -> `fallback` -> optional `tertiary` with per-tier circuit breakers."""

    def __init__(
        self,
        primary: Any,
        fallback: Any,
        *,
        primary_breaker: CircuitBreaker | None = None,
        primary_provider: str = "groq",
        fallback_provider: str = "ollama",
        tertiary: Any | None = None,
        tertiary_breaker: CircuitBreaker | None = None,
        tertiary_provider: str = "",
        fallback_breaker: CircuitBreaker | None = None,
        forced_open: Callable[[], bool] | None = None,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.primary_breaker = primary_breaker
        self.primary_provider = primary_provider
        self.fallback_provider = fallback_provider
        self.tertiary = tertiary
        self.tertiary_breaker = tertiary_breaker
        self.tertiary_provider = tertiary_provider
        self.fallback_breaker = fallback_breaker
        self.forced_open = forced_open  # POST /faults/llm_outage: skip the primary while True
        self._last_used: str = "primary"

    def _invoke(
        self, tier_name: str, adapter: Any, breaker: CircuitBreaker | None, method: str, arg: dict[str, Any]
    ) -> RawModelOutput:
        if tier_name == "primary" and self.forced_open is not None and self.forced_open():
            raise RuntimeError("reasoning forced open by fault injection")
        fn = getattr(adapter, method)
        return breaker.call(fn, arg) if breaker is not None else fn(arg)

    def _call(self, method: str, arg: dict[str, Any]) -> RawModelOutput:
        tiers: list[tuple[str, str, Any, CircuitBreaker | None]] = [
            ("primary", self.primary_provider, self.primary, self.primary_breaker),
            ("fallback", self.fallback_provider, self.fallback, self.fallback_breaker),
        ]
        if self.tertiary is not None:
            tiers.append(("tertiary", self.tertiary_provider, self.tertiary, self.tertiary_breaker))

        last_exc: Exception | None = None
        for idx, (slot, pname, adapter, breaker) in enumerate(tiers):
            try:
                out = self._invoke(slot, adapter, breaker, method, arg)
                self._last_used = slot
                return out
            except Exception as exc:
                last_exc = exc
                if idx + 1 < len(tiers):
                    next_name = tiers[idx + 1][1]
                    logger.warning(
                        "%s reasoning adapter (%s) failed on %s (%s); falling back to %s",
                        slot.capitalize(),
                        pname,
                        method,
                        exc,
                        next_name,
                    )
        assert last_exc is not None
        raise last_exc

    def status(self) -> dict[str, Any]:
        pb_state = self.primary_breaker.state if self.primary_breaker is not None else "closed"
        if self.forced_open is not None and self.forced_open():
            pb_state = "open"
        if self._last_used == "tertiary" and self.tertiary is not None:
            active_provider, active_adapter = self.tertiary_provider, self.tertiary
        elif pb_state == "open" or self._last_used == "fallback":
            active_provider, active_adapter = self.fallback_provider, self.fallback
        else:
            active_provider, active_adapter = self.primary_provider, self.primary

        out: dict[str, Any] = {
            "primary_provider": self.primary_provider,
            "primary_model": getattr(self.primary, "model", None),
            "fallback_provider": self.fallback_provider,
            "fallback_model": getattr(self.fallback, "model", None),
            "primary_breaker": pb_state,
            "active_provider": active_provider,
            "active_model": getattr(active_adapter, "model", None),
        }
        if self.tertiary is not None:
            out["tertiary_provider"] = self.tertiary_provider
            out["tertiary_model"] = getattr(self.tertiary, "model", None)
        return out

    def propose_attribution(self, payload: dict[str, Any]) -> RawModelOutput:
        return self._call("propose_attribution", payload)

    def propose_plan(self, payload: dict[str, Any]) -> RawModelOutput:
        return self._call("propose_plan", payload)

    def narrate(self, facts: dict[str, Any]) -> RawModelOutput:
        return self._call("narrate", facts)
