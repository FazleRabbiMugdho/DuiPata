"""Shared OpenAI-compatible chat completions Reasoning adapter (Groq, OpenRouter)."""

from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

from core.guardrails.output import ATTRIBUTION_PROPOSAL_SCHEMA
from core.models.errors import AiUnavailable
from core.ports.types import RawModelOutput


class OpenAICompatReasoningAdapter:
    """Base adapter for OpenAI-compatible `/chat/completions` LLM providers."""

    def __init__(
        self,
        *,
        provider: str,
        model: str,
        endpoint: str,
        api_key_env: str,
        timeout_s: float = 30.0,
        max_tokens: int | None = None,
        extra_headers: dict[str, str] | None = None,
        transport: Any | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self.endpoint = endpoint.rstrip("/")
        self.api_key_env = api_key_env
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens
        self.extra_headers = extra_headers or {}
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
            raise AiUnavailable(f"{self.api_key_env} is not set", provider=self.provider, model=self.model)
        body: dict[str, Any] = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        if self.max_tokens is not None and self.max_tokens > 0:
            body["max_tokens"] = self.max_tokens
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "AttributionProposal", "schema": schema},
            }
        headers = {"Authorization": f"Bearer {api_key}", **self.extra_headers}
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout_s, transport=self._transport) as client:
                resp = client.post(
                    f"{self.endpoint}/chat/completions",
                    headers=headers,
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            raise AiUnavailable(
                f"{self.provider.capitalize()} request failed: {exc}",
                provider=self.provider,
                model=self.model,
            ) from exc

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
            system_prompt=(
                "Write 5 concise lines ending with [evidence ids] from verified facts only. "
                "Line 5 starts with Unknown:."
            ),
            user_content=json.dumps(facts, default=str),
            schema=None,
        )
