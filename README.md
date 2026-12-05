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

No `make` (for example Windows without Git Bash tools)? Run the compose command directly:

```bash
docker compose --env-file .env -f infra/docker-compose.yml --profile full up -d --build   # make up
docker compose --env-file .env -f infra/docker-compose.yml --profile full down            # make down
```

| URL | What |
|---|---|
| http://localhost:3001 | Web console (Next.js) |
| http://localhost:8080 | API through the nginx load balancer (`/healthz`, `/ready`, `/docs`) |
| http://localhost:8001 / :8002 | `api1` / `api2` directly |
| http://localhost:3000 | Grafana (`--profile full`) |
| http://localhost:9090 | Prometheus |
| localhost:5432 | PostgreSQL |

## Configuration — what judges can change

Every threshold lives in `config/`, never in code. `core/config.py` hashes the set into a snapshot id that every incident records.

| File | What it controls |
|---|---|
| `config/slo.yaml` | Objective, error budget, burn tiers, exclusion rules (canary, mesh-local rate limit, retried attempts). Change an exclusion and the same stored rows are re-scored. |
| `config/agent.yaml` | Model, autonomy ladder, guardrail patterns (including injection phrases), budget caps, demo approval timeout. |
| `config/mechanisms.yaml` | Cause patterns: the signals a mechanism must show and the field-level fix it implies. |
| `config/safety_chain.yaml` | Guard order and thresholds: human recency, emergency change, self-heal ownership, sync window, idempotency, blast radius, autonomy level, approval (kill switch and fail-closed run before the chain). |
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

Reasoning is one port (`reasoning`) with three adapters: `llm`, `rules`, `fault`. The `llm` adapter is a provider chain:

```mermaid
flowchart LR
  P[Groq openai/gpt-oss-120b] -->|error / breaker open / fault| F[Ollama qwen3:8b local]
  F -->|unavailable| R[Deterministic rules engine]
```

- **Primary:** Groq (`GROQ_API_KEY`), model `openai/gpt-oss-120b` (Groq retires models; check `GET /openai/v1/models` if you see a 404). **Fallback:** local Ollama (`OLLAMA_HOST`, default `qwen3:8b`). **Last resort:** the rules engine. Providers, models and the circuit breaker (2 failures in 60 s opens it for 120 s) are set in `config/agent.yaml`. Any Ollama model works, for example `llama3.3` after `ollama pull llama3.3` (about 43 GB; use `llama3.1:8b` on a laptop).
- `POST /faults/llm_outage` (needs `DUIPATA_DEMO=1`) forces the primary open for 120 s to show the fallback.
- The model receives the incident window, normalised observations, candidate changes and the allowed action ladder. It returns a ranked attribution and, later, a plan selected from the ladder.
- The rules engine decides when the model cannot: schema-invalid output, invented evidence IDs, out-of-policy actions, repeated identical plans, breaker-open state, or budget exhaustion. Those paths are recorded as such. A prompt is not a guardrail: model output passes five code layers (schema, evidence existence, policy, safety chain, budget) before an action exists, and every refusal names its layer.
- Where AI is load-bearing: mapping log lines to mesh failure modes, reading config diffs for intent, correlating a trace to the owning service, and writing the operator narrative with stated uncertainty.

One observed limitation: the model may read `hotfix:` as intent to mitigate. DuiPata records that intent but still applies `human_recency`, so a change made minutes ago requires human approval rather than an automatic revert.

## System architecture

### Runtime view

```mermaid
flowchart TB
  U[Operator browser] --> WEB[web: Next.js console :3001]
  WEB -->|REST + role headers| LB[nginx LB :8080]
  LB --> A1[api1 FastAPI]
  LB --> A2[api2 FastAPI]
  A1 & A2 --> CORE[core: pipeline, lifecycle, guardrails, saga]
  W[worker: outbox consumer + timers] --> CORE
  CORE --> PG[(PostgreSQL: events, outbox, projections, platform_state)]
  CORE --> PORTS{{Ports}}
  PORTS --> TEL[telemetry: fixtures or Prometheus/Loki/Tempo]
  PORTS --> CHG[changes: fixtures or local git]
  PORTS --> LLM[reasoning: Groq / Ollama / rules]
  PORTS --> REM[remediation: simulated or git PR]
  PORTS --> NOT[notification: log or webhook]
  OTEL[OTel Collector] --> TEL
```

- **Two API instances behind nginx** demonstrate failover. A deliberate `503` (`READ_ONLY_MODE`, `NOT_READY`) is passed through as JSON, not retried.
- **The worker** consumes the transactional outbox: it executes actions, runs verify-after hold timers, sends notifications and fires approval timeouts. Killing it mid-action yields one effect, because actions carry idempotency keys.
- **PostgreSQL** is the single source of truth. If it is down, the API serves cached reads and refuses writes with `503 READ_ONLY_MODE`.

### Layers

```
api/ worker/        driving adapters (FastAPI, outbox consumer)
      |
     core/          domain, pipeline, ports, lifecycle, guardrails, projections
      |
adapters/           telemetry, changes, reasoning, remediation, store, clock, notification
      |
  wiring.py         the only place that reads config/adapters.yaml and builds a port
```

`import-linter` (`backend/importlinter.ini`) enforces that `core/` never imports `adapters/`.

### Incident lifecycle

