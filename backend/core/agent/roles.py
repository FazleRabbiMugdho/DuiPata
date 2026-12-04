"""Agent role definitions & prompt loader (triage, attribution, planner, verifier)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

ROLE_SEQUENCE = ("triage", "attribution", "planner", "verifier")

_DEFAULT_PROMPTS: dict[str, str] = {
    "triage": "Inspect burn rate, affected services, and telemetry gaps using read tools only.",
    "attribution": "Map proxy logs to mechanisms, verify against Hypothesis Court, and flag untrusted injections.",
    "planner": "Propose minimal reversible remediation actions from the ladder without bypassing safety gates.",
    "verifier": "Critique proposed attribution and plan against evidence IDs and unknown gaps before handoff.",
}


def load_prompt_text(path: str | Path | None, fallback_role: str) -> str:
    if path:
        p = Path(path)
        if not p.is_absolute():
            # Try repo root relative to backend/core/agent/roles.py
            root_candidate = Path(__file__).resolve().parents[3] / p
            if root_candidate.exists():
                p = root_candidate
        if p.exists():
            return p.read_text(encoding="utf-8")
    return _DEFAULT_PROMPTS.get(fallback_role, "")


def build_role_prompt(role: str, config: Any = None) -> str:
    prompts_cfg = getattr(getattr(getattr(config, "agent", None), "reasoning", None), "prompts", {}) or {}
    if role in ("attribution", "planner"):
        return load_prompt_text(prompts_cfg.get(role), role)
    if role == "verifier":
        return load_prompt_text(prompts_cfg.get("narrative"), role)
    return _DEFAULT_PROMPTS.get(role, _DEFAULT_PROMPTS["triage"])
