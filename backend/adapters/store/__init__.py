"""audit_store adapters: postgres (default) and sqlite_test (in-memory, tests only)."""

from .postgres_audit import PostgresAuditStore
from .sqlite_test import SqliteTestAuditStore

REGISTRY = {
    "postgres": lambda cfg, **_: PostgresAuditStore(),
    "sqlite_test": lambda cfg, **_: SqliteTestAuditStore(),
}
__all__ = ["REGISTRY", "PostgresAuditStore", "SqliteTestAuditStore"]
