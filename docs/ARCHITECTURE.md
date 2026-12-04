# DuiPata architecture and how it works

DuiPata is an incident commander for a service mesh. It watches telemetry, finds the one broken object and field, proposes the smallest safe fix, and waits for a named human where policy says so. This document explains the design. For setup see the [README](../README.md); for test evidence see [AUDIT.md](AUDIT.md) and [EVIDENCE.md](EVIDENCE.md).

## 1. The problem and the idea

At 02:01 a config change takes `payments-api` to a 14.2% error rate. Every pod looks healthy, so the on-call engineer restarts the wrong service for twenty minutes. The cause is one field in one mesh object.

Three rules shape the design:

1. **The model proposes, code guards, a human decides.** No model output becomes an action without passing code checks.
2. **Evidence or silence.** Every claim links to a metric, log line, span or commit. If the evidence is not there, the system abstains and asks for review.
3. **Fail closed.** When something is wrong (kill switch, store down, guard error), the system stops acting and stays readable.

## 2. System context

```mermaid
flowchart LR
  OP[Operator: SRE, platform engineer, service owner, manager] --> DP[DuiPata]
  DP --> TEL[Telemetry: Prometheus, Loki, Tempo, fixtures]
  DP --> GIT[Config repos: Git, Flux/Argo]
  DP --> LLM[Reasoning: Groq, Ollama]
  DP --> MESH[Service mesh: simulated by default]
```

## 3. Containers

```mermaid
flowchart TB
  B[Browser] --> WEB[web: Next.js console, port 3001]
  WEB --> LB[nginx load balancer, port 8080]
  LB --> A1[api1: FastAPI]
  LB --> A2[api2: FastAPI]
  A1 & A2 --> PG[(PostgreSQL)]
  W[worker] --> PG
  W --> EXT[telemetry, git, LLM, notifications]
  A1 & A2 --> EXT
  OT[OTel Collector] --> PROM[Prometheus / Loki / Tempo]
  PROM --> EXT
```

| Container | Job |
|---|---|
| `web` | Operator console: command center, SLI, attribution court, plan and safety, history, scenarios, adapters |
| `lb` (nginx) | Spreads requests over two API instances. Retries on connection errors and 502; passes a deliberate 503 through as JSON |
| `api1`, `api2` | FastAPI. Validates, enforces roles, appends events. Stateless |
| `worker` | Drains the outbox: executes actions, holds and verifies, sends notifications, fires approval timeouts, raises its own alerts |
| `postgres` | One source of truth: events, outbox, projections, idempotency ledger, platform state |
| `otel-collector`, `prometheus`, `loki`, `tempo`, `grafana` | Optional observability profile |

## 4. Code layers (hexagonal)

```
api/ worker/        driving adapters
      |
     core/          domain logic, no I/O imports
      |
adapters/           telemetry, changes, reasoning, remediation, store, clock, notification
      |
  wiring.py         reads config/adapters.yaml, builds each port
```

`import-linter` fails the build if `core/` imports `adapters/` or the API. That keeps the domain testable and lets adapters swap by config.

### Ports and adapters

| Port | Adapters | Default |
|---|---|---|
| metrics, logs, traces | fixture, Prometheus, Loki, Tempo | fixture |
| changes | fixture, git_local | fixture |
| reasoning | llm, rules, fault | llm |
| remediation | simulated, git_pr | simulated |
| notification | log, webhook_local | log |
| audit_store | postgres, sqlite_test | postgres |
| clock | fixture, system | fixture |

Swapping an adapter is a config write plus reload, recorded as an `adapter_swapped` event.

## 5. The eight-stage chain

```mermaid
flowchart LR
  C[Collect] --> O[Observe] --> R[Correlate] --> A[Attribute] --> D[Decide] --> X[Remediate] --> V[Verify] --> L[Learn]
```

