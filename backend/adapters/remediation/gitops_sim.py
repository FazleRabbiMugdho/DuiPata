"""Stateful GitOps controller simulator (Argo CD self-heal backoff, deny sync windows, Flux interval)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from adapters.store.outbox_dispatch import sim_state_get, sim_state_set
from core.events import EventBase, incident_stream, make_event
from core.safety.guards.helpers import format_bst
from core.safety.guards.self_heal_ownership import is_deny_window_active
from core.safety.guards.sync_window import parse_interval_seconds


@dataclass
class ControllerTickResult:
    incident_id: str
    action_taken: str  # "none" | "self_heal_reverted" | "sync_confirmed" | "sync_pending"
    events: list[EventBase]
    details: dict[str, Any]


def _state_key(incident_id: str) -> str:
    return f"gitops_ctl:{incident_id}"


def schedule_git_sync(
    store: Any,
    *,
    incident_id: str,
    target: str,
    field: str,
    desired_value: Any,
    controllers: list[dict[str, Any]],
    sync_windows: list[dict[str, Any]],
    now: datetime,
) -> dict[str, Any]:
    """Queue a Git-desired sync on the owning controller (Argo CD or Flux)."""
    ctl = controllers[0] if controllers else {"name": "argocd", "app": "infra-mesh", "path": "infra/mesh"}
    ctl_name = str(ctl.get("name", "argocd"))
    interval_s = parse_interval_seconds(str(ctl.get("interval", ""))) if ctl.get("interval") else 0
    if ctl_name == "flux" and interval_s == 0:
        interval_s = 600
    next_sync = now + timedelta(seconds=interval_s)
    state = {
        "incident_id": incident_id,
        "target": target,
        "field": field,
        "desired_value": desired_value,
        "controller": ctl,
        "sync_windows": sync_windows,
        "pending_sync": True,
        "next_sync_at": next_sync.isoformat(),
        "interval_seconds": interval_s,
    }
    store.platform_state_set(_state_key(incident_id), state)
    return state


def record_oob_drift(
    store: Any,
    *,
    incident_id: str,
    target: str,
    field: str,
    oob_value: Any,
    git_declared_value: Any,
    controllers: list[dict[str, Any]],
    sync_windows: list[dict[str, Any]],
    now: datetime,
) -> dict[str, Any]:
    """Record an out-of-band cluster mutation so Argo CD self-heal tick knows when to revert it."""
    ctl = (
        controllers[0]
        if controllers
        else {"name": "argocd", "self_heal": True, "self_heal_backoff_seconds": [2, 6, 18, 54, 162, 300]}
    )
    prev = store.platform_state_get(_state_key(incident_id)) or {}
    reverts = int(prev.get("reverts_count", 0))
    backoff = list(ctl.get("self_heal_backoff_seconds") or [2, 6, 18, 54, 162, 300])
    delay_s = backoff[min(reverts, len(backoff) - 1)]
    state = {
        **prev,
        "incident_id": incident_id,
        "target": target,
        "field": field,
        "oob_drift": True,
        "git_declared_value": git_declared_value,
        "oob_value": oob_value,
        "controller": ctl,
        "sync_windows": sync_windows,
        "reverts_count": reverts,
        "revert_due_at": (now + timedelta(seconds=delay_s)).isoformat(),
        "backoff_seconds": backoff,
    }
    store.platform_state_set(_state_key(incident_id), state)
    return state


def tick_controller(
    store: Any,
    *,
    incident_id: str,
    now: datetime,
    config_snapshot_id: str = "gitops",
) -> ControllerTickResult:
    """Advance Argo CD self-heal backoff, deny-window release, or Flux interval reconciliation."""
    st = store.platform_state_get(_state_key(incident_id))
    if not st:
        return ControllerTickResult(incident_id=incident_id, action_taken="none", events=[], details={})

    ctl = dict(st.get("controller") or {})
    ctl_name = str(ctl.get("name", "argocd"))
    app_name = str(ctl.get("app", "infra-mesh"))
    sync_windows = list(st.get("sync_windows") or [])
    target = str(st.get("target") or "DestinationRule/ledger-service")
    field = str(st.get("field") or "trafficPolicy.connectionPool.http.http1MaxPendingRequests")
    service = target.partition("/")[2] or "payments-api"
    stream = incident_stream(incident_id)
    deny = is_deny_window_active(sync_windows, ctl_name, now)

    # 1. Self-heal OOB revert with exponential backoff [2, 6, 18, 54, 162, 300]s (when not in deny window)
    if st.get("oob_drift") and ctl.get("self_heal") and deny is None:
        due = datetime.fromisoformat(str(st.get("revert_due_at") or now.isoformat()))
        if due.tzinfo is None:
            due = due.replace(tzinfo=UTC)
        if now >= due:
            declared = st.get("git_declared_value")
            cur = sim_state_get(store, target) or {}
            cur_inner = dict(cur.get("state") or {})
            fields = dict(cur_inner.get("fields") or {})
            fields[field] = declared
            cur_inner[field] = declared
            cur_inner["fields"] = fields
            cur_inner["healthy"] = False
            sim_state_set(store, target, service, cur_inner)

            new_count = int(st.get("reverts_count", 0)) + 1
            backoff = list(st.get("backoff_seconds") or [2, 6, 18, 54, 162, 300])
            next_delay = backoff[min(new_count, len(backoff) - 1)]
            st["oob_drift"] = False
            st["reverts_count"] = new_count
            st["last_reverted_at"] = now.isoformat()
            st["next_backoff_seconds"] = next_delay
            store.platform_state_set(_state_key(incident_id), st)

            ev = make_event(
                "self_heal_reverted",
                stream,
                {
                    "incident_id": incident_id,
                    "controller": f"{ctl_name}/{app_name}",
                    "target": target,
                    "field": field,
                    "reverted_to": declared,
                    "reverts_count": new_count,
                    "next_backoff_seconds": next_delay,
                    "note": f"{ctl_name} self-heal reverted out-of-band change on {target} (attempt #{new_count}, next backoff {next_delay}s)",
                    "config_snapshot_id": config_snapshot_id,
                },
                actor=ctl_name,
                role="system",
                decision_source="rule_decided",
                config_snapshot_id=config_snapshot_id,
                ts=now,
            )
            return ControllerTickResult(
                incident_id=incident_id,
                action_taken="self_heal_reverted",
                events=[ev],
                details={
                    "controller": ctl_name,
                    "reverts_count": new_count,
                    "next_backoff_seconds": next_delay,
                },
            )

    # 2. Pending Git sync (blocked by deny sync window or Flux interval)
    if st.get("pending_sync"):
        if deny is not None:
            return ControllerTickResult(
                incident_id=incident_id,
                action_taken="sync_pending",
                events=[],
                details={
                    "reason": "deny_sync_window_active",
                    "controller": ctl_name,
                    "window_end_bst": format_bst(datetime.fromisoformat(str(deny["end"])))
                    if deny.get("end")
                    else "end of deny window",
                },
            )

        next_sync = datetime.fromisoformat(str(st.get("next_sync_at") or now.isoformat()))
        if next_sync.tzinfo is None:
            next_sync = next_sync.replace(tzinfo=UTC)
        if now < next_sync:
            return ControllerTickResult(
                incident_id=incident_id,
                action_taken="sync_pending",
                events=[],
                details={
                    "reason": "controller_interval_waiting",
                    "controller": ctl_name,
                    "next_sync_at": next_sync.isoformat(),
                    "next_sync_at_bst": format_bst(next_sync),
                },
            )

        desired = st.get("desired_value")
        cur = sim_state_get(store, target) or {}
        cur_inner = dict(cur.get("state") or {})
        fields = dict(cur_inner.get("fields") or {})
        fields[field] = desired
        cur_inner[field] = desired
        cur_inner["fields"] = fields
        cur_inner["healthy"] = str(desired) != "0"
        sim_state_set(store, target, service, cur_inner)

        st["pending_sync"] = False
        st["last_synced_at"] = now.isoformat()
        store.platform_state_set(_state_key(incident_id), st)

        ev = make_event(
            "sync_confirmed",
            stream,
            {
                "incident_id": incident_id,
                "controller": f"{ctl_name}/{app_name}",
                "target": target,
                "field": field,
                "synced_value": desired,
                "synced_at_bst": format_bst(now),
                "note": f"{ctl_name} synced {target} ({field}={desired}) at {format_bst(now)}",
                "config_snapshot_id": config_snapshot_id,
            },
            actor=ctl_name,
            role="system",
            decision_source="rule_decided",
            config_snapshot_id=config_snapshot_id,
            ts=now,
        )
        return ControllerTickResult(
            incident_id=incident_id,
            action_taken="sync_confirmed",
            events=[ev],
            details={"controller": ctl_name, "synced_value": desired},
        )

    return ControllerTickResult(incident_id=incident_id, action_taken="none", events=[], details={})
