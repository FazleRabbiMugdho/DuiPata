"""Groq OpenAI-compatible LLM Reasoning adapter (fails cleanly with AiUnavailable if GROQ_API_KEY is unset)."""

from __future__ import annotations

from typing import Any

from core.config import ConfigBundle

from .llm_openai_compat import OpenAICompatReasoningAdapter


class GroqReasoningAdapter(OpenAICompatReasoningAdapter):
    def __init__(self, cfg: ConfigBundle, transport: Any | None = None) -> None:
        gcfg = cfg.agent.reasoning.groq
        super().__init__(
            provider="groq",
            model=str(gcfg.get("model", "openai/gpt-oss-20b")),
            endpoint=str(gcfg.get("endpoint", "https://api.groq.com/openai/v1")),
            api_key_env=str(gcfg.get("api_key_env", "GROQ_API_KEY")),
            timeout_s=float(cfg.agent.reasoning.llm.get("timeout_seconds", 30)),
            transport=transport,
        )