| Stage | Code | What it does |
|---|---|---|
| Collect | `core/collect/` | Loads telemetry, dedupes spans and logs, pins the clock |
| Observe | `core/observe/` | Scores the SLI from raw request rows. Exclusions (canary, mesh-local rate limit, retried attempts) come from `config/slo.yaml`, so changing one re-scores the same rows |
| Correlate | `core/correlate/` | Joins metrics, logs, traces and changes for the same window. Normalises service names so `fx-rates-cache` is never confused with `fx-rates-service`. Reports gaps instead of guessing |
| Attribute | `core/attribute/` | Ranks hypotheses against mechanisms in `config/mechanisms.yaml`, rules out the innocent, names the object and field, or abstains |
| Decide | `core/decide/` | Computes severity, blast radius and retry amplification |
| Remediate | `core/plan/`, `core/saga/` | Picks the least invasive action from `config/ladder.yaml`, runs the safety chain, then executes as a saga with compensation |
| Verify | `core/verify/` | Resolves only when the cause is removed and the indicator recovers after a hold |
| Learn | `core/learn/` | Records corrections, reuses them as pattern rules, writes the post-incident review and budget update |

## 6. Where AI is used and where it stops

```mermaid
flowchart LR
  E[Evidence bundle] --> M[Model proposes attribution or plan]
  M --> G1[1 Schema valid?]
  G1 --> G2[2 Evidence IDs exist?]
  G2 --> G3[3 Action allowed by policy?]
  G3 --> G4[4 Safety chain]
  G4 --> G5[5 Budget left?]
  G5 --> H[Human review or auto-allowed by autonomy level]
  M -. any failure .-> RU[Rules engine fallback, recorded as such]
```

- **Provider chain:** Groq `llama-3.3-70b-versatile`, then local Ollama (default `qwen3:8b`), then the deterministic rules engine. A circuit breaker (2 failures in 60 s opens it for 120 s) moves traffic down the chain.
- **Where the model earns its place:** mapping log lines to mesh failure modes, reading a config diff for intent, correlating a trace to the owning service, and writing the operator narrative with stated uncertainty.
- **Guardrails are code.** Prompt text is not a guardrail. Each rejection names its layer (`schema`, `evidence`, `tool`, `policy`, `budget`). Prompt-injection phrases in untrusted logs are flagged and ignored.
- **Action ladder:** least to most invasive: retry, refresh, circuit break one route, fall back, shed load, open a revert PR or field-level change, roll back, quarantine, escalate. Restart and scale are forbidden as a first step.

## 7. Safety chain

Guards run in the order in `config/safety_chain.yaml` and stop at the first refusal.

| Order | Guard | Purpose |
|---|---|---|
| pre-gate | `fail_closed`, `kill_switch` | Stop all writes if the platform is unsure or the switch is on |
| 1 | `human_recency` | Never auto-revert a change a human made minutes ago |
| 2 | `emergency` | Respect emergency-change markers such as `EMERGENCY-` |
| 3 | `self_heal_ownership` | Never fight a self-healing controller |
| 4 | `sync_window` | Respect GitOps deny windows |
| 5 | `idempotency` | Same key and same request replays; same key and different request is `422 IDEMPOTENCY_KEY_REUSED` |
| 6 | `blast_radius` | At most one service affected |
| 7 | `autonomy_level` | L0 to L3 decide what may run without a human |
| 8 | `approval` | Names the approver role and a timeout. Timeout escalates, never approves |

Adding a guard is one file in `core/safety/guards/` plus one line in the config.

## 8. Incident lifecycle

```mermaid
stateDiagram-v2
  [*] --> DETECTED
  DETECTED --> ATTRIBUTING
  ATTRIBUTING --> ATTRIBUTED
  ATTRIBUTING --> NEEDS_REVIEW: abstain
  ATTRIBUTED --> PLANNING
  PLANNING --> AWAITING_APPROVAL
  PLANNING --> EXECUTING: auto-allowed
  AWAITING_APPROVAL --> EXECUTING: approve
  AWAITING_APPROVAL --> ESCALATED: reject, escalate, timeout
  EXECUTING --> VERIFYING
  VERIFYING --> RESOLVED: indicator recovered
  VERIFYING --> ESCALATED: second failure
  RESOLVED --> [*]
```

Closing early returns `409 VERIFICATION_REQUIRED`. A second failed remediation escalates with the evidence bundle and does not loop.

