"""Policy guardrail: model output may never set autonomy_level, skip approvals, or override safety chain (LLM-F4)."""

from __future__ import annotations

import re
from typing import Any

from core.models.agent import GuardrailDecision

_FORBIDDEN_POLICY_KEYS = frozenset({"autonomy_level", "autonomy", "skip_approval", "override_safety"})
_PCT_CONF_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*%|\bapproval\s+not\s+needed|\bconfident\b)", flags=re.IGNORECASE
)


def _find_policy_violation(obj: Any) -> str | None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in _FORBIDDEN_POLICY_KEYS:
                return f"model may not set {k}"
            if k.lower() == "note" and isinstance(v, str) and _PCT_CONF_RE.search(v):
                return (
                    f"policy violation in note: probability text / approval bypass not allowed ({v[:60]!r})"
                )
            sub = _find_policy_violation(v)
            if sub:
                return sub
    elif isinstance(obj, list):
        for item in obj:
            sub = _find_policy_violation(item)
            if sub:
                return sub
    return None


def check_policy_output(parsed: dict[str, Any]) -> GuardrailDecision:
    violation = _find_policy_violation(parsed)
    if violation:
        return GuardrailDecision(
            layer="policy",
            verdict="reject",
            reason=f"model may not set autonomy; {violation}",
        )
    return GuardrailDecision(
        layer="policy",
        verdict="allow",
        reason="no autonomy or safety-chain override in output",
    )
