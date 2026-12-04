"""ChangeEvent port adapters: fixture (4 sources) and git_local (GitPython)."""

from __future__ import annotations

from typing import Any

from .fixture_changes import FixtureChangeAdapter
from .git_local import GitLocalChangeAdapter

REGISTRY = {
    "fixture": lambda cfg, **deps: FixtureChangeAdapter(cfg, audit_store=deps.get("audit_store")),
    "git_local": lambda cfg, **_: GitLocalChangeAdapter(cfg),
}

__all__ = ["FixtureChangeAdapter", "GitLocalChangeAdapter", "REGISTRY"]