```mermaid
stateDiagram-v2
  [*] --> DETECTED
  DETECTED --> ATTRIBUTING
  ATTRIBUTING --> ATTRIBUTED
  ATTRIBUTING --> NEEDS_REVIEW: abstain
  ATTRIBUTED --> PLANNING
  PLANNING --> AWAITING_APPROVAL: guard requires a human
  PLANNING --> EXECUTING: auto-allowed at this autonomy level
  AWAITING_APPROVAL --> EXECUTING: approve
  AWAITING_APPROVAL --> ESCALATED: reject, escalate or timeout
  EXECUTING --> VERIFYING
  VERIFYING --> RESOLVED: indicator recovered
  VERIFYING --> ESCALATED: remediation failed again
  RESOLVED --> [*]
```

Closure is refused (`409 VERIFICATION_REQUIRED`) until the indicator has recovered. A second failed remediation escalates with the evidence bundle; it never loops.

### Approval sequence

```mermaid
sequenceDiagram
  participant Op as Operator
  participant API
  participant Guards as Safety chain
  participant Store as PostgreSQL
  participant Wk as Worker
  Op->>API: POST /incidents/{id}/approvals (role + rationale)
  API->>Guards: re-run chain on exact args (hash)
  Guards-->>API: PASS / REQUIRE_APPROVAL / REFUSE
  API->>Store: append event + outbox row
  Wk->>Store: claim outbox row
  Wk->>Wk: execute action, hold, verify indicator
  Wk->>Store: append verified / failed event
  Op->>API: POST /incidents/{id}/closure
```

### Safety chain (code, not prompt)

Guards run in the order in `config/safety_chain.yaml` and stop at the first refusal: human recency, emergency change, self-heal ownership, sync window, idempotency, blast radius, autonomy level, approval (kill switch and fail-closed run before the chain). The kill switch drops every incident to L0 within one agent step.

### Ports and adapters

| Port | Adapters | Default |
|---|---|---|
| metrics / logs / traces | `fixture`, `prometheus` / `loki` / `tempo` | fixture |
| changes | `fixture`, `git_local` | fixture |
| reasoning | `llm`, `rules`, `fault` | llm |
| remediation | `simulated`, `git_pr` | simulated |
| notification | `log`, `webhook_local` | log |
| audit_store | `postgres`, `sqlite_test` | postgres |
| clock | `fixture`, `system` | fixture |

Swap one from S10 or `PUT /adapters`; it is recorded as an `adapter_swapped` event.

### Patterns

| Pattern | Where |
|---|---|
| Hexagonal ports and adapters | `backend/core/ports/`, `backend/adapters/`, `backend/wiring.py` |
| Event sourcing + transactional outbox | `backend/core/events.py`, `backend/core/lifecycle.py`, `backend/adapters/store/`, `backend/migrations/001_init.sql` |
| Saga with compensating steps | `backend/core/saga/`, `backend/adapters/remediation/` |
| Guardrails outside the model | `backend/core/plan/`, `backend/core/safety/`, `config/safety_chain.yaml` |
| SLI from raw series | `backend/core/collect/`, `backend/core/observe/`, `config/slo.yaml` |
| Resilience (circuit breaker, bulkhead, retry budget) | `backend/adapters/resilience.py` |
| Projections rebuilt from events | `backend/core/projections.py` |

Full design write-up: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). C4 context and container diagrams: [`docs/c4/context.md`](docs/c4/context.md), [`docs/c4/container.md`](docs/c4/container.md). Decisions and rejected alternatives: [`docs/adr/`](docs/adr/).

## Repository layout

| Path | Contents |
|---|---|
| `backend/` | FastAPI app (`api/`), worker, `core/` domain, `adapters/`, migrations, tests |
| `frontend/` | Next.js console, Playwright e2e (`frontend/e2e/`) |
| `config/` | YAML thresholds, ladder, safety chain, adapters |
| `infra/` | Compose file, Dockerfiles, nginx, Grafana, fault scripts (`infra/faults/`) |
| `scripts/` | `run_scenarios.py`, `demo_reset.py`, `reseed_and_rename.py`, `chaos.sh` |
| `data/` | Fixtures, seeded reseed roots, run reports |
| `docs/` | ADRs, C4, evidence, audit, research notes |
| `hackathon-materials/` | Organiser pack: statement, fixtures, acceptance cases |

## Testing and verification

```bash
make check      # ruff, pytest, import-linter, eslint, tsc, fixture and case checks
make e2e        # Playwright (set E2E_FULL=1 for the live-stack specs)
uv --directory backend run python ../scripts/run_scenarios.py --all   # 36 scenario rows against the live stack
```

[`docs/AUDIT.md`](docs/AUDIT.md) lists every edge case (E1–E30) and step test (HP, BD, CH, GR) with live evidence. [`docs/EVIDENCE.md`](docs/EVIDENCE.md) labels each claim implemented, simulated, measured or proposed.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `make: command not found` | Use the `docker compose` commands in Quick start |
| UI change not showing | `web` is a built image: rebuild with `docker compose ... up -d --build web`, then hard-refresh |
| Approve says `VALIDATION_FAILED` | The rationale box is mandatory for approve, reject and escalate |
| Buttons disabled with "requires platform-engineer" | Switch role in the top bar |
| LLM calls fail | Check `GROQ_API_KEY` and that Ollama is reachable at `OLLAMA_HOST`; the system falls back to rules and still works |
| `POST /faults/*` forbidden | Set `DUIPATA_DEMO=1`; only `llm_outage` works inside containers, run the others from `infra/faults/` on the host |
| Port 3001 refuses | Another process holds it; stop it or change the web port mapping |

Never commit `.env`; it holds `GROQ_API_KEY`. `.env.example` has placeholders only.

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
- `PUT /adapters` changes only the API instance that handled it; `config/` is baked into the image, not shared.
- Fault scripts other than `llm_outage` need the host (the API image has no docker or `infra/`).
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
