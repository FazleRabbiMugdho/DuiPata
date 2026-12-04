"""Reasoning port adapters: llm (ollama | groq), rules, fault."""

from __future__ import annotations

from typing import Any

from core.config import ConfigBundle

from .fault import FaultReasoningAdapter
from .llm_groq import GroqReasoningAdapter
from .llm_ollama import OllamaReasoningAdapter
from .rules import RulesReasoningAdapter


def _build_llm(cfg: ConfigBundle, **_: Any) -> Any:
    provider = str(cfg.agent.reasoning.llm.get("provider", "ollama")).lower()
    if provider == "groq":
        return GroqReasoningAdapter(cfg)
    return OllamaReasoningAdapter(cfg)


REGISTRY = {
    "llm": _build_llm,
    "rules": lambda cfg, **_: RulesReasoningAdapter(cfg),
    "fault": lambda cfg, **_: FaultReasoningAdapter(cfg),
}

__all__ = [
    "FaultReasoningAdapter",
    "GroqReasoningAdapter",
    "OllamaReasoningAdapter",
    "REGISTRY",
    "RulesReasoningAdapter",
]
