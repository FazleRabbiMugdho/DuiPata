"""Reasoning port adapters: llm (ollama | groq | openrouter, with ordered fallbacks), rules, fault."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from adapters.resilience import CircuitBreaker
from core.config import ConfigBundle

from .fault import FaultReasoningAdapter
from .llm_fallback import FallbackReasoningAdapter
from .llm_groq import GroqReasoningAdapter
from .llm_ollama import OllamaReasoningAdapter
from .llm_openrouter import OpenRouterReasoningAdapter
from .rules import RulesReasoningAdapter


def _build_provider(name: str, cfg: ConfigBundle) -> Any:
    if name == "groq":
        return GroqReasoningAdapter(cfg)
    if name == "openrouter":
        return OpenRouterReasoningAdapter(cfg)
    return OllamaReasoningAdapter(cfg)


def _forced_open_probe(audit_store: Any) -> Any:
    if audit_store is None:
        return None

    def probe() -> bool:
        st = audit_store.platform_state_get("reasoning_forced_open")
        return bool(st) and datetime.fromisoformat(str(st["until"])) > datetime.now(UTC)

    return probe


def _build_llm(cfg: ConfigBundle, audit_store: Any = None, **_: Any) -> Any:
    llm_cfg = cfg.agent.reasoning.llm
    provider = str(llm_cfg.get("provider", "ollama")).lower()
    fallback_provider = str(llm_cfg.get("fallback_provider", "")).lower()
    tertiary_provider = str(llm_cfg.get("tertiary_provider", "")).lower()
    primary = _build_provider(provider, cfg)
    if fallback_provider and fallback_provider != provider:
        cb = cfg.agent.reasoning.circuit_breaker
        primary_breaker = CircuitBreaker(
            f"reasoning:{provider}",
            failures=cb.failures,
            window_s=cb.window_seconds,
            open_s=cb.open_seconds,
        )
        tertiary = None
        tertiary_breaker = None
        fallback_breaker = None
        if tertiary_provider and tertiary_provider not in {provider, fallback_provider}:
            tertiary = _build_provider(tertiary_provider, cfg)
            fallback_breaker = CircuitBreaker(
                f"reasoning:{fallback_provider}",
                failures=cb.failures,
                window_s=cb.window_seconds,
                open_s=cb.open_seconds,
            )
            tertiary_breaker = CircuitBreaker(
                f"reasoning:{tertiary_provider}",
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
            tertiary=tertiary,
            tertiary_breaker=tertiary_breaker,
            tertiary_provider=tertiary_provider,
            fallback_breaker=fallback_breaker,
            forced_open=_forced_open_probe(audit_store),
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
    "OpenRouterReasoningAdapter",
    "REGISTRY",
    "RulesReasoningAdapter",
]
