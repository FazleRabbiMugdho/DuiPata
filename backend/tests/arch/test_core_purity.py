"""Hexagonal law: core imports nothing from a framework, DB, HTTP client, LLM, telemetry lib, Git, K8s or an outer layer."""

from __future__ import annotations

import ast
import configparser
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def forbidden() -> set[str]:
    cp = configparser.ConfigParser()
    cp.read(BACKEND / "importlinter.ini")
    raw = cp["importlinter:contract:core-purity"]["forbidden_modules"]
    return {m.strip() for m in raw.splitlines() if m.strip()}


def top_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.add(node.module.split(".")[0])
    return out


def test_core_has_no_forbidden_imports() -> None:
    bad = forbidden()
    offenders = {
        str(p.relative_to(BACKEND)): sorted(top_modules(p) & bad) for p in (BACKEND / "core").rglob("*.py")
    }
    offenders = {k: v for k, v in offenders.items() if v}
    assert not offenders, f"core is not pure: {offenders}"


def test_core_never_imports_the_composition_root() -> None:
    offenders = {
        str(p.relative_to(BACKEND)): sorted(top_modules(p) & {"wiring"})
        for p in (BACKEND / "core").rglob("*.py")
    }
    offenders = {k: v for k, v in offenders.items() if v}
    assert not offenders, f"core imports the composition root: {offenders}"


def test_adapters_never_import_the_api() -> None:
    offenders = {
        str(p.relative_to(BACKEND)): sorted(top_modules(p) & {"api"})
        for p in (BACKEND / "adapters").rglob("*.py")
    }
    offenders = {k: v for k, v in offenders.items() if v}
    assert not offenders, f"adapters import the driving layer: {offenders}"


def test_lint_imports_passes() -> None:
    r = subprocess.run(
        [sys.executable, "-m", "importlinter.cli", "--config", "importlinter.ini"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0 and "No module named" in r.stderr:  # fall back to the console script
        r = subprocess.run(
            ["lint-imports", "--config", "importlinter.ini"], cwd=BACKEND, capture_output=True, text=True
        )
    assert r.returncode == 0, r.stdout + r.stderr
