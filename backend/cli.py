"""python -m cli <command>. Same code paths as the API."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import wiring
from api.roles import ROLES

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def cmd_migrate(_: argparse.Namespace) -> None:
    import psycopg

    dsn = __import__("os").environ["DATABASE_URL"]
    with psycopg.connect(dsn, autocommit=False) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        conn.commit()
        done = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
        for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if f.name in done:
                continue
            conn.execute(f.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (f.name,))
            conn.commit()
            print(f"applied {f.name}")
    print("migrations at head")


def cmd_rebuild(_: argparse.Namespace) -> None:
    n = wiring.get_app().ports.audit_store.rebuild_projections()
    print(f"rebuilt {n} incident rows")


def cmd_seed_roles(_: argparse.Namespace) -> None:
    store = wiring.get_app().ports.audit_store
    store.platform_state_set("roles", {r: {"role": r, **i} for r, i in ROLES.items()})
    print("seeded roles:", ", ".join(ROLES))


def cmd_run_scenario(a: argparse.Namespace) -> None:
    from worker.handlers_pipeline import request_replay, run_pipeline

    app = wiring.get_app()
    run_id = request_replay(app, a.scenario, a.reading)
    for row in app.ports.audit_store.outbox_claim("cli", 10):
        run_pipeline(row, app)
        app.ports.audit_store.outbox_done(row["id"])
    print(json.dumps({"run_id": run_id, "scenario": a.scenario, "reading": a.reading}))


def cmd_export_openapi(_: argparse.Namespace) -> None:
    from api.main import app

    out = Path(__file__).resolve().parent.parent / "frontend" / "openapi.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
    print(f"wrote {out}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate").set_defaults(fn=cmd_migrate)
    sub.add_parser("rebuild-projections").set_defaults(fn=cmd_rebuild)
    sub.add_parser("seed-roles").set_defaults(fn=cmd_seed_roles)
    r = sub.add_parser("run-scenario")
    r.add_argument("scenario")
    r.add_argument("--reading", choices=["corrected", "part1"], default="corrected")
    r.set_defaults(fn=cmd_run_scenario)
    sub.add_parser("export-openapi").set_defaults(fn=cmd_export_openapi)
    from importlib import import_module

    try:  # export-mocks is added by Wave 0B-Backend
        import_module("cli_mocks").register(sub)
    except ModuleNotFoundError:
        pass
    a = p.parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
