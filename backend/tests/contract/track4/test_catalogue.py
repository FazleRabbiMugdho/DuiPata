"""Track 4 contract cases: the scenario catalogue and adapter matrix mean the same thing live and from fixtures."""

from __future__ import annotations

from pathlib import Path

from adapters.fixtures.loader import default_root, index_entries
from api.roles import ROLES

from ..harness import Case, check, live_get

REPO = Path(__file__).resolve().parents[3]


def _catalogue() -> list[dict[str, str]]:
    e = index_entries(default_root())
    out = [{"id": i, "title": s["title"], "kind": "part1"} for i, s in e["part1"].items()]
    out += [{"id": i, "title": s["title"], "kind": "advanced"} for i, s in e["advanced"].items()]
    out.append({"id": "R", "title": "Faulty model", "kind": "agentic"})
    out += [{"id": i, "title": v["title"], "kind": "variant"} for i, v in e["variants"].items()]
    return out


def _key(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [{k: r[k] for k in ("id", "title", "kind")} for r in rows]


def test_scenario_catalogue_matches_fixtures_live() -> None:
    check(
        [
            Case(
                "scenarios",
                fixture=lambda: _catalogue(),
                live=lambda base: live_get("/scenarios"),
                select=_key,
            )
        ]
    )


def test_roles_are_the_seeded_matrix() -> None:
    """The UI's role gating is only correct if /roles is the matrix the frontend mirrors."""
    check(
        [
            Case(
                "roles",
                fixture=lambda: [{"role": r, **i} for r, i in ROLES.items()],
                live=lambda base: live_get("/roles"),
                select=lambda rows: sorted(
                    ({"role": r["role"], "label": r["label"], "may": sorted(r["may"])} for r in rows),
                    key=lambda r: r["role"],
                ),
            )
        ]
    )
