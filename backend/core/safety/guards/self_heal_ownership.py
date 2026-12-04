"""Guard 3: self_heal_ownership (§2.6, §13 G, §17 #9, variants/gitops-sync-window)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from core.models.plan import GuardVerdict, PlanAction

from .base import SafetyContext

GIT_KINDS = frozenset({"DestinationRule", "VirtualService", "EnvoyFilter"})
BST = timezone(timedelta(hours=6))


def _window_end_bst(sw: dict[str, Any], now: datetime) -> str:
    if sw.get("end"):
        dt = datetime.fromisoformat(str(sw["end"]))
        return dt.astimezone(BST).strftime("%H:%M BST")
    # Parse simple cron "M H * * *" + duration like "3h" / "30m"
    sched = str(sw.get("schedule", "")).split()
    dur = str(sw.get("duration", "1h"))
    hours = int(dur[:-1]) if dur.endswith("h") and dur[:-1].isdigit() else 0
    mins = int(dur[:-1]) if dur.endswith("m") and dur[:-1].isdigit() else 0
    if len(sched) >= 2 and sched[0].isdigit() and sched[1].isdigit():
        local_now = now.astimezone(BST)
        start = local_now.replace(hour=int(sched[1]), minute=int(sched[0]), second=0, microsecond=0)
        end = start + timedelta(hours=hours, minutes=mins)
        return end.strftime("%H:%M BST")
    return (now.astimezone(BST) + timedelta(hours=hours or 1, minutes=mins)).strftime("%H:%M BST")


def is_deny_window_active(
    sync_windows: list[dict[str, Any]] | None, controller_name: str, now: datetime
) -> dict[str, Any] | None:
    for sw in sync_windows or []:
        if sw.get("kind") != "deny":
            continue
        if controller_name and sw.get("controller") and sw["controller"] != controller_name:
            continue
        if sw.get("active_at_end") is True:
            return sw
        if sw.get("start") and sw.get("end"):
            s = datetime.fromisoformat(str(sw["start"]))
            e = datetime.fromisoformat(str(sw["end"]))
            if s <= now <= e:
                return sw
    return None


def _target_in_git_repo(action: PlanAction, ctx: SafetyContext) -> bool:
    kind = action.target.partition("/")[0]
    if kind in GIT_KINDS:
        return True
    if ctx.attribution and ctx.attribution.change_event:
        ce = ctx.attribution.change_event
        if ce.source == "git" or ce.repository == "infra/mesh":
            return True
    return False


def _matches_controller_path(ctl: dict[str, Any], ctx: SafetyContext) -> bool:
    path = str(ctl.get("path", ""))
    if not path:
        return True
    if ctx.attribution and ctx.attribution.change_event and ctx.attribution.change_event.repository:
        return ctx.attribution.change_event.repository == path
    # Mesh objects live under infra/mesh
    return path == "infra/mesh"


class SelfHealOwnershipGuard:
    id = "self_heal_ownership"

    def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict:
        if action.action == "escalate":
            return GuardVerdict(
                guard=self.id, verdict="PASS", reason="escalation does not contend with controllers"
            )

        ladder_map = {lv.action: lv for lv in ctx.config.ladder.levels}
        lvl = ladder_map.get(action.action)
        via = lvl.via if lvl else action.args.get("via")

        controllers = list(ctx.scenario_context.get("controllers") or [])
        sync_windows = list(ctx.scenario_context.get("sync_windows") or [])
        owning = [c for c in controllers if c.get("self_heal") and _matches_controller_path(c, ctx)]

        if not owning:
            return GuardVerdict(
                guard=self.id, verdict="PASS", reason="no self-healing controller owns this target path"
            )

        ctl = owning[0]
        ctl_name = str(ctl.get("name", "argocd"))
        ctl_app = str(ctl.get("app", "infra-mesh"))
        ctl_path = str(ctl.get("path", "infra/mesh"))
        revert_s = ctl.get("revert_within_seconds", 30)
        backoff = ctl.get("self_heal_backoff_seconds", [2, 6, 18, 54, 162, 300])

        if via == "git" or action.action in ("open_revert_pr", "field_level_change"):
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason=f"{ctl_name} owns {ctl_path}; Git PR route aligns with declared state",
                details={"controller": f"{ctl_name}/{ctl_app}", "path": ctl_path},
            )

        if via != "out_of_band" and action.action != "roll_back":
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason=f"route-level action {action.action} does not mutate {ctl_path} Git manifest",
            )

        # Active deny sync window suspends self-heal, so out-of-band won't be reverted right now.
        active_deny = is_deny_window_active(sync_windows, ctl_name, ctx.now)
        if active_deny:
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason=f"{ctl_name} self-heal is suspended by active deny window until {_window_end_bst(active_deny, ctx.now)}",
                details={"controller": f"{ctl_name}/{ctl_app}", "path": ctl_path, "sync_window_paused": True},
            )

        if ctx.demo_override:
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason=f"demo override enabled: {ctl_name} self-heal owns {ctl_path} and is expected to revert",
                details={"controller": f"{ctl_name}/{ctl_app}", "path": ctl_path, "demo_override": True},
            )

        ev_ids = list(ctx.attribution.evidence_ids) if ctx.attribution else []
        details = {
            "controller": f"{ctl_name}/{ctl_app}",
            "app": ctl_app,
            "path": ctl_path,
            "revert_within_seconds": revert_s,
            "backoff_seconds": backoff,
            "evidence_ids": ev_ids,
        }
        has_git_route = _target_in_git_repo(action, ctx)

        if ctx.is_explicit_oob or not has_git_route:
            if has_git_route:
                details["offered_action"] = "open_revert_pr"
            return GuardVerdict(
                guard=self.id,
                verdict="REFUSE",
                reason=(
                    f"{ctl_name} self-heal owns {ctl_path} and reverts out-of-band changes within "
                    f"{revert_s}s; use the Git PR route instead"
                ),
                error_code="CONTROLLER_CONFLICT",
                details=details,
            )

        # Automatic plan assembly rewrites out-of-band candidate to the Git route.
        details["rewritten_to"] = "open_revert_pr"
        return GuardVerdict(
            guard=self.id,
            verdict="REWRITE",
            reason=f"{ctl_name} self-heal owns {ctl_path}: rewrote out-of-band action to open_revert_pr",
            details=details,
        )
