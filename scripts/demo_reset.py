#!/usr/bin/env python3
"""One-command demo reset (A15, A19): clean runs, seed roles, restore config, pre-warm A.

  make demo-reset

Keeps config_snapshots (the audit trail of what config each run used), truncates everything
derived, restores config/*.yaml from git, sets autonomy to L1 with the kill switch off, then
replays scenario A (corrected) so the Command center is populated.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
os.environ.setdefault("DUIPATA_CONFIG_DIR", str(REPO / "config"))
os.environ.setdefault("FIXTURES_DIR", str(REPO / "hackathon-materials" / "fixtures"))
os.environ.setdefault("DATABASE_URL", "postgresql://duipata:duipata@localhost:5432/duipata")

TABLES = (
    "events",
    "outbox",
    "idempotency_keys",
    "observations",
    "request_observations",
    "incidents_view",
    "plans_view",
    "actions_view",
    "budgets_view",
    "trajectories",
    "corrections",
    "platform_state",
)


def restore_config() -> None:
    if not (REPO / ".git").exists():
        print("not a git checkout; leaving config/*.yaml as it is")
        return
    subprocess.run(["git", "checkout", "--", "config"], cwd=REPO, check=True)  # noqa: S603,S607


def truncate(store: object) -> None:
    import psycopg

    dsn = os.environ["DATABASE_URL"]
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE")  # noqa: S608 (fixed list)
    print(f"truncated {len(TABLES)} tables")


def main() -> int:
    sys.path.insert(0, str(BACKEND))
    restore_config()

    import wiring
    from api.roles import ROLES
    from worker.handlers_pipeline import execute_replay, request_replay

    try:
        app = wiring.get_app()
        truncate(app.ports.audit_store)
    except Exception as exc:  # noqa: BLE001 (a demo reset without its database must say so)
        print(f"demo reset needs the compose database at {os.environ['DATABASE_URL']}: {exc}")
        return 1

    store = app.ports.audit_store
    store.platform_state_set("roles", {r: {"role": r, **i} for r, i in ROLES.items()})
    store.platform_state_set("autonomy", {"default": "L1", "per_incident": {}, "kill_switch": False})
    store.platform_state_set("kill_switch", False)
    print(f"seeded roles: {', '.join(ROLES)}")

    run_id = request_replay(app, "A", reading="corrected", enqueue=False)
    execute_replay({"payload": {"run_id": run_id, "scenario": "A", "reading": "corrected"}}, app)
    incidents = [r for r in store.projection("incidents") if r.get("run_id") == run_id]
    if not incidents:
        print("warning: A replayed but the chain ended before an incident (Tracks 1-3 stubs)")

    now = datetime.now(ZoneInfo("Asia/Dhaka")).strftime("%d %b %Y %H:%M:%S BST")
    print(f"DuiPata demo ready {now}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
