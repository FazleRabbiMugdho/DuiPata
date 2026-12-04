"""Reasoning port adapters: llm (ollama | groq, with optional fallback), rules, fault."""

from __future__ import annotations

from typing import Any

from adapters.resilience import CircuitBreaker
from core.config import ConfigBundle

from .fault import FaultReasoningAdapter
from .llm_fallback import FallbackReasoningAdapter
from .llm_groq import GroqReasoningAdapter
from .llm_ollama import OllamaReasoningAdapter
from .rules import RulesReasoningAdapter


def _build_provider(name: str, cfg: ConfigBundle) -> Any:
    if name == "groq":
        return GroqReasoningAdapter(cfg)
    return OllamaReasoningAdapter(cfg)


def _build_llm(cfg: ConfigBundle, **_: Any) -> Any:
    llm_cfg = cfg.agent.reasoning.llm
    provider = str(llm_cfg.get("provider", "ollama")).lower()
    fallback_provider = str(llm_cfg.get("fallback_provider", "")).lower()
    primary = _build_provider(provider, cfg)
    if fallback_provider and fallback_provider != provider:
        cb = cfg.agent.reasoning.circuit_breaker
        primary_breaker = CircuitBreaker(
            f"reasoning:{provider}",
            failures=cb.failures,
            window_s=cb.window_seconds,
            open_s=cb.open_seconds,
        )
        return FallbackReasoningAdapter(
            primary,
            _build_provider(fallback_provider, cfg),
            primary_breaker=primary_breaker,
            primary_provider=provider,
            fallback_provider=fallback_provider,
        )
    return primary


REGISTRY = {
    "llm": _build_llm,
    "rules": lambda cfg, **_: RulesReasoningAdapter(cfg),
    "fault": lambda cfg, **_: FaultReasoningAdapter(cfg),
}

__all__ = [
    "FallbackReasoningAdapter",
    "FaultReasoningAdapter",
    "GroqReasoningAdapter",
    "OllamaReasoningAdapter",
    "REGISTRY",
    "RulesReasoningAdapter",
]
