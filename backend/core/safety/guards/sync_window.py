"""Guard 4: sync_window (§2.6, variants/gitops-sync-window, variants/gitops-flux-slow)."""

from __future__ import annotations

from core.models.plan import GuardVerdict, PlanAction

from .base import SafetyContext
from .self_heal_ownership import _window_end_bst, is_deny_window_active


class SyncWindowGuard:
    id = "sync_window"

    def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict:
        if action.action == "escalate":
            return GuardVerdict(guard=self.id, verdict="PASS", reason="no sync conflict on escalate")

        sync_windows = list(ctx.scenario_context.get("sync_windows") or [])
        controllers = list(ctx.scenario_context.get("controllers") or [])
        ladder_map = {lv.action: lv for lv in ctx.config.ladder.levels}
        lvl = ladder_map.get(action.action)
        via = lvl.via if lvl else action.args.get("via")

        active_deny = is_deny_window_active(sync_windows, "", ctx.now)
        if active_deny:
            end_bst = _window_end_bst(active_deny, ctx.now)
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason=f"self-heal will not fight during the deny window; a PR cannot sync until {end_bst}",
                details={
                    "sync_window_active": True,
                    "kind": active_deny.get("kind", "deny"),
                    "controller": active_deny.get("controller"),
                    "end_bst": end_bst,
                },
            )

        # Flux-style interval controller prediction
        interval_ctls = [c for c in controllers if c.get("interval")]
        if interval_ctls:
            ctl = interval_ctls[0]
            interval = str(ctl["interval"])
            name = str(ctl.get("name", "flux"))
            details = {"controller": name, "interval": interval, "path": ctl.get("path")}
            if via == "out_of_band" or action.action == "roll_back":
                if ctx.demo_override:
                    return GuardVerdict(
                        guard=self.id,
                        verdict="PASS",
                        reason=f"demo override: {name} will reconcile and revert within {interval}",
                        details=details,
                    )
                details["rewritten_to"] = "open_revert_pr"
                return GuardVerdict(
                    guard=self.id,
                    verdict="REWRITE",
                    reason=f"out-of-band fix would be reverted at the next reconcile (<= {interval})",
                    details=details,
                )
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason=f"{name} reconciles every {interval}; Git route avoids silent regression",
                details=details,
            )

        return GuardVerdict(guard=self.id, verdict="PASS", reason="no deny sync window is active")
