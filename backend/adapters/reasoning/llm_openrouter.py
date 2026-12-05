"""OpenRouter OpenAI-compatible LLM Reasoning adapter (3rd fallback tier with budget-safe max_tokens cap)."""

from __future__ import annotations

from typing import Any

from core.config import ConfigBundle

from .llm_openai_compat import OpenAICompatReasoningAdapter


class OpenRouterReasoningAdapter(OpenAICompatReasoningAdapter):
    def __init__(self, cfg: ConfigBundle, transport: Any | None = None) -> None:
        ocfg = getattr(cfg.agent.reasoning, "openrouter", None) or {}
        max_tok = ocfg.get("max_tokens", 2048)
        super().__init__(
            provider="openrouter",
            model=str(ocfg.get("model", "openai/gpt-4o-mini")),
            endpoint=str(ocfg.get("endpoint", "https://openrouter.ai/api/v1")),
            api_key_env=str(ocfg.get("api_key_env", "OPENROUTER_API_KEY")),
            timeout_s=float(ocfg.get("timeout_seconds", cfg.agent.reasoning.llm.get("timeout_seconds", 30))),
            max_tokens=int(max_tok) if max_tok is not None else None,
            extra_headers={
                "HTTP-Referer": str(ocfg.get("referer", "https://dui-pata.vercel.app")),
                "X-Title": str(ocfg.get("title", "DuiPata")),
            },
            transport=transport,
        )
