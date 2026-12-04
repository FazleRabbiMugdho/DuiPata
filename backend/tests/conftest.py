from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from adapters.clock.fixture import FixtureClock
from adapters.store.sqlite_test import SqliteTestAuditStore
from core.config import ConfigBundle, load_config
from core.pipeline import Ports

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("DUIPATA_CONFIG_DIR", str(ROOT / "config"))
os.environ.setdefault("FIXTURES_DIR", str(ROOT / "hackathon-materials" / "fixtures"))


@pytest.fixture(scope="session")
def config() -> ConfigBundle:
    return load_config(ROOT / "config")


@pytest.fixture()
def store() -> SqliteTestAuditStore:
    return SqliteTestAuditStore()


@pytest.fixture()
def clock() -> FixtureClock:
    return FixtureClock(datetime(2026, 5, 4, 2, 5, tzinfo=UTC))


@pytest.fixture()
def ports(store, clock) -> Ports:
    return Ports(audit_store=store, clock=clock)
