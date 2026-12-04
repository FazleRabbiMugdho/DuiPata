"""Ollama LLM Reasoning adapter (POST /api/chat with strict JSON schema format, temperature 0)."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from core.config import ConfigBundle
from core.guardrails.output import ATTRIBUTION_PROPOSAL_SCHEMA
from core.models.errors import AiUnavailable
from core.ports.types import RawModelOutput


class OllamaReasoningAdapter:
    def __init__(self, cfg: ConfigBundle, transport: Any | None = None) -> None:
        self.cfg = cfg
        llm_cfg = cfg.agent.reasoning.llm
        self.model = str(llm_cfg.get("model", "qwen3:8b"))
        self.endpoint = str(llm_cfg.get("endpoint", "http://localhost:11434")).rstrip("/")
        self.timeout_s = float(llm_cfg.get("timeout_seconds", 30))
        self.num_ctx = int(llm_cfg.get("num_ctx", 16384))
        self._transport = transport

    def _post_chat(
        self,
        *,
        system_prompt: str,
        user_content: str,
        fmt: dict[str, Any] | str | None = None,
    ) -> RawModelOutput:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
            "stream": False,
        }
        if fmt is not None:
            body["format"] = fmt
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout_s, transport=self._transport) as client:
                resp = client.post(f"{self.endpoint}/api/chat", json=body)
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            raise AiUnavailable(f"Ollama request failed: {exc}", provider="ollama", model=self.model) from exc

        ms = int((time.perf_counter() - t0) * 1000)
        msg = data.get("message") or {}
        text = str(msg.get("content", ""))
        return RawModelOutput(
            text=text,
            model=str(data.get("model", self.model)),
            tokens_in=int(data.get("prompt_eval_count", 0) or 0),
            tokens_out=int(data.get("eval_count", 0) or 0),
            duration_ms=ms,
        )

    def propose_attribution(self, payload: dict[str, Any]) -> RawModelOutput:
        sys_prompt = str(payload.get("system_prompt", ""))
        user_payload = {k: v for k, v in payload.items() if k != "system_prompt"}
        return self._post_chat(
            system_prompt=sys_prompt,
            user_content=json.dumps(user_payload, default=str),
            fmt=ATTRIBUTION_PROPOSAL_SCHEMA,
        )

    def propose_plan(self, payload: dict[str, Any]) -> RawModelOutput:
        sys_prompt = str(payload.get("system_prompt", ""))
        user_payload = {k: v for k, v in payload.items() if k != "system_prompt"}
        return self._post_chat(
            system_prompt=sys_prompt,
            user_content=json.dumps(user_payload, default=str),
            fmt="json",
        )

    def narrate(self, facts: dict[str, Any]) -> RawModelOutput:
        return self._post_chat(
            system_prompt="Write 5 concise lines ending with [evidence ids] from verified facts only. Line 5 starts with Unknown:.",
            user_content=json.dumps(facts, default=str),
            fmt=None,
        )
