"""Groq OpenAI-compatible LLM Reasoning adapter (fails cleanly with AiUnavailable if GROQ_API_KEY is unset)."""

from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

from core.config import ConfigBundle
from core.guardrails.output import ATTRIBUTION_PROPOSAL_SCHEMA
from core.models.errors import AiUnavailable
from core.ports.types import RawModelOutput


class GroqReasoningAdapter:
    def __init__(self, cfg: ConfigBundle, transport: Any | None = None) -> None:
        self.cfg = cfg
        gcfg = cfg.agent.reasoning.groq
        self.model = str(gcfg.get("model", "llama-3.3-70b-versatile"))
        self.endpoint = str(gcfg.get("endpoint", "https://api.groq.com/openai/v1")).rstrip("/")
        self.api_key_env = str(gcfg.get("api_key_env", "GROQ_API_KEY"))
        self.timeout_s = float(cfg.agent.reasoning.llm.get("timeout_seconds", 30))
        self._transport = transport

    def _post_chat(
        self,
        *,
        system_prompt: str,
        user_content: str,
        schema: dict[str, Any] | None = None,
    ) -> RawModelOutput:
        api_key = os.environ.get(self.api_key_env, "").strip()
        if not api_key:
            raise AiUnavailable(f"{self.api_key_env} is not set", provider="groq", model=self.model)
        body: dict[str, Any] = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "AttributionProposal", "schema": schema},
            }
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout_s, transport=self._transport) as client:
                resp = client.post(
                    f"{self.endpoint}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            raise AiUnavailable(f"Groq request failed: {exc}", provider="groq", model=self.model) from exc

        ms = int((time.perf_counter() - t0) * 1000)
        text = str((((data.get("choices") or [{}])[0]).get("message") or {}).get("content", ""))
        usage = data.get("usage") or {}
        return RawModelOutput(
            text=text,
            model=str(data.get("model", self.model)),
            tokens_in=int(usage.get("prompt_tokens", 0) or 0),
            tokens_out=int(usage.get("completion_tokens", 0) or 0),
            duration_ms=ms,
        )

    def propose_attribution(self, payload: dict[str, Any]) -> RawModelOutput:
        sys_prompt = str(payload.get("system_prompt", ""))
        user_payload = {k: v for k, v in payload.items() if k != "system_prompt"}
        return self._post_chat(
            system_prompt=sys_prompt,
            user_content=json.dumps(user_payload, default=str),
            schema=ATTRIBUTION_PROPOSAL_SCHEMA,
        )

    def propose_plan(self, payload: dict[str, Any]) -> RawModelOutput:
        sys_prompt = str(payload.get("system_prompt", ""))
        user_payload = {k: v for k, v in payload.items() if k != "system_prompt"}
        return self._post_chat(
            system_prompt=sys_prompt,
            user_content=json.dumps(user_payload, default=str),
            schema=None,
        )

    def narrate(self, facts: dict[str, Any]) -> RawModelOutput:
        return self._post_chat(
            system_prompt="Write 5 concise lines ending with [evidence ids] from verified facts only. Line 5 starts with Unknown:.",
            user_content=json.dumps(facts, default=str),
            schema=None,
        )
