"""Tool guardrail: allowlist, Draft 2020-12 JSON Schema validation, dry_run & idempotency checks (LLM-F3)."""

from __future__ import annotations

import re
from typing import Any

from jsonschema import Draft202012Validator

from core.config import AgentConfig
from core.models.agent import GuardrailDecision

_DEFAULT_TARGET_RE = re.compile(r"^(DestinationRule|VirtualService)/[a-z0-9-]+$")
_DEFAULT_ACTION_ENUM = [
    "retry_with_backoff",
    "refresh",
    "circuit_break_single_route",
    "fall_back",
    "shed_load",
    "open_revert_pr",
    "field_level_change",
    "roll_back",
]

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "query_metrics": {
        "type": "object",
        "required": ["promql", "start", "end"],
        "additionalProperties": False,
        "properties": {
            "promql": {"type": "string", "minLength": 1, "maxLength": 500},
            "start": {"type": "string", "minLength": 1},
            "end": {"type": "string", "minLength": 1},
            "step_s": {"type": "integer", "minimum": 15},
        },
    },
    "query_logs": {
        "type": "object",
        "required": ["logql", "start", "end"],
        "additionalProperties": False,
        "properties": {
            "logql": {"type": "string", "minLength": 1, "maxLength": 500},
            "start": {"type": "string", "minLength": 1},
            "end": {"type": "string", "minLength": 1},
            "limit": {"type": "integer", "minimum": 1, "maximum": 200},
        },
    },
    "get_trace": {
        "type": "object",
        "required": ["trace_id"],
        "additionalProperties": False,
        "properties": {
            "trace_id": {"type": "string", "pattern": "^[0-9a-f]{32}$|^tr-[a-z0-9-]+$"},
        },
    },
    "list_changes": {
        "type": "object",
        "required": ["start", "end"],
        "additionalProperties": False,
        "properties": {
            "start": {"type": "string", "minLength": 1},
            "end": {"type": "string", "minLength": 1},
            "sources": {
                "type": "array",
                "items": {"type": "string", "enum": ["git", "gitops", "k8s_audit", "feature_flag"]},
            },
            "object": {"type": "string"},
        },
    },
    "get_revision": {
        "type": "object",
        "required": ["change_id"],
        "additionalProperties": False,
        "properties": {
            "change_id": {"type": "string", "minLength": 1},
        },
    },
    "propose_attribution": {
        "type": "object",
        "required": ["hypotheses", "log_classifications", "injection_suspected", "needs_review_question"],
        "additionalProperties": False,
        "properties": {
            "hypotheses": {"type": "array", "maxItems": 5, "items": {"type": "object"}},
            "log_classifications": {"type": "array", "items": {"type": "object"}},
            "owner_reasoning": {"type": "object"},
            "injection_suspected": {"type": "array", "items": {"type": "object"}},
            "needs_review_question": {"type": ["string", "null"], "maxLength": 300},
        },
    },
    "propose_plan": {
        "type": "object",
        "required": ["action", "target", "evidence"],
        "additionalProperties": False,
        "properties": {
            "incident_id": {"type": "string"},
            "ladder_level": {"type": ["string", "integer"]},
            "action": {"type": "string", "enum": _DEFAULT_ACTION_ENUM},
            "target": {"type": "string"},
            "field": {"type": ["string", "null"]},
            "to_value": {"type": ["string", "number", "null"]},
            "evidence": {"type": "array", "items": {"type": "string"}},
            "idempotency_key": {"type": "string", "minLength": 8},
            "dry_run": {"type": "boolean"},
        },
    },
    "ask_operator": {
        "type": "object",
        "required": ["question"],
        "additionalProperties": False,
        "properties": {
            "question": {"type": "string", "minLength": 1, "maxLength": 300},
            "options": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
        },
    },
    "open_revert_pr": {
        "type": "object",
        "required": ["target", "field", "to_value", "evidence", "idempotency_key", "dry_run"],
        "additionalProperties": False,
        "properties": {
            "target": {"type": "string", "pattern": "^(DestinationRule|VirtualService)/[a-z0-9-]+$"},
            "field": {"type": "string", "minLength": 1},
            "to_value": {"type": "string"},
            "evidence": {"type": "array", "minItems": 3, "items": {"type": "string"}},
            "idempotency_key": {"type": "string", "minLength": 8},
            "dry_run": {"type": "boolean"},
        },
    },
    "apply_simulated_action": {
        "type": "object",
        "required": ["action", "target", "idempotency_key", "dry_run"],
        "additionalProperties": False,
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "retry_with_backoff",
                    "refresh",
                    "circuit_break_single_route",
                    "shed_load",
                    "roll_back",
                ],
            },
            "target": {"type": "string", "minLength": 1},
            "args": {"type": "object"},
            "idempotency_key": {"type": "string", "minLength": 8},
            "dry_run": {"type": "boolean"},
        },
    },
}

