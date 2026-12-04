# DuiPata — CHA-BAGAN OPS AI

DuiPata is a bounded AI incident commander built for the **AI Builders Hackathon 2026 (Powered By Phitron)** — Grand Finale Challenge: **CHA-BAGAN OPS AI**. It reads telemetry, finds the one broken object and field, proposes a field-exact Git revert, and proves the fix in a Saga. The model proposes; code guards; a named human decides. Every state change is an event with an audit trail, and every number says whether it was measured, implemented, simulated or merely proposed.

The name is Bengali for "pulling both ends of the rope": the machine does the work, the owner keeps the authority.

## The 8-stage chain

```mermaid
flowchart LR
  C[Collect] --> O[Observe] --> R[Correlate] --> A[Attribute]
  A --> D[Decide] --> X[Remediate] --> V[Verify] --> L[Learn]
```

- **Collect** — load the scenario bundle and pin the fixture clock.
- **Observe** — score the SLI from raw requests, with config-driven exclusions.
- **Correlate** — search metrics, logs, traces and changes for the same window.
- **Attribute** — rank hypotheses, rule out the innocent, name the object and field.
- **Decide** — run the safety chain in code; the model may only propose.
- **Remediate** — open the revert PR (simulated by default) and wait.
- **Verify** — cause removed, symptom resolved after the hold.
- **Learn** — PIR, correction reuse, budget update.

## Quick start

Prerequisites: Docker Desktop with Compose v2, Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Node 22 and `pnpm` 10.

```bash
cp .env.example .env
ollama pull qwen3:8b          # once, on the host
make up                       # or: make up-core (no Grafana/Loki/Tempo)
make migrate seed
# open http://localhost:3001
```

`make up-core` runs PostgreSQL, the API, the worker, the collector, Prometheus and the web app. `make up` adds Loki, Tempo, Grafana, Ollama wiring and the exemplar sidecar. The API is at http://localhost:8080 through nginx; `GET /healthz` is the liveness probe.

Stop everything with `make down`.

## Configuration — what judges can change

Every threshold lives in `config/`, never in code. `core/config.py` hashes the set into a snapshot id that every incident records.

| File | What it controls |
|---|---|
| `config/slo.yaml` | Objective, error budget, burn tiers, exclusion rules (canary, mesh-local rate limit, retried attempts). Change an exclusion and the same stored rows are re-scored. |
| `config/agent.yaml` | Model, autonomy ladder, guardrail patterns (including injection phrases), budget caps, demo approval timeout. |
| `config/mechanisms.yaml` | Cause patterns: the signals a mechanism must show and the field-level fix it implies. |
| `config/safety_chain.yaml` | Guard order and thresholds: human recency, controller conflict, approval, blast radius, idempotency, kill switch, reversibility, budget. |
| `config/ladder.yaml` | Allowed actions, targets and arguments (the only actions the model can ever pick). |
| `config/adapters.yaml` | Which adapter serves each port. Swapping is a config write plus reload, with an `adapter_swapped` event. |

Autonomy (L0–L3) and the kill switch are runtime state, changed from the top bar / S10. The kill switch forces L0 immediately.

## Demo roles

No real authentication: the chosen role is sent as `X-DuiPata-Role` / `X-DuiPata-Actor` on every request, and the server still enforces it.

| Role | Seeded actor | May |
|---|---|---|
| On-call SRE | `sre-demo` | Replay scenarios, close incidents, confirm pages |
| Platform engineer | `platform-demo` | Approve plans, swap adapters, edit SLOs |
| Service owner | `owner-demo` | Confirm or correct attribution |
| Engineering manager | `manager-demo` | Read burn and budget consumption |

Switch with the role picker in the top bar; buttons the role cannot use are disabled and state the required role.

## Data reset and seed

```bash
make demo-reset                        # truncate derived state, keep config snapshots, seed roles, replay A
python scripts/reseed_and_rename.py --seed 424242
```

`make demo-reset` restores `config/*.yaml` from Git, sets autonomy to L1 with the kill switch off, then replays A (corrected) so S1 is populated. `reseed_and_rename.py` regenerates the fixtures under `data/fixtures-seed-<n>/` with every request/metric/log/span/config ID, commit SHA, author email and merchant id remapped consistently, and writes `RENAME_MAP.json`. `POST /scenarios/reseed` replays A–H against both roots and compares the decisions: same status, severity, object/field/mechanism and deciding guard; different IDs.

## AI approach

The model is `qwen3:8b` through Ollama with structured outputs (`reasoning: llm`). It receives the incident window, the normalised observations, candidate changes and the allowed action ladder. It returns a ranked attribution and, later, a plan selected from the ladder.

The rules engine still decides when the model cannot: schema-invalid output, invented evidence IDs, out-of-policy actions, repeated identical plans, a breaker-open state, or budget exhaustion. Those paths fall back to deterministic rules and are recorded as such. A prompt is not a guardrail: model output passes five code layers (schema, evidence existence, policy, safety chain, budget) before an action exists, and every refusal names its layer.

One observed limitation: the model may read `hotfix:` as intent to mitigate. DuiPata records that intent but still applies `human_recency`, so a change made minutes ago requires a human approval rather than an automatic revert. A model citing an ID that does not exist in the store is rejected by the evidence layer before a plan is shown.

