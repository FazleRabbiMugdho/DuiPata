#!/usr/bin/env python3
"""Regenerate the fixtures with another seed and rename every identity consistently (A19).

  python scripts/reseed_and_rename.py --seed 424242

Writes data/fixtures-seed-<n>/ by running hackathon-materials/tools/make_fixtures.py --seed n
(its output is never edited), then remaps request/metric/log/span/config IDs, 7-hex commit SHAs,
author emails and merchant ids with one deterministic map across every file. The map is written
to data/fixtures-seed-<n>/RENAME_MAP.json so a judge can verify no outcome moved.

The source fixtures are never mutated; load_bundle() already accepts a reseeded root.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
MAKE = REPO / "hackathon-materials" / "tools" / "make_fixtures.py"
SOURCE = REPO / "hackathon-materials" / "fixtures"

ID_RX = re.compile(r"\b(REQ|MET|LOG|SPN|CFG)-([A-Za-z]?\d+)\b")
SHA_RX = re.compile(r"\b[0-9a-f]{7}\b")
EMAIL_RX = re.compile(r"([\w.+-]+)@kolapata\.example")
MERCHANT_KEYS = {"merchant_id", "merchantid", "merchant"}
BOT = re.compile(r"bot|ci|flux|argo|renovate|dependabot|system", re.I)


def _digest(seed: int, value: str) -> str:
    return hashlib.sha256(f"{seed}:{value}".encode()).hexdigest()


class Renamer:
    def __init__(self, seed: int) -> None:
        self.seed = seed
        self.ids: dict[str, str] = {}
        self.shas: dict[str, str] = {}
        self.authors: dict[str, str] = {}
        self.merchants: dict[str, str] = {}
        self._counts: dict[str, int] = {}

    def _next(self, prefix: str) -> str:
        n = self._counts.get(prefix, 0) + 1
        self._counts[prefix] = n
        return f"{self.seed % 1000:03d}{n:04d}"

    def id(self, match: re.Match[str]) -> str:
        old = match.group(0)
        if old not in self.ids:
            self.ids[old] = f"{match.group(1)}-{self._next(match.group(1))}"
        return self.ids[old]

    def sha(self, match: re.Match[str]) -> str:
        old = match.group(0)
        if old not in self.shas:
            digest = _digest(self.seed, old)[:7]
            while digest == old or digest in self.shas.values():
                digest = _digest(self.seed, digest)[:7]
            self.shas[old] = digest
        return self.shas[old]

    def email(self, match: re.Match[str]) -> str:
        old = match.group(0)
        if old in self.authors:
            return self.authors[old]
        local = match.group(1)
        if BOT.search(local):
            self.authors[old] = old
        else:
            self.authors[old] = f"operator-{self._next('AUTHOR').lower()}@kolapata.example"
        return self.authors[old]

    def merchant(self, value: str) -> str:
        if value not in self.merchants:
            self.merchants[value] = f"MER-{self._next('MER')}"
        return self.merchants[value]

    def text(self, value: str) -> str:
        # commits first: a freshly generated numeric id can look like a 7-hex SHA
        value = SHA_RX.sub(self.sha, value)
        value = ID_RX.sub(self.id, value)
        return EMAIL_RX.sub(self.email, value)

    def walk(self, node: Any) -> Any:
        if isinstance(node, str):
            return self.text(node)
        if isinstance(node, list):
            return [self.walk(v) for v in node]
        if isinstance(node, dict):
            return {
                k: (self.merchant(v) if k.lower() in MERCHANT_KEYS and isinstance(v, str) else self.walk(v))
                for k, v in node.items()
            }
        return node


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out = Path(args.out) if args.out else REPO / "data" / f"fixtures-seed-{args.seed}"
    if out.exists():
        shutil.rmtree(out)
    subprocess.run(  # noqa: S603 (fixed argv, no shell)
        [sys.executable, str(MAKE), "--seed", str(args.seed), "--out", str(out)],
        cwd=REPO,
        check=True,
    )

    renamer = Renamer(args.seed)
    files = 0
    for path in out.rglob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(renamer.walk(doc), indent=1), encoding="utf-8")
        files += 1

    mapping = {
        "seed": args.seed,
        "source": str(SOURCE.relative_to(REPO)),
        "files": files,
        "ids": renamer.ids,
        "commits": renamer.shas,
        "authors": renamer.authors,
        "merchants": renamer.merchants,
    }
    (out / "RENAME_MAP.json").write_text(json.dumps(mapping, indent=2, sort_keys=True), encoding="utf-8")
    print(
        f"reseeded {files} files into {out.relative_to(REPO)}: "
        f"{len(renamer.ids)} ids, {len(renamer.shas)} commits, {len(renamer.authors)} authors renamed"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