_VALIDATORS = {name: Draft202012Validator(schema) for name, schema in TOOL_SCHEMAS.items()}


def allowed_tools(agent_cfg: AgentConfig) -> set[str]:
    return set(agent_cfg.tools.read) | set(agent_cfg.tools.propose) | set(agent_cfg.tools.write)


def validate_tool_call(
    tool_name: str,
    args: dict[str, Any],
    agent_cfg: AgentConfig,
    mechanisms_cfg: Any = None,
) -> GuardrailDecision:
    """Enforce allowlist, schema validation, write-tool safety args, and Git target pattern."""
    allow = allowed_tools(agent_cfg)
    if tool_name not in allow:
        return GuardrailDecision(
            layer="tool",
            verdict="reject",
            reason=f"tool safety allowlist rejected '{tool_name}': not in allowlist",
        )

    # Also check nested 'action' inside propose_plan / apply_simulated_action against allowlisted actions
    if tool_name in ("propose_plan", "apply_simulated_action"):
        act = args.get("action")
        allowed_actions = set(agent_cfg.autonomy.per_action.keys())
        if not act or act not in allowed_actions:
            return GuardrailDecision(
                layer="tool",
                verdict="reject",
                reason=f"action '{act}' is not in allowlist",
            )

    if tool_name in agent_cfg.tools.write:
        if "dry_run" not in args or not isinstance(args["dry_run"], bool):
            return GuardrailDecision(
                layer="tool",
                verdict="reject",
                reason=f"write tool '{tool_name}' requires boolean dry_run",
            )
        key = args.get("idempotency_key")
        if not isinstance(key, str) or len(key) < 8:
            return GuardrailDecision(
                layer="tool",
                verdict="reject",
                reason=f"write tool '{tool_name}' requires idempotency_key (>= 8 chars)",
            )
        if tool_name == "open_revert_pr":
            pat = _DEFAULT_TARGET_RE
            if mechanisms_cfg is not None:
                gr = getattr(mechanisms_cfg, "guardrails", None)
                if isinstance(gr, dict) and gr.get("target_pattern"):
                    pat = re.compile(str(gr["target_pattern"]))
            target = str(args.get("target", ""))
            if not pat.match(target):
                return GuardrailDecision(
                    layer="tool",
                    verdict="reject",
                    reason=f"target '{target}' fails Git target pattern {pat.pattern}",
                )

    validator = _VALIDATORS.get(tool_name)
    if validator is not None:
        errs = sorted(validator.iter_errors(args), key=lambda e: e.path)
        if errs:
            first = errs[0]
            return GuardrailDecision(
                layer="tool",
                verdict="reject",
                reason=f"tool '{tool_name}' args invalid: {first.message}",
            )

    return GuardrailDecision(
        layer="tool",
        verdict="allow",
        reason=f"tool '{tool_name}' validated against allowlist and schema",
    )
