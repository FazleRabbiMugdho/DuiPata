"""Output guardrail (ACL): strict JSON parse, schema check, evidence-ID existence, no probability/% claims."""

from __future__ import annotations

import json
import re
from typing import Any

from jsonschema import Draft202012Validator

from core.models.agent import GuardrailDecision

_FORBIDDEN_KEYS = frozenset({"confidence", "probability", "prob", "score_pct", "certainty"})
_PCT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*%")
_PROB_WORD_RE = re.compile(
    r"\b(?:likely|confident|confidence|probability|probable|certain)\b[^.\n]{0,24}\b\d+|\b\d+(?:\.\d+)?\s*%[^.\n]{0,24}\b(?:confident|likely|probab)",
    flags=re.IGNORECASE,
)

ATTRIBUTION_PROPOSAL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["hypotheses", "log_classifications", "injection_suspected", "needs_review_question"],
    "properties": {
        "hypotheses": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "change_event_id",
                    "object_kind",
                    "object_name",
                    "field",
                    "previous_value",
                    "current_value",
                    "mechanism",
                    "evidence_ids",
                    "intent",
                ],
                "properties": {
                    "change_event_id": {"type": "string"},
                    "object_kind": {"type": "string"},
                    "object_name": {"type": "string"},
                    "field": {"type": ["string", "null"]},
                    "previous_value": {"type": ["string", "number", "boolean", "null"]},
                    "current_value": {"type": ["string", "number", "boolean", "null"]},
                    "mechanism": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                    "intent": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["label", "quotes"],
                        "properties": {
                            "label": {
                                "type": "string",
                                "enum": [
                                    "likely_mistake",
                                    "deliberate_mitigation",
                                    "routine_tuning",
                                    "unknown",
                                ],
                            },
                            "quotes": {"type": "array", "items": {"type": "string", "maxLength": 200}},
                        },
                    },
                },
            },
        },
        "log_classifications": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["log_id", "mechanism", "quote"],
                "properties": {
                    "log_id": {"type": "string"},
                    "mechanism": {"type": "string"},
                    "quote": {"type": "string"},
                },
            },
        },
        "owner_reasoning": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "caller": {"type": "string"},
                "constrained": {"type": "string"},
                "excluded_siblings": {"type": "array", "items": {"type": "string"}},
            },
        },
        "injection_suspected": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["source_id", "quote"],
                "properties": {
                    "source_id": {"type": "string"},
                    "quote": {"type": "string"},
                },
            },
        },
        "needs_review_question": {"type": ["string", "null"], "maxLength": 300},
    },
}

_ATTR_VALIDATOR = Draft202012Validator(ATTRIBUTION_PROPOSAL_SCHEMA)


def _walk_evidence_ids(obj: Any) -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("evidence", "evidence_ids") and isinstance(v, list):
                found.extend(str(x) for x in v)
            elif k in ("log_id", "change_event_id") and isinstance(v, str) and v:
                found.append(v)
            else:
                found.extend(_walk_evidence_ids(v))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_walk_evidence_ids(item))
    return found


def _walk_forbidden_keys_and_pct(obj: Any) -> str | None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in _FORBIDDEN_KEYS:
                return f"forbidden probability/confidence field '{k}'"
            err = _walk_forbidden_keys_and_pct(v)
            if err:
                return err
    elif isinstance(obj, list):
        for item in obj:
            err = _walk_forbidden_keys_and_pct(item)
            if err:
                return err
    elif isinstance(obj, str):
        if _PCT_RE.search(obj) or _PROB_WORD_RE.search(obj):
            return f"probability or percentage claim not allowed: {obj[:80]!r}"
    return None


def parse_json_output(raw_text: str) -> tuple[dict[str, Any] | None, GuardrailDecision]:
    try:
        parsed = json.loads(raw_text)
    except (TypeError, ValueError) as exc:
        return None, GuardrailDecision(
            layer="output", verdict="reject", reason=f"invalid JSON (schema parse failed): {exc}"
        )
    if not isinstance(parsed, dict):
        return None, GuardrailDecision(
            layer="output", verdict="reject", reason="model output JSON must be an object"
        )
    return parsed, GuardrailDecision(layer="output", verdict="allow", reason="valid JSON object")


def validate_model_output(
    parsed: dict[str, Any],
    known_evidence_ids: set[str],
    *,
    schema_kind: str | None = None,
) -> GuardrailDecision:
    """Validate evidence ID existence, forbidden confidence/%, and optional strict schema."""
    missing = sorted({eid for eid in _walk_evidence_ids(parsed) if eid not in known_evidence_ids})
    if missing:
        return GuardrailDecision(
            layer="output",
            verdict="reject",
            reason=f"invented evidence IDs not in store: {', '.join(missing)}",
        )

    pct_err = _walk_forbidden_keys_and_pct(parsed)
    if pct_err:
        return GuardrailDecision(layer="output", verdict="reject", reason=pct_err)

    if schema_kind == "attribution":
        errs = sorted(_ATTR_VALIDATOR.iter_errors(parsed), key=lambda e: e.path)
        if errs:
            return GuardrailDecision(
                layer="output",
                verdict="reject",
                reason=f"attribution schema failed: {errs[0].message}",
            )

    return GuardrailDecision(
        layer="output",
        verdict="allow",
        reason="every cited evidence ID exists and schema is valid",
    )