## Architecture

Hexagonal, one composition root:

```
api/ worker/        driving adapters (FastAPI, outbox consumer)
      |
     core/          domain, pipeline, ports, lifecycle, guardrails, projections
      |
adapters/           telemetry, changes, reasoning, remediation, store, clock, notification
      |
  wiring.py         the only place that reads config/adapters.yaml and builds a port
```

| Pattern | Where |
|---|---|
| Hexagonal ports and adapters | `backend/core/ports/`, `backend/adapters/`, `backend/wiring.py` |
| Event sourcing + transactional outbox | `backend/core/events.py`, `backend/core/lifecycle.py`, `backend/adapters/store/`, `backend/migrations/001_init.sql` |
| Saga with compensating steps | `backend/core/saga/`, `backend/adapters/remediation/` |
| Guardrails outside the model | `backend/core/plan/`, `backend/core/safety/`, `config/safety_chain.yaml` |
| SLI from raw series | `backend/core/collect/`, `backend/core/observe/`, `config/slo.yaml` |
| Projections rebuilt from events | `backend/core/projections.py` |

C4 context and container diagrams: [`docs/c4/context.md`](docs/c4/context.md), [`docs/c4/container.md`](docs/c4/container.md). Decisions and rejected alternatives: [`docs/adr/`](docs/adr/).

## External dependencies and versions

Pinned by `uv.lock` and `pnpm-lock.yaml`; infrastructure images by `infra/docker-compose.yml`.

- Python 3.12, FastAPI, Pydantic v2, psycopg 3, httpx, PyYAML, pytest, ruff, import-linter.
- Node 22, pnpm 10.17.1, Next.js 15.5.29, React 19.1, TypeScript 5, Tailwind 4, TanStack Query 5, Zustand 5, Playwright 1.65.
- PostgreSQL 16, OTel Collector, Prometheus, Loki, Tempo, Grafana, nginx, Ollama `qwen3:8b`.

## Attribution of reused resources

- `hackathon-materials/` is the organiser's material, imported unchanged from [`LotifurShabbir/pset_final`](https://github.com/LotifurShabbir/pset_final); `infra/` adapts its stack and fault scripts.
- The design kit in `design-kit/` (F2 Public Record, Garden Rows, Amanat) is the team's work; `design-kit/DECISIONS.md` records which picks shipped.
- Fonts: Public Sans, JetBrains Mono and Noto Sans Bengali, all SIL Open Font License 1.1, self-hosted by `next/font` at build time; `frontend/scripts/fetch-fonts.mjs` can vendor them for an offline build.
- Research references and the reading choices are in [`docs/RESEARCH_AND_DESIGN.md`](docs/RESEARCH_AND_DESIGN.md).

## Known limitations

- The cluster and Git are simulated by default; `remediation: simulated` changes nothing real. A live `git_pr` adapter exists but needs a configured repository.
- J's shipped seed is designed not to page; the runner checks that no burn is reported.
- Calibration is against the public acceptance oracle, not organiser ground truth.
- One machine, one PostgreSQL; the second API instance and nginx demonstrate failover, not production HA.
- Full observability profile (`--profile full`), `scripts/chaos.sh`, and post-polish Playwright `E2E_FULL=1` re-verification remain pending Docker rebuild (see `docs/EVIDENCE.md`).

## Scenarios

| Scenarios | How to run | Reading |
|---|---|---|
| A–H | S10 Replay, or `POST /scenarios/{id}/replay` | `corrected` (default) or `part1` |
| I–Q | S10 → Part II cards, or `scripts/run_scenarios.py --all` | corrected |
| R | S10 → R; runs corrected A with the faulty reasoning adapter | corrected |
| 10 variants | S10 → Variants, grouped by R8/R10/R11 | corrected |
| Reseed | S10 → Reseed and rename, or `POST /scenarios/reseed` | corrected for A–H |

`scripts/run_scenarios.py` prints scenario, reading, final status, severity, attribution/abstention, deciding guard, burn, budget and pass/fail; it writes `data/runs/<timestamp>.json` and exits non-zero on a mismatch. `scripts/chaos.sh` runs the worker/Collector/api1/LLM chaos sequence.

## Final readiness (statement §15)

- [x] Repository, runnable app and demo are in one place.
- [x] The 8 stages, the safety chain and the audit trail are implemented in code.
- [x] A–H and I–R fixture formats and the acceptance/Part II cases are read by the runner and tests.
- [x] Config-only adapter swap is demonstrated by `/adapters` and recorded as `adapter_swapped`.
- [x] Five ADRs and C4 context/container diagrams exist.
- [x] `docs/EVIDENCE.md` gives every claim an environment, workload, steps, expected/observed, artefacts, limitation and 14D label.
- [x] Acceptance A–H, Part II and 10 variants pass locally (`36/36 HIT` in `scripts/run_scenarios.py --all --local`, `test_part1.py` & `test_part2.py`); chaos & full post-rebuild E2E pending (see `docs/EVIDENCE.md`).
- [x] UI: S1, S2, S10 and adapter swap use tokens only, AA contrast, 44 px targets, 360 px, BST times, 14D labels and decision-source tags.

## Frozen commit

```
commit: <run `make freeze`>
seed:   20261203
```
