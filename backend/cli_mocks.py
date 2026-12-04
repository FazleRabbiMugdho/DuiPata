"""`python -m cli export-mocks`: write every example payload to frontend/src/mocks/<name>.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

MOCKS_DIR = Path(__file__).resolve().parent.parent / "frontend" / "src" / "mocks"


def to_json(v: Any) -> Any:
    if isinstance(v, BaseModel):
        return v.model_dump(mode="json")
    if isinstance(v, list):
        return [to_json(x) for x in v]
    if isinstance(v, dict):
        return {k: to_json(x) for k, x in v.items()}
    return v


def export_mocks(out: Path = MOCKS_DIR) -> list[Path]:
    from api.examples import all_examples

    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, value in all_examples().items():
        p = out / f"{name}.json"
        p.write_text(json.dumps(to_json(value), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(p)
    return written


def cmd_export_mocks(_: argparse.Namespace) -> None:
    files = export_mocks()
    print(f"wrote {len(files)} mocks to {MOCKS_DIR}")


def register(sub: Any) -> None:
    sub.add_parser("export-mocks").set_defaults(fn=cmd_export_mocks)
