from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from adapters.fixtures.loader import clear_cache

ROOT = Path(__file__).resolve().parents[4] / "hackathon-materials" / "fixtures"


@pytest.fixture(scope="session")
def fx() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def index() -> dict:
    return json.loads((ROOT / "index.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def adv_index() -> dict:
    return json.loads((ROOT / "advanced" / "index.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _fresh_cache():
    clear_cache()
    yield


@pytest.fixture()
def reseeded(tmp_path_factory) -> Path:
    """A copy of fixtures/ in the data/fixtures-seed-<n> layout."""
    dst = tmp_path_factory.mktemp("seed") / "fixtures-seed-7"
    shutil.copytree(ROOT, dst)
    return dst
