# ADR 0001 — Hexagonal core with config-selected adapters

- **Status:** Proposed (accepted in principle by the architecture test)
- **Date:** 2026-12-04

## Context

The brief demands one rule above all: the reasoning/core must not depend on a framework, a database, an
HTTP client, an LLM SDK, an observability library, Git or Kubernetes. At the same time a judge must be
able to swap a telemetry source live (`fixture -> prometheus`) without a code change.

## Decision

`backend/core/` owns the domain models, lifecycle, pipeline, ports (`core/ports/`) and pure logic.
Driving adapters (`api/`, `worker/`) call core; driven adapters (`adapters/`) implement core ports.
`backend/wiring.py` is the only composition root: it reads `config/adapters.yaml` and builds each port from
a registry. Swapping is `PUT /adapters` (atomic file write) followed by `POST /adapters/reload`, which
rebuilds the ports and appends `adapter_swapped` per changed port.

The law is executable: `backend/importlinter.ini` plus
`backend/tests/arch/test_core_purity.py` (core must not import `api`, `worker`, `wiring` or an outer
library) and `test_no_hardcoded_ids.py` (no fixture IDs/SHAs/authors in logic). `make check` runs both.

## Consequences

- A port can have a fixture and a live adapter with identical protocols; contract tests compare them.
- A missing adapter fails loudly at construction (`AdapterNotBuilt`), naming the owning track.
- Config-only change means no rebuild of the core, and every swap is auditable.
- Cost: one composition file to maintain and a small amount of port boilerplate.

## Alternatives rejected

- Framework models shared with the API — couples the domain to FastAPI and breaks replay tests.
- Importing adapters directly from core — convenient, and impossible to test without infrastructure.
- Environment variables per adapter — cannot be inspected, diffed or audited like a YAML snapshot.

Files: `backend/wiring.py`, `backend/importlinter.ini`, `backend/core/ports/`,
`backend/tests/arch/test_core_purity.py`, `backend/api/routers/track4.py`.
