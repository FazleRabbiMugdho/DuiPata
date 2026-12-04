"""R13: the three 14B alerts and the dead-man's switch, as a pure state machine.

Each alert has a condition, a window and a RECOVERY condition. `evaluate` takes the previous state and the current inputs and
returns the new state plus the transitions (fired / cleared). It never repeats a transition: a firing alert stays firing silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from core.config import AlertsCfg

WATCHDOG, BURN, STALLED, REVERT = (
    "DuiPataWatchdog",
    "DuiPataBurnPage",
    "DuiPataWorkerStalled",
    "DuiPataSelfHealRevert",
)


@dataclass(frozen=True)
class AlertDef:
    id: str
    name: str
    severity: str
    window: str
    condition: str
    recovery: str


def definitions(cfg: AlertsCfg, page_factor: float) -> dict[str, AlertDef]:
    return {
        BURN: AlertDef(
            BURN,
            "Fast burn, both windows",
            "page",
            "1h and 5m",
            f"burn(1h) >= {page_factor:g}x AND burn(5m) >= {page_factor:g}x",
            f"burn(5m) < {page_factor:g}x (the short window resets fast, §17 #6)",
        ),
        STALLED: AlertDef(
            STALLED,
            "Worker stalled",
            "page",
            f"{cfg.stalled_for_s}s",
            f"worker heartbeat older than {cfg.heartbeat_max_age_s}s OR oldest outbox row older than {cfg.queue_max_age_s}s, for {cfg.stalled_for_s}s",
            f"heartbeat age < {cfg.heartbeat_max_age_s}s AND queue age < {cfg.queue_max_age_s}s",
        ),
        REVERT: AlertDef(
            REVERT,
            "Self-heal reverted a change",
            "ticket",
            f"{cfg.self_heal_window_s // 60}m",
            f"a self_heal_reverted event in the last {cfg.self_heal_window_s // 60} minutes",
            f"no revert for {cfg.self_heal_window_s // 60} minutes",
        ),
        WATCHDOG: AlertDef(
            WATCHDOG,
            "Dead-man's switch",
            "none",
            "always",
            "always firing (vector(1))",
            "never clears: if it stops arriving, monitoring is blind",
        ),
    }


@dataclass
class Inputs:
    burn_5m: float | None = None
    burn_1h: float | None = None
    heartbeat_age_s: float | None = None
    queue_age_s: float | None = None
    reverts_in_window: int = 0
    evidence: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class Transition:
    alert: str
    kind: str  # "fired" | "cleared"
    value: Any
    at: datetime
    key: str  # unique per firing episode: lets two evaluators agree that only one of them writes the event


def _cond(i: Inputs, cfg: AlertsCfg, page_factor: float) -> dict[str, tuple[bool, Any]]:
    stalled = (i.heartbeat_age_s is None or i.heartbeat_age_s > cfg.heartbeat_max_age_s) or (
        i.queue_age_s is not None and i.queue_age_s > cfg.queue_max_age_s
    )
    return {
        BURN: (
            (i.burn_1h or 0) >= page_factor and (i.burn_5m or 0) >= page_factor,
            {"burn_1h": i.burn_1h, "burn_5m": i.burn_5m},
        ),
        STALLED: (stalled, {"heartbeat_age_s": i.heartbeat_age_s, "queue_age_s": i.queue_age_s}),
        REVERT: (i.reverts_in_window > 0, {"reverts": i.reverts_in_window}),
        WATCHDOG: (True, {"up": 1}),
    }


def evaluate(
    inputs: Inputs, prev: dict[str, dict[str, Any]], now: datetime, cfg: AlertsCfg, page_factor: float
) -> tuple[dict[str, dict[str, Any]], list[Transition]]:
    """State per alert: {state: ok|pending|firing, since, fired_at, cleared_at, value}."""
    out: dict[str, dict[str, Any]] = {}
    trans: list[Transition] = []
    for aid, (active, value) in _cond(inputs, cfg, page_factor).items():
        st = dict(prev.get(aid) or {"state": "ok", "since": None, "fired_at": None, "cleared_at": None})
        st["value"] = value
        iso = now.isoformat()
        if aid == BURN:
            clear_now = (inputs.burn_5m or 0) < page_factor
            if st["state"] != "firing" and active:
                st.update(state="firing", fired_at=iso, since=iso)
                trans.append(Transition(aid, "fired", value, now, f"{aid}:{iso}"))
            elif st["state"] == "firing" and clear_now:
                st.update(state="ok", cleared_at=iso, since=iso)
                trans.append(Transition(aid, "cleared", value, now, f"{aid}:{st['fired_at']}:clear"))
        elif aid == STALLED:
            if active:
                if st["state"] == "ok":
                    # back-date to when the condition really became true, not to when we first looked: a poll that starts late
                    # must not delay the page. Fires when the heartbeat is max_age + stalled_for old (15 s + 30 s = 45 s).
                    over = max(
                        (inputs.heartbeat_age_s or 0) - cfg.heartbeat_max_age_s
                        if inputs.heartbeat_age_s is not None
                        else 0,
                        (inputs.queue_age_s or 0) - cfg.queue_max_age_s
                        if inputs.queue_age_s is not None
                        else 0,
                        0,
                    )
                    st.update(state="pending", since=(now - timedelta(seconds=over)).isoformat())
                if (
                    st["state"] == "pending"
                    and (now - datetime.fromisoformat(st["since"])).total_seconds() >= cfg.stalled_for_s
                ):
                    st.update(state="firing", fired_at=iso)
                    trans.append(Transition(aid, "fired", value, now, f"{aid}:{st['since']}"))
            else:
                if st["state"] == "firing":
                    trans.append(Transition(aid, "cleared", value, now, f"{aid}:{st['fired_at']}:clear"))
                    st.update(cleared_at=iso)
                if st["state"] in ("pending", "firing"):
                    st.update(state="ok", since=iso)
        elif aid == REVERT:
            if active and st["state"] != "firing":
                st.update(state="firing", fired_at=iso, since=iso)
                trans.append(Transition(aid, "fired", value, now, f"{aid}:{iso}"))
            elif not active and st["state"] == "firing":
                st.update(state="ok", cleared_at=iso, since=iso)
                trans.append(Transition(aid, "cleared", value, now, f"{aid}:{st['fired_at']}:clear"))
        else:  # watchdog: fires once, never clears
            if st["state"] != "firing":
                st.update(state="firing", fired_at=iso, since=iso)
                trans.append(Transition(aid, "fired", value, now, f"{aid}:{iso}"))
        out[aid] = st
    return out, trans
