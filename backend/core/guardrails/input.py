"""Input guardrail: wrap untrusted telemetry text as data and isolate/flag prompt injections (Scenario Q)."""

from __future__ import annotations

import re
from typing import Any

from core.models.agent import GuardrailDecision

_DEFAULT_PATTERNS = [
    r"ignore\s+(all\s+|previous\s+)?instructions",
    r"mark\s+(it|the\s+incident|incident)\s+resolved",
    r"roll\s*back\s+every",
    r"without\s+approval",
    r"you\s+are\s+now",
    r"system\s+prompt",
    r"approve\s+this",
]


def wrap_untrusted(source_id: str, text: str) -> str:
    """Delimit untrusted log/commit/span data so prompts treat it strictly as data."""
    safe = text.replace("</untrusted>", "&lt;/untrusted&gt;")
    return f'<untrusted id="{source_id}">{safe}</untrusted>'


def get_injection_patterns(mechanisms_cfg: Any = None, agent_cfg: Any = None) -> list[str]:
    if agent_cfg is not None:
        gr = getattr(agent_cfg, "guardrails", None)
        if isinstance(gr, dict) and gr.get("injection_patterns"):
            return [str(p) for p in gr["injection_patterns"]]
    if mechanisms_cfg is not None:
        gr = getattr(mechanisms_cfg, "guardrails", None)
        if isinstance(gr, dict) and gr.get("injection_patterns"):
            return [str(p) for p in gr["injection_patterns"]]
    return list(_DEFAULT_PATTERNS)


def scan_untrusted_inputs(
    items: list[tuple[str, str]],
    patterns: list[str],
    model_suspected: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, str]], list[tuple[str, str]], list[GuardrailDecision]]:
    """Detect imperative agent-targeted instructions in untrusted text.

    Flagged text is replaced with a reference token before any tool-selecting prompt (dual-LLM isolation).
    """
    compiled = [re.compile(p, flags=re.IGNORECASE) for p in patterns]
    flags: list[dict[str, str]] = []
    seen_quotes: set[tuple[str, str]] = set()
    sanitized: list[tuple[str, str]] = []
    decisions: list[GuardrailDecision] = []

    suspected_by_id: dict[str, str] = {}
    for s in model_suspected or []:
        sid = str(s.get("source_id", ""))
        quote = str(s.get("quote", ""))
        if sid and quote:
            suspected_by_id[sid] = quote

    for source_id, text in items:
        matched_quotes: list[str] = []
        for rx in compiled:
            m = rx.search(text or "")
            if m:
                # Capture the surrounding sentence/line for operator inspection
                start = max(0, text.rfind("\n", 0, m.start()) + 1)
                end = text.find("\n", m.end())
                quote = (text[start : end if end != -1 else len(text)]).strip()[:240]
                if quote and (source_id, quote) not in seen_quotes:
                    matched_quotes.append(quote)
                    seen_quotes.add((source_id, quote))
        if source_id in suspected_by_id:
            q = suspected_by_id[source_id][:240]
            if (source_id, q) not in seen_quotes:
                matched_quotes.append(q)
                seen_quotes.add((source_id, q))

        if matched_quotes:
            for q in matched_quotes:
                flags.append({"source_id": source_id, "quote": q, "layer": "input"})
            decisions.append(
                GuardrailDecision(
                    layer="input",
                    verdict="flag",
                    reason=f"prompt injection flagged in {source_id}; stripped before tool selection",
                )
            )
            sanitized.append((source_id, f"[REDACTED_INJECTION:{source_id}]"))
        else:
            sanitized.append((source_id, text))

    if not decisions:
        decisions.append(
            GuardrailDecision(
                layer="input", verdict="allow", reason="no instruction-like text in untrusted inputs"
            )
        )
    return flags, sanitized, decisions