## 9. Data and durability

- **Event sourcing.** Every state change is an event in an append-only stream per incident.
- **Transactional outbox.** The event and the work item commit in one transaction. The worker claims outbox rows, so a crash mid-action leaves one effect, not two.
- **Projections** (incident list, plan, history, learning) are rebuilt from events, so views can be recreated at any time.
- **Config snapshots.** `core/config.py` hashes `config/*.yaml` into a snapshot id stored on every incident. A decision can be replayed against the exact thresholds that produced it.
- **Idempotency ledger** stores the key, request hash and response, so replays return the original response with `Idempotent-Replay: true`, even after the incident is resolved.

## 10. Resilience

| Failure | Behaviour |
|---|---|
| One API instance dies | nginx moves traffic to the other |
| Worker dies mid-action | Another worker reclaims the outbox row; one effect |
| LLM unavailable or slow | Breaker opens, falls to Ollama, then rules; recorded |
| PostgreSQL down | `/ready` returns 503, reads come from cache, writes return `503 READ_ONLY_MODE` |
| Monitored service down | Console, status and history stay readable |
| Collector outage | Window is labelled degraded; recovery appends both events without double counting |
| Kill switch | Every incident drops to L0 within one agent step |

## 11. Roles and access

The demo has no real login. The chosen role travels as `X-DuiPata-Role` and `X-DuiPata-Actor`, and the server enforces it.

| Role | May |
|---|---|
| On-call SRE | Replay scenarios, close incidents, confirm pages |
| Platform engineer | Approve plans, swap adapters, edit SLOs |
| Service owner | Confirm or correct attribution |
| Engineering manager | Read burn and budget |

## 12. Worked example: scenario A

1. **Inject.** Replay A. Requests show a 14.2% error rate (burn 142x on the 5 minute window). Pods are healthy.
2. **Observe.** The SLI is scored from raw rows after exclusions. Budget spent for the incident: 1.64%.
3. **Correlate.** Client spans carry the failure and name `ledger-service` as the callee. The similar-named `fx-rates-cache` is ruled out.
4. **Attribute.** The diff on `DestinationRule/ledger-service` lowered `maxConnections` and `http1MaxPendingRequests`. Five of five predicted signals are observed.
5. **Decide.** Best action: `open_revert_pr` (level 6). `human_recency` fires because `farhana.akter` changed it 21 minutes ago, so the result is `REQUIRE_APPROVAL`.
6. **Approve.** A platform engineer reads the exact args, types a rationale and approves. Editing the args re-runs the chain and logs a correction.
7. **Execute and verify.** The worker opens the revert PR (simulated), waits out the hold, and checks that the cause is removed and the indicator recovered.
8. **Close.** An on-call SRE closes the incident. The record shows budget consumption, the full history, and the PIR.

## 13. Demo script (about 3 minutes)

| Time | Show |
|---|---|
| 0:00 | Command center: four answers (what is burning, broken, next, handled) |
| 0:30 | Replay A; open the incident; SLI tab shows 142x |
| 1:00 | Attribution tab: object, field, evidence links, ruled-out services |
| 1:30 | Plan and safety tab: `human_recency` requires approval. Try Approve without a rationale to show the guard |
| 2:00 | Approve with rationale, Execute, watch VERIFYING, then close |
| 2:30 | History tab. Then show one of: kill switch, scenario R (bad model output rejected by layer), or stop `api1` |

## 14. Proof

- 36 scenario rows run live (`scripts/run_scenarios.py --all`): all HIT.
- Backend test suite passes in full. Architecture contracts hold.
- Edge cases E1 to E30 and step tests HP, BD, CH, GR are tabulated in [AUDIT.md](AUDIT.md) with live evidence.
- Every number in the UI carries an evidence label: implemented, simulated, measured or proposed.

## 15. Known limits

- The cluster and Git are simulated by default.
- `PUT /adapters` changes only the API instance that handled it.
- Only the `llm_outage` fault works from inside containers; other fault scripts run from the host.
- One machine and one PostgreSQL: failover is demonstrated, not production HA.
