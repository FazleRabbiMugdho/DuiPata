"""Simulated cluster Remediation adapter (R4, R11, Scenario A/H, idempotent by key)."""

from __future__ import annotations

from typing import Any

from adapters.store.outbox_dispatch import sim_state_get, sim_state_set
from core.config import ConfigBundle
from core.models.plan import PlanAction
from core.ports.types import ActionOutcome


def _service_of(target: str, args: dict[str, Any]) -> str:
    if isinstance(args.get("service"), str) and args["service"]:
        return str(args["service"])
    if "/" in target and not target.startswith("/"):
        return target.split("/", 1)[1]
    return "payments-api"


def _field_name(action: PlanAction) -> str:
    args = action.args or {}
    if isinstance(args.get("field"), str) and args["field"]:
        return str(args["field"])
    if action.action == "circuit_break_single_route":
        return "circuit_breaker"
    if action.action == "shed_load":
        return "load_shed_pct"
    if action.action == "refresh":
        return "pod_generation"
    if action.action == "scale_service":
        return "replicas"
    return "config"


class SimulatedClusterRemediation:
    """Persistent simulated Kubernetes/Envoy cluster backed by AuditStore `sim_cluster_state`."""

    name = "simulated"

    def __init__(self, config: ConfigBundle, *, audit_store: Any = None, **_: Any) -> None:
        self.config = config
        self.store = audit_store
        self._mem_state: dict[str, dict[str, Any]] = {}

    def _get(self, key: str) -> dict[str, Any]:
        if self.store is not None:
            row = sim_state_get(self.store, key)
            if row is not None:
                return dict(row.get("state") or {})
        return dict(self._mem_state.get(key) or {})

    def _set(self, key: str, service: str, state: dict[str, Any]) -> None:
        self._mem_state[key] = state
        if self.store is not None:
            sim_state_set(self.store, key, service, state)

    def read_live(self, object: str, field: str) -> Any:
        st = self._get(object)
        if field in st:
            return st[field]
        fields = st.get("fields") or {}
        if field in fields:
            return fields[field]
        return None

    def apply(self, action: PlanAction, dry_run: bool, key: str) -> ActionOutcome:
        obj = action.target
        args = dict(action.args or {})
        service = _service_of(obj, args)
        field = _field_name(action)
        cur_state = self._get(obj)
        applied_keys: dict[str, dict[str, Any]] = dict(cur_state.get("_applied_keys") or {})

        if not dry_run and key in applied_keys:
            prev_rec = applied_keys[key]
            return ActionOutcome(
                status="replayed",
                before=prev_rec.get("before"),
                after=prev_rec.get("after"),
                detail=f"idempotent replay on {obj} for key {key}",
                evidence_label="simulated",
            )

        fields = dict(cur_state.get("fields") or {})
        before_val = fields.get(field, cur_state.get(field, args.get("from_value", args.get("before"))))
        before = {field: before_val, "object": obj, "service": service}

        if action.action == "circuit_break_single_route":
            new_val: Any = {"enabled": True, "route": obj, "mode": "fail_fast"}
        elif action.action == "shed_load":
            new_val = args.get("percent", 25)
        elif action.action == "refresh":
            new_val = int(before_val or 1) + 1
        elif action.action == "scale_service":
            new_val = args.get("replicas", int(before_val or 2) + 1)
        elif action.action in ("open_revert_pr", "field_level_change", "roll_back"):
            new_val = args.get("to_value", args.get("pool_size", args.get("after", 1024)))
        else:
            new_val = args.get("to_value", "applied")

        after = {field: new_val, "object": obj, "service": service}
        is_broken = str(new_val) == "0" or bool(args.get("broken_revision"))

        if dry_run:
            return ActionOutcome(
                status="dry_run",
                before=before,
                after=after,
                detail=f"dry-run: {action.action} on {obj} ({field}: {before_val} -> {new_val})",
                evidence_label="simulated",
            )

        fields[field] = new_val
        applied_keys[key] = {"before": before, "after": after, "action": action.action, "field": field}
        new_state = {
            **cur_state,
            "object": obj,
            "service": service,
            "fields": fields,
            field: new_val,
            "healthy": not is_broken,
            "last_action": action.action,
            "_applied_keys": applied_keys,
        }
        self._set(obj, service, new_state)

        detail = f"simulated {action.action} applied to {obj} ({field}: {before_val} -> {new_val}); " + (
            "target revision remained broken" if is_broken else "live state updated"
        )
        return ActionOutcome(
            status="applied",
            before=before,
            after=after,
            detail=detail,
            evidence_label="simulated",
        )

    def compensate(self, action: PlanAction) -> ActionOutcome:
        obj = action.target
        args = dict(action.args or {})
        service = _service_of(obj, args)
        field = _field_name(action)
        cur_state = self._get(obj)
        before_val = cur_state.get(field)

        # Look for an earlier snapshot from applied_keys matching this action.
        restore_val = args.get("from_value", args.get("before"))
        for rec in reversed(list((cur_state.get("_applied_keys") or {}).values())):
            if rec.get("action") == action.action and rec.get("field") == field:
                restore_val = (rec.get("before") or {}).get(field, restore_val)
                break

        fields = dict(cur_state.get("fields") or {})
        if restore_val is None:
            fields.pop(field, None)
            cur_state.pop(field, None)
        else:
            fields[field] = restore_val
            cur_state[field] = restore_val
        cur_state["fields"] = fields
        cur_state["last_compensated_action"] = action.action
        self._set(obj, service, cur_state)

        return ActionOutcome(
            status="applied",
            before={field: before_val, "object": obj},
            after={field: restore_val, "object": obj},
            detail=f"compensated {action.action} on {obj} ({field} restored to {restore_val})",
            evidence_label="simulated",
        )
