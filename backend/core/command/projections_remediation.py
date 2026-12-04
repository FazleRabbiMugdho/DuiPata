"""Track 3 event-sourcing projection reducers (plans, actions, budgets, incident enrichments)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core import projections
from core.events import EventBase
from core.projections import Projections


def _inc(proj: Projections, ev: EventBase) -> dict[str, Any] | None:
    iid = ev.payload.get("incident_id") or ""
    return proj["incidents"].get(iid)


def _on_cause_attributed(proj: Projections, ev: EventBase) -> None:
    row = _inc(proj, ev)
    if row:
        attr = ev.payload.get("attribution") or ev.payload.get("cause")
        if attr is not None:
            row["attributed_cause"] = attr
        if ev.payload.get("blast_radius") is not None:
            row["blast_radius"] = ev.payload["blast_radius"]
        row["updated_at"] = ev.ts


def _on_attribution_confirmed(proj: Projections, ev: EventBase) -> None:
    row = _inc(proj, ev)
    if row and ev.payload.get("attribution") is not None:
        row["attributed_cause"] = ev.payload["attribution"]
        row["updated_at"] = ev.ts


def _on_plan_proposed(proj: Projections, ev: EventBase) -> None:
    p = ev.payload
    plan = p.get("plan") or {}
    pid = p.get("plan_id") or plan.get("id")
    if not pid:
        return
    actions = plan.get("actions") or []
    levels = [str(a.get("ladder_level", "")) for a in actions if a.get("action") != "escalate"]
    requires = any(bool(a.get("requires_approval")) for a in actions)
    verdicts = {a.get("id"): a.get("guard_verdicts", []) for a in actions if a.get("id")}
    proj.setdefault("plans", {})[pid] = {
        "id": pid,
        "incident_id": p.get("incident_id") or plan.get("incident_id"),
        "actions": actions,
        "ladder_level": ",".join(levels) if levels else "9",
        "requires_approval": requires,
        "approval_state": plan.get("approval_state", "pending" if requires else "not_required"),
        "guard_verdicts": verdicts,
        "edited_from": plan.get("edited_from"),
        "last_seq": 0,
        "updated_at": ev.ts,
    }


def _on_plan_edited(proj: Projections, ev: EventBase) -> None:
    p = ev.payload
    plan = p.get("plan") or {}
    pid = p.get("plan_id") or plan.get("id")
    if not pid:
        return
    plans = proj.setdefault("plans", {})
    existing = dict(plans.get(pid) or {})
    actions = plan.get("actions") or existing.get("actions") or []
    levels = [str(a.get("ladder_level", "")) for a in actions if a.get("action") != "escalate"]
    requires = any(bool(a.get("requires_approval")) for a in actions)
    verdicts = {a.get("id"): a.get("guard_verdicts", []) for a in actions if a.get("id")}
    plans[pid] = {
        **existing,
        "id": pid,
        "incident_id": p.get("incident_id") or existing.get("incident_id"),
        "actions": actions,
        "ladder_level": ",".join(levels) if levels else existing.get("ladder_level", "6"),
        "requires_approval": requires,
        "approval_state": plan.get("approval_state", "pending"),
        "guard_verdicts": verdicts,
        "edited_from": p.get("edited_from") or plan.get("edited_from") or existing.get("edited_from"),
        "last_seq": existing.get("last_seq", 0),
        "updated_at": ev.ts,
    }


def _set_plan_approval_state(proj: Projections, ev: EventBase, state: str) -> None:
    pid = ev.payload.get("plan_id")
    if pid and pid in proj.get("plans", {}):
        proj["plans"][pid]["approval_state"] = state
        proj["plans"][pid]["updated_at"] = ev.ts


def _on_approval_requested(proj: Projections, ev: EventBase) -> None:
    _set_plan_approval_state(proj, ev, "pending")


def _on_approval_granted(proj: Projections, ev: EventBase) -> None:
    _set_plan_approval_state(proj, ev, "approved")


def _on_approval_rejected(proj: Projections, ev: EventBase) -> None:
    _set_plan_approval_state(proj, ev, "rejected")


def _on_approval_timed_out(proj: Projections, ev: EventBase) -> None:
    _set_plan_approval_state(proj, ev, "escalated")


def _on_action_executed(proj: Projections, ev: EventBase) -> None:
    p = ev.payload
    aid = p.get("action_id")
    if not aid:
        return
    proj.setdefault("actions", {})[aid] = {
        "id": aid,
        "incident_id": p.get("incident_id"),
        "plan_id": p.get("plan_id"),
        "action": p.get("action", ""),
        "target": p.get("target", ""),
        "idempotency_key": p.get("idempotency_key", ""),
        "status": p.get("status", "done"),
        "before": p.get("before"),
        "after": p.get("after"),
        "replay_count": int(p.get("replay_count", 0)),
        "evidence_label": p.get("evidence_label", "simulated"),
        "last_seq": 0,
        "updated_at": ev.ts,
    }


def _on_action_replayed(proj: Projections, ev: EventBase) -> None:
    p = ev.payload
    aid = p.get("action_id")
    actions = proj.setdefault("actions", {})
    if aid and aid in actions:
        actions[aid]["replay_count"] = int(actions[aid].get("replay_count", 0)) + 1
        actions[aid]["updated_at"] = ev.ts


def _on_action_refused(proj: Projections, ev: EventBase) -> None:
    p = ev.payload
    aid = p.get("action_id")
    if not aid:
        return
    actions = proj.setdefault("actions", {})
    if aid in actions:
        actions[aid]["status"] = "refused"
        actions[aid]["updated_at"] = ev.ts


def _on_saga_compensated(proj: Projections, ev: EventBase) -> None:
    p = ev.payload
    aid = p.get("action_id")
    actions = proj.setdefault("actions", {})
    if aid and aid in actions:
        actions[aid]["status"] = "compensated"
        actions[aid]["updated_at"] = ev.ts


def _on_incident_resolved(proj: Projections, ev: EventBase) -> None:
    p = ev.payload
    if "budget_consumed" not in p or p["budget_consumed"] is None:
        return
    row = _inc(proj, ev)
    consumed = float(p.get("budget_consumed") or 0)
    total = float(p.get("budget_total") or 259_200)
    remaining = float(
        p.get("budget_remaining") if p.get("budget_remaining") is not None else total - consumed
    )
    if row:
        row["error_budget_consumed"] = consumed
        row["error_budget_remaining"] = remaining
        row["updated_at"] = ev.ts

    service = p.get("service") or (row.get("service") if row else None) or "payments-api"
    snap = p.get("config_snapshot_id") or ev.config_snapshot_id or "default"
    budgets = proj.setdefault("budgets", {})
    key = f"{service}|{snap}"
    prev = budgets.get(key) or {
        "service": service,
        "objective": float(p.get("objective", 0.999)),
        "window_days": int(p.get("window_days", 30)),
        "budget_total": total,
        "consumed": 0.0,
        "remaining": total,
        "by_incident": {},
        "config_snapshot_id": snap,
        "updated_at": ev.ts,
    }
    by_inc = dict(prev.get("by_incident") or {})
    iid = p.get("incident_id")
    if iid:
        by_inc[iid] = consumed
    total_consumed = sum(float(v) for v in by_inc.values())
    budgets[key] = {
        **prev,
        "consumed": total_consumed,
        "remaining": max(0.0, float(prev["budget_total"]) - total_consumed),
        "by_incident": by_inc,
        "updated_at": ev.ts,
    }


def _on_autonomy_changed(proj: Projections, ev: EventBase) -> None:
    p = ev.payload
    iid = p.get("incident_id")
    if iid and iid in proj.get("incidents", {}):
        proj["incidents"][iid]["autonomy_level"] = p.get("after", "L1")
        proj["incidents"][iid]["updated_at"] = ev.ts


def _on_kill_switch_toggled(proj: Projections, ev: EventBase) -> None:
    if ev.payload.get("on"):
        for row in proj.get("incidents", {}).values():
            if row.get("status") != "RESOLVED":
                row["autonomy_level"] = "L0"
                row["updated_at"] = ev.ts


def _on_indicator_computed(proj: Projections, ev: EventBase) -> None:
    row = _inc(proj, ev)
    if row and ev.payload.get("sli") is not None:
        sli = ev.payload["sli"]
        row["burn"] = {
            "single_window_burn": sli.get("single_window_burn"),
            "windows": sli.get("windows", []),
            "tiers": sli.get("tiers", []),
        }
        budget = sli.get("budget") or {}
        if "consumed" in budget:
            row["error_budget_consumed"] = budget["consumed"]
        if "remaining" in budget:
            row["error_budget_remaining"] = budget["remaining"]
        row["updated_at"] = ev.ts


def register_track3_reducers() -> None:
    """Idempotent registration of Track 3 projection reducers."""
    mapping = {
        "cause_attributed": _on_cause_attributed,
        "attribution_confirmed": _on_attribution_confirmed,
        "attribution_corrected": _on_attribution_confirmed,
        "plan_proposed": _on_plan_proposed,
        "plan_edited": _on_plan_edited,
        "approval_requested": _on_approval_requested,
        "approval_granted": _on_approval_granted,
        "approval_rejected": _on_approval_rejected,
        "approval_timed_out": _on_approval_timed_out,
        "action_executed": _on_action_executed,
        "action_replayed": _on_action_replayed,
        "action_refused": _on_action_refused,
        "saga_compensated": _on_saga_compensated,
        "incident_resolved": _on_incident_resolved,
        "autonomy_changed": _on_autonomy_changed,
        "kill_switch_toggled": _on_kill_switch_toggled,
        "indicator_computed": _on_indicator_computed,
    }
    for etype, fn in mapping.items():
        if fn not in projections.reducers_for(etype):
            projections.register(etype, fn)


def sync_views_for_events(store: Any, events: list[EventBase], last_seq: int = 0) -> None:
    """Persist Track 3 projection tables (plans_view, actions_view, budgets_view) for appended events."""
    register_track3_reducers()
    proj: Projections = {
        "incidents": {r["id"]: dict(r) for r in store.projection("incidents")},
        "plans": {r["id"]: dict(r) for r in store.projection("plans")},
        "actions": {r["id"]: dict(r) for r in store.projection("actions")},
        "budgets": {
            f"{r['service']}|{r['config_snapshot_id']}": dict(r) for r in store.projection("budgets")
        },
    }
    before_plans = set(proj["plans"])
    before_actions = set(proj["actions"])
    touched_plans: set[str] = set()
    touched_actions: set[str] = set()
    touched_budgets = False

    for ev in events:
        projections.apply([ev], proj)
        pid = ev.payload.get("plan_id") or (ev.payload.get("plan") or {}).get("id")
        if pid and pid in proj["plans"]:
            touched_plans.add(pid)
        aid = ev.payload.get("action_id")
        if aid and aid in proj["actions"]:
            touched_actions.add(aid)
        if ev.type == "incident_resolved":  # type: ignore[attr-defined]
            touched_budgets = True
        if ev.type == "kill_switch_toggled" and ev.payload.get("on"):  # type: ignore[attr-defined]
            for row in proj["incidents"].values():
                if row.get("status") != "RESOLVED":
                    store.projection_upsert("incidents", {**row, "updated_at": ev.ts or datetime.now(UTC)})

    for pid in touched_plans | (set(proj["plans"]) - before_plans):
        row = dict(proj["plans"][pid])
        if last_seq:
            row["last_seq"] = last_seq
        store.projection_upsert("plans", row)

    for aid in touched_actions | (set(proj["actions"]) - before_actions):
        row = dict(proj["actions"][aid])
        if last_seq:
            row["last_seq"] = last_seq
        store.projection_upsert("actions", row)

    if touched_budgets:
        for brow in proj["budgets"].values():
            store.projection_upsert("budgets", dict(brow))


register_track3_reducers()
