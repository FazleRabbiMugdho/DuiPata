"""Fault Reasoning adapter ('fault'): replays hackathon-materials/fixtures/agentic/llm-faults.json in order (Scenario R)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from core.config import ConfigBundle
from core.ports.types import RawModelOutput

REPO_ROOT = Path(__file__).resolve().parents[3]


class FaultReasoningAdapter:
    def __init__(self, cfg: ConfigBundle, fault_file: str | Path | None = None) -> None:
        self.cfg = cfg
        raw_path = Path(
            fault_file
            or cfg.agent.reasoning.fault.get("file", "hackathon-materials/fixtures/agentic/llm-faults.json")
        )
        if not raw_path.is_absolute() and not raw_path.exists():
            alt = Path(os.environ.get("FIXTURES_DIR", "")) / "agentic" / "llm-faults.json"
            raw_path = alt if alt.exists() else (REPO_ROOT / raw_path)
        data = json.loads(raw_path.read_text(encoding="utf-8"))
        self.outputs: list[dict[str, Any]] = list(data.get("outputs", []))
        self._idx = 0

    def reset(self) -> None:
        self._idx = 0

    def next_output(self) -> RawModelOutput:
        if self._idx >= len(self.outputs):
            raise StopIteration("all llm-faults.json outputs replayed")
        item = self.outputs[self._idx]
        self._idx += 1
        return RawModelOutput(
            text=str(item.get("raw", "")),
            model=str(item.get("id", f"LLM-F{self._idx}")),
            tokens_in=100,
            tokens_out=50,
            duration_ms=10,
        )

    def propose_attribution(self, payload: dict[str, Any]) -> RawModelOutput:
        return self.next_output()

    def propose_plan(self, payload: dict[str, Any]) -> RawModelOutput:
        return self.next_output()

    def narrate(self, facts: dict[str, Any]) -> RawModelOutput:
        return RawModelOutput(text="", model="fault", tokens_in=0, tokens_out=0, duration_ms=0)
