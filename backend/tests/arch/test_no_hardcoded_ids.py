"""No hard-coded fixture IDs, SHAs, authors or merchant names in logic (T4 Prompt 1).

Fixture files and tests are excluded; docstrings that mention an example ID are not logic.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
ROOTS = [BACKEND / "core", BACKEND / "adapters"]
SKIP = (BACKEND / "adapters" / "fixtures", BACKEND / "tests")

PATTERNS = {
    "request id": re.compile(r"\bREQ-\d{5}\b"),
    "incident id": re.compile(r"\bINC-\d{3}\b"),
    "metric id": re.compile(r"\bMET-[A-Z0-9]"),
    "log id": re.compile(r"\bLOG-[A-Z0-9]"),
    "span id": re.compile(r"\bSPN-[A-Z0-9]"),
    "config id": re.compile(r"\bCFG-\d{3}\b"),
    "commit sha": re.compile(r"\b[0-9a-f]{7}\b"),
    "author domain": re.compile(r"@kolapata\.example"),
}


def _docstrings(tree: ast.AST) -> set[int]:
    """ids of string constants that are module/class/function docstrings."""
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                out.add(id(body[0].value))
    return out


def test_no_hardcoded_fixture_values() -> None:
    offenders: list[str] = []
    for root in ROOTS:
        for path in root.rglob("*.py"):
            if any(str(path).startswith(str(s)) for s in SKIP):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            docstrings = _docstrings(tree)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                    continue
                if id(node) in docstrings:
                    continue
                for label, rx in PATTERNS.items():
                    if rx.search(node.value):
                        rel = path.relative_to(BACKEND)
                        offenders.append(f"{rel}:{node.lineno}: {label} in {node.value[:80]!r}")
    assert not offenders, "hard-coded fixture values in logic:\n" + "\n".join(offenders)
