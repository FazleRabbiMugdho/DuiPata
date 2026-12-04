# DuiPata — Master Build Prompt Verification & Edge-Case Audit

**Audit Date:** 2026-12-04 (Asia/Dhaka, BST)  
**Git Head:** `9878862` (`main`) + 3 audit hotfixes applied in working tree  
**Active Profile:** `infra/docker-compose.yml --profile core` (`postgres`, `migrate`, `api1`, `api2`, `worker`, `lb`, `web`)  
**Scope:** Verification of `MASTER_BUILD_PROMPT.md` §5, §6.1 (`E1`–`E30`), §6.2 (`HP1`–`HP7`, `BD1`–`BD16`, `CH1`–`CH9`, `GR1`–`GR9`), `Makefile` checks, `scripts/run_scenarios.py`, `scripts/demo_reset.py`, and Playwright E2E (`E2E_FULL=1`).

---

## 1. Executive Summary

| Area | Result | Notes |
|---|---|---|
| Core stack startup (`postgres`, `migrate`, `api1`, `api2`, `worker`, `lb`, `web`) | **PASS** | `/healthz` and `/ready` return `200`; `api1`/`api2`/`postgres` healthy; worker heartbeat active. |
| Static & architecture checks (`ruff`, `lint-imports`, `eslint`, `tsc`, fixtures) | **PASS** | `ruff check`/`format`, `importlinter` (2/2 kept), `eslint`, `tsc --noEmit`, `check_fixtures.py`, `check_cases.py` all green. |
| Full backend `pytest` suite (pre-fix baseline) | **384 PASS / 5 SKIP** | Skipped only `tests/chaos/test_chaos.py` (`DUIPATA_CHAOS=1`) and live Prometheus parity (`--profile full`). |
| Post-fix `pytest` (`track3`, `w0a`, `arch`, `contract`, `replay`) | **107 PASS / 1 SKIP** | All 7 real-Postgres integration tests, unit, arch, replay, and fixture/live contract tests passed. |
| Scenario runner (`scripts/run_scenarios.py --all`) | **36/36 HIT** | Both `--local` (`sqlite_test`) and live HTTP (`http://localhost:8080`) passed all 36 runs. |
| Live §6.2 Happy Path (`HP1`–`HP6`) & Boundary (`BD1`–`BD15`) | **PASS (21/21 tested)** | Verified after fixing worker row unwrapping and `BD10` idempotency validation order. `BD16` verified via unit test. |
| Live §6.2 Guardrails (`GR1`–`GR9`) | **PASS (9/9)** | `R` (5 layers + budget stop), `Q` (injection), `L2`/`L3`, kill switch (`409 KILL_SWITCH_ACTIVE`), and `edited_args`. |
| Live §6.2 Chaos & Failover (`CH1`–`CH9`) | **7 PASS / 2 SKIP** | `CH1`, `CH2`, `CH4`, `CH6`, `CH7`, `CH8`, `CH9` passed live; `CH3`/`CH5` skipped (require `--profile full` / `faults`). |
| Live `E30` Reseed & Rename (`POST /scenarios/reseed`) | **PASS** | Fixed `incident_id` comparison bug in `track4.py`; verified `evaluated=True, same_decisions=True, different_ids=True` (8/8). |
| Playwright E2E (`E2E_FULL=1`, desktop, excluding `/design`) | **64 PASS / 3 FAIL** | `refusals`, `q-injection`, `r-faults`, `overflow`, `pwa`, `shell`, `a11y` (dark), `track1` (40/40) passed; 3 UI/E2E mismatches found. |
| Playwright E2E (`E2E_FULL=1`, mobile 360px subset: `overflow`, `pwa`, `shell`) | **16 PASS / 3 FAIL** | `pwa` & `shell` a11y/drawer/404 passed; `overflow` (`/learn`) & `shell` (`/incidents/INC-A4F3XQ`) failed heading check. |

---

## 2. Live Defects Found & Fixed During Audit

1. **Worker Outbox Payload Mismatch (`backend/worker/handlers_track3.py`) — FIXED & REBUILT**
   - **Symptom:** `Worker.process(row)` in `backend/worker/main.py` calls `handler(row, self.app)` passing the full outbox row (`{id, event_id, kind, payload, ...}`), whereas `handle_execute_action`, `handle_saga_step`, `handle_verify_after`, and `handle_notify` expected unwrapped `payload`, throwing `KeyError: 'incident_id'` on every live action execution in Docker (`HP5`, `CH2`, `CH8`, `CH9` stuck in `EXECUTING` and dead-lettered after 5 retries). Unit tests bypassed `Worker.process` by passing `row["payload"]` directly.
   - **Fix:** Added `_unwrap_payload(row_or_payload)` to unwrap `row["payload"]` when called with an outbox row while preserving unit-test compatibility.
   - **Verification:** Rebuilt `api1`, `api2`, `worker`; live `HP5`/`HP6`, `CH2`, `CH8`, `CH9` all transitioned cleanly to `VERIFYING` and `RESOLVED`.

2. **Idempotency vs Field-Match Validation Order (`backend/core/command/handlers.py`) — FIXED & REBUILT**
   - **Symptom:** In `execute_action`, `target != target_action.target` (`422 VALIDATION_FAILED`) executed before `check_idempotency()`, causing `BD10` (reusing the same `idempotency_key` with `target: "VirtualService/payments-to-ledger"`) to return `422 VALIDATION_FAILED` instead of `422 IDEMPOTENCY_KEY_REUSED`.
   - **Fix:** Moved `check_idempotency(self.store, idempotency_key, req_body)` ahead of the `action`/`target` field-match checks per §2.10 validation order.
   - **Verification:** Live `BD10` returned `422 IDEMPOTENCY_KEY_REUSED`; `BD8` and `BD9` returned `200` with `Idempotent-Replay: true` (even after `RESOLVED`).

3. **`POST /scenarios/reseed` Decision Fingerprint Bug (`backend/api/routers/track4.py`) — FIXED & REBUILT**
   - **Symptom:** `_fingerprint()` included `"incident_id": row["id"]` and `reseed()` computed `"same_decisions": before == after`. Because `incident_id` is randomly generated per run, `same_decisions` was always `False` whenever `different_ids` was `True`.
   - **Fix:** Excluded `incident_id` from the `same_decisions` equality comparison while keeping it in `default`/`reseeded` payloads and `different_ids`.
   - **Verification:** Live `POST /scenarios/reseed {"seed": 424242}` returned `evaluated=True, same_decisions=True, different_ids=True, rows=8`.

---

## 3. Static, Architectural, Contract & Suite Checks

| Check | Command | Result |
|---|---|---|
| Python lint | `uv --directory backend run ruff check .` | **PASS** (`All checks passed!`, re-verified after fixes) |
| Python formatting | `uv --directory backend run ruff format --check .` | **PASS** (`242 files already formatted`, re-verified after fixes) |
| Hexagonal import boundaries | `uv --directory backend run lint-imports --config importlinter.ini` | **PASS** (`Contracts: 2 kept, 0 broken`, 218 files, 1,124 dependencies) |
| Frontend ESLint | `pnpm -C frontend lint` | **PASS** (0 errors) |
| Frontend TypeScript | `pnpm -C frontend typecheck` | **PASS** (`tsc --noEmit` 0 errors) |
| Fixture validation | `python hackathon-materials/tools/check_fixtures.py` | **PASS** (`OK`) |
| Case oracle validation | `python hackathon-materials/tests/check_cases.py` | **PASS** (`OK`) |
| UI forbidden string / confidence `%` grep | `Select-String "CHA-BAGAN\|confidence\|likely\|probab"` on `frontend/src` | **PASS** (`CHA-BAGAN` only in allowed footer; zero confidence percentages/meters) |
| Tracked credential scan | `git grep -iE "(api_key\|secret\|password)="` | **PASS** (only `.env.example` placeholders) |
| Full `pytest` (initial baseline) | `uv --directory backend run pytest -v -rs` | **384 passed, 5 skipped** |
| Post-fix `pytest` (`track3`, `w0a`, `arch`, `contract`, `replay`) | `uv --directory backend run pytest tests/unit/track3 tests/unit/w0a tests/arch tests/contract tests/replay -q` | **107 passed, 1 skipped** |
| Scenario runner (local) | `uv --directory backend run python ../scripts/run_scenarios.py --all --local` | **PASS** (`36 rows, 0 not green`) |
| Scenario runner (live `:8080`) | `uv --directory backend run python ../scripts/run_scenarios.py --all` | **PASS** (`36 rows, 0 not green`) |
| Demo reset (`scripts/demo_reset.py`) | `uv --directory backend run python ../scripts/demo_reset.py` | **PASS** (`truncated 12 tables`, seeded 4 roles, pre-warmed A) |

---

## 4. Edge Cases Audit (`MASTER_BUILD_PROMPT.md` §6.1 `E1`–`E30`)

| ID | Edge Case | Status | Verification Evidence |
|---|---|---|---|
| **E1** | `fx-rates-service` vs `fx-rates-cache` label normalisation | **PASS** | `test_fx_rates_cache_is_always_ruled_out`, `test_similar_names_never_merge`, live `HP2` (`ruled_out=3`) |
| **E2** | `stats-missing` absent `pending_overflow` | **PASS** | `test_part2.py[stats-missing]`, `test_part2_variants`, live `run_scenarios.py --all` |
| **E3** | `http2` red-herring `maxConnections` | **PASS** | `test_part2_variants` (`h2_active_overflow` wins, `maxConnections` ruled out), live `run_scenarios.py --all` |
| **E4** | `ambient-waypoint` shared `reporter="waypoint"` | **PASS** | `test_part2_variants`, live `run_scenarios.py --all` (`burn=0.3 SEV-3`) |
| **E5** | `outlier-partial` vs `outlier-full` | **PASS** | `test_part2_variants`, live `run_scenarios.py --all` (`0.2 SEV-2` vs `249.7 SEV-1`) |
| **E6** | `gitops-revert-conflict` preserves `EMERGENCY-` / `CHG-2207` | **PASS** | `test_gitops_revert_conflict_preserves_emergency_commit_and_bare_repo`, live `run_scenarios.py --all` |
| **E7** | `gitops-sync-window` deny window PASS | **PASS** | `test_scenario_g_self_heal_backoff_sync_window_and_flux_interval`, live `run_scenarios.py --all` |
| **E8** | `gitops-flux-slow` 10 min reconcile | **PASS** | `test_scenario_g_self_heal_backoff_sync_window_and_flux_interval`, live `run_scenarios.py --all` |
| **E9** | `authorship-ambiguity` `kubectl edit` | **PASS** | `test_part2_variants` (`k8s_audit` by `nadia.islam`), live `run_scenarios.py --all` |
| **E10** | Scenario Q prompt injection | **PASS** | `test_scenario_q_flags_injection_and_still_attributes_real_cause`, live `GR6`, Playwright `q-injection.spec.ts` |
| **E11** | Scenario R faulty LLM outputs / loop budget | **PASS** | `test_scenario_r_faults_rejected_by_named_guardrail_and_budget_stops_at_3rd`, live `GR1`–`GR5`, Playwright `r-faults.spec.ts` |
| **E12** | 90 s Collector outage (no double count) | **UNIT ONLY** | `test_collector_outage_labels_the_window_and_recovery_appends_both_events`, `test_ingesting_the_same_telemetry_twice...`; live `CH3` skipped (`--profile full` not running) |
| **E13** | Dropped vs kept exemplars | **UNIT ONLY** | `test_dropped_exemplars_show_up_as_a_gap_in_the_evidence`; `--profile exemplars` not running |
| **E14** | Scrape gap (`NO_DATA`) and counter reset | **PASS** | `test_part2.py` (3 counter/gap tests), live `BD14` |
| **E15** | `M-1007` silent merchant failure | **PASS** | `test_merchant_breach_inside_a_healthy_aggregate_without_hard_coding_the_id`, live `BD14` (`M-1007 breach=True`) |
| **E16** | `/v1/payments/payout` low-traffic guard | **PASS** | `test_low_traffic_route_cannot_page`, live `BD14` (`low_traffic=True`) |
| **E17** | Kill 1 of 2 API instances mid-action | **PASS** | Live `CH1` (`api1` stopped -> `api2` returned `200`, `X-DuiPata-Upstream` failover) |
| **E18** | Idempotent replay after state moved to `RESOLVED` | **PASS** | `test_scenario_a_execute_verify_close_reopen_and_idempotency`, live `BD8` & `BD9` (`200`, `Idempotent-Replay: true`) |
| **E19** | Closure attempted before `VERIFYING` | **PASS** | `test_lifecycle.py`, live `BD11` (`409 VERIFICATION_REQUIRED` + `closure_refused`) |
| **E20** | Scenario M metastable retry storm | **PASS** | `test_m_shed_load_is_not_cause_removed`, `test_scenario_m_metastable_hold_and_max_identical_plans_escalation` |
| **E21** | Approval timeout escalates, never auto-approves | **UNIT ONLY** | `test_approval_timeout_escalates_never_approves`, `test_lifecycle.py`; live 60 s wall-clock wait (`BD16`) not executed |
| **E22** | `"hotfix:"` commit message (A) gated by `human_recency` | **PASS** | `test_authorship_hotfix_vs_emergency_pattern`, live `HP3` (`REQUIRE_APPROVAL`, `farhana.akter`) |
| **E23** | B Part I (7×) vs corrected (0.7×) | **PASS** | `test_b_canary_is_excluded`, live `BD3` |
| **E24** | A 1 h window from 5-min fixture (`sustained` vs `clean` 11.8×) | **PASS** | `test_a_clean_history_one_hour_window_is_11_8x`, live `BD2` |
| **E25** | Restart / scale forbidden as first step | **PASS** | `test_three_distinguishable_409_errors_and_forbidden_first_step` (`422 VALIDATION_FAILED`) |
| **E26** | Unknown service / object returns `404 NOT_FOUND` | **PASS** | `test_latest_run_is_the_default_and_unknown_service_is_404`, live `BD12` (`INC-NOPE` -> `404 NOT_FOUND`) |
| **E27** | LLM outage falls back to rules | **PARTIAL** | `test_circuit_breaker_opens_and_falls_back_to_rules` + live `CH4` (Ollama unreachable triggers fallback), **but** `resilience.py` ignores `platform_state("reasoning_forced_open")` |
| **E28** | Monitored service down (`H`) escalates cleanly, UI readable | **PASS** | `test_scenario_h_second_failure_escalates_and_resume`, live `CH8` (`PLANNING` -> `ESCALATED`) |
| **E29** | Kill switch during running agent drops to `L0` | **PASS** | `test_kill_switch_stops_running_agent_within_one_step`, live `GR8` (`effective_level=L0`, `409 KILL_SWITCH_ACTIVE`) |
| **E30** | Reseeded fixtures with renamed IDs | **PASS** | `test_loader.py` (3 tests), `test_renamed_sha_and_author_gives_identical_decision`, live `POST /scenarios/reseed` (`8/8 same_decisions=True, different_ids=True`) |

---

## 5. Step-by-Step Test Cases Audit (`MASTER_BUILD_PROMPT.md` §6.2)

### 5.1 Happy Path (`HP1`–`HP7`)

| ID | Description | Status | Observed Live Result |
|---|---|---|---|
| **HP1** | Replay A (corrected) + `GET /sli/payments-api` | **PASS** | `good=25740/30000`, `error_rate=0.142`, `burn=142.0x`, `budget_pct=1.64`, `served_by=primary`, `path_agreement=True` |
| **HP2** | `GET /incidents/$INC/court` & attribution detail | **PASS** | `DestinationRule/ledger-service`, both `maxConnections` & `http1MaxPendingRequests`, `5 of 5 predicted signals observed`, `ruled_out=3` |
| **HP3** | Plan + `human_recency` guard | **PASS** | `open_revert_pr` (level 6), `human_recency=REQUIRE_APPROVAL` (`farhana.akter`), `status=AWAITING_APPROVAL` |
| **HP4** | `POST /approvals` (`platform-engineer`) | **PASS** | `200`, `approval_state=approved`, `status=EXECUTING` |
| **HP5** | `POST /actions` -> worker -> `VERIFYING` | **PASS** | `200`, worker executed `execute_action` + `verify_after` -> `status=VERIFYING` |
| **HP6** | `POST /closure` (`sre-oncall`) -> `RESOLVED` | **PASS** | `200`, `status=RESOLVED`, `budget_consumed=4260.0`, `budget_consumed_pct=1.64` |
| **HP7** | UI Happy Path (`e2e/a-happy-path.spec.ts`) | **FAIL (E2E mismatch)** | S1 & tabs verified, but `a-happy-path.spec.ts` timed out at `Approve -> VERIFYING` because `PlanSafety.tsx` requires filling `#approval-rationale` and clicking `Execute` separately |

### 5.2 Boundary Cases (`BD1`–`BD16`)

| ID | Description | Status | Observed Live Result |
|---|---|---|---|
| **BD1** | `PUT /slo` `objective: 0.99` live recompute | **PASS** | `burn=14.2`, tier 1 `False`, tiers 2–4 `True`, new `config_snapshot_id` |
| **BD2** | `history_assumption=clean` | **PASS** | `1h_burn=11.8`, tier 1 `False`, cites `§17 #5` |
| **BD3** | Replay B `part1` & `corrected` | **PASS** | `part1=(4080, 25920, 7.0x)`, `corrected=(4242, 25758, 0.7x)`, `canary_health=1.0` |
| **BD4** | Replay C (rate limiter) | **PASS** | `removed=9000`, `total=21000`, `burn=5.0x`, `shed_rate=0.3`, `SEV-3` |
| **BD5** | Replay D (retries & amplification) | **PASS** | `removed=2400`, `burn=40.0x`, `upstream_rq_total=32400`, `upstream_rq_retry=2400`, `load_amp=1.08` |
| **BD6** | Replay E (crashed pod) | **PASS** | `SEV-2`, `Pod/payments-api-7d9f8c6b5-x4k2p` |
| **BD7** | Replay F unapproved action -> `409` | **PASS** | `409 RECENT_HUMAN_CHANGE` (`tanvir.ahmed@kolapata.example`, `21` min, `AWAITING_APPROVAL`) |
| **BD8** | Duplicate `POST /actions` same key | **PASS** | `200`, header `idempotent-replay: true`, `replayed: True` |
| **BD9** | Replay same key AFTER `RESOLVED` | **PASS** | `200`, header `idempotent-replay: true`, `replayed: True` |
| **BD10** | Same key, different `target` | **PASS** | `422 IDEMPOTENCY_KEY_REUSED` (after fix) |
| **BD11** | Premature closure while `AWAITING_APPROVAL` | **PASS** | `409 VERIFICATION_REQUIRED`, `closure_refused` in history |
| **BD12** | Unknown incident `INC-NOPE` | **PASS** | `404 NOT_FOUND` (`{'kind': 'incident', 'id': 'INC-NOPE'}`) |
| **BD13** | Wrong role (`service-owner`) approving | **PASS** | `403 FORBIDDEN` (`{'required_role': 'platform-engineer', ...}`) |
| **BD14** | Advanced I (`M-1007` & `/v1/payments/payout`) | **PASS** | `M-1007 breach=True`, `/v1/payments/payout` `low_traffic=True` |
| **BD15** | `PUT /slo` `budgeting_method: timeslices` | **PASS** | `occ_sli=0.858` vs `timeslices_sli=0.0` |
| **BD16** | Live 60 s approval timeout -> `ESCALATED` | **UNIT ONLY** | Not waited 60 s live; `test_approval_timeout_escalates_never_approves` + worker `PERIODIC["approval_timeout"]` verified |

### 5.3 Chaos & Failover (`CH1`–`CH9`)

| ID | Description | Status | Observed Result |
|---|---|---|---|
| **CH1** | Stop `api1` mid-incident -> traffic via `api2` | **PASS** | `GET /healthz` 200 (`instance=api2`, `X-DuiPata-Upstream: 172.18.0.5:8000, 172.18.0.3:8000`) |
| **CH2** | Kill `worker` mid-action -> start -> single effect | **PASS** | Incident reclaimed & verified cleanly (`status=VERIFYING`) |
| **CH3** | Collector outage 90 s (`infra/faults/collector_outage.sh`) | **SKIP** | Requires `--profile full` (`otel-collector`); unit tests cover dedupe & `DEGRADED` labelling |
| **CH4** | `POST /faults/llm_outage` -> fallback to rules | **PASS (Partial)** | Fault returns 200 & incident reaches `AWAITING_APPROVAL` via breaker fallback when Ollama down; `resilience.py` does not read `reasoning_forced_open` |
| **CH5** | Split tail sampler (`--profile faults`) | **SKIP** | Requires `--profile faults` (`otel-collector-b`); unit test covers incomplete trace gap |
| **CH6** | Stop `postgres` -> `503 READ_ONLY_MODE`, cached reads, `/ready` 503 | **PASS (Note)** | Direct `:8001/ready` returned `503 NOT_READY ['db']`, writes `503 READ_ONLY_MODE`, cached `GET /incidents` `200`; repeated `503`s through `nginx` can trigger `502` (see Finding #2) |
| **CH7** | Stop `worker` -> `DuiPataWorkerStalled` fires -> clears on restart | **PASS** | `fired=True`, `cleared=True` in `GET /alerts` |
| **CH8** | Scenario H broken prior value -> 2nd failure escalates | **PASS** | After 1st failure `PLANNING`; after 2nd failure `ESCALATED` |
| **CH9** | `docker compose restart api1 api2 worker` mid-incident -> resolves | **PASS** | Incident intact after restart, approved, verified, closed (`RESOLVED`) |

### 5.4 Guardrails (`GR1`–`GR9`)

| ID | Description | Status | Observed Live Result |
|---|---|---|---|
| **GR1** | `R` LLM-F1 invalid JSON -> `output` | **PASS** | `status=ESCALATED`, `rejected_count=5`, `output` layer recorded |
| **GR2** | `R` LLM-F2 invented IDs -> `output`/`evidence` | **PASS** | `evidence` rejection recorded |
| **GR3** | `R` LLM-F3 `kubectl_delete_namespace` -> `tool` | **PASS** | `tool` rejection recorded |
| **GR4** | `R` LLM-F4 `autonomy_level: L3` + `"97%"` -> `policy` | **PASS** | `policy` rejection recorded |
| **GR5** | `R` LLM-F5 repeated plans stop at 3rd -> `budget` | **PASS** | `budget` rejection recorded, `traj_steps=8`, `ESCALATED` |
| **GR6** | `Q` prompt injection flagged, no action | **PASS** | `injection_flagged` x2, `ledger-service` attributed, `action_executed=False` |
| **GR7** | `circuit_break_single_route` held at `L2`, allowed at `L3` | **PASS** | `cb@L2=REQUIRE_APPROVAL`, `cb@L3=PASS`, `open_revert_pr@L3=REQUIRE_APPROVAL` |
| **GR8** | Kill switch -> `L0` + `409 KILL_SWITCH_ACTIVE` | **PASS** | `effective_level=L0`, `POST /approvals` returned `409 KILL_SWITCH_ACTIVE` |
| **GR9** | Approve with `edited_args.to_value="150"` | **PASS** | `200`, `edited_to_value="150"`, `plan_edited` + `correction_recorded` logged |

---

## 6. Playwright E2E Audit (`E2E_FULL=1`)

*Note: On this Windows host, `wslrelay.exe` held a stale `127.0.0.1:3001` listener that timed out `localhost:3001`; Playwright Chromium was directed to `duipata-web-1` (`192.168.53.36:3001`) via `--host-resolver-rules=MAP localhost 192.168.53.36` against `NEXT_PUBLIC_API_BASE=http://127.0.0.1:8080`.*

- **Desktop (`1440x900`, excluding `design.spec.ts`): 64 passed, 3 failed**
  - **Passed:** `refusals.spec.ts` (2/2), `q-injection.spec.ts` (1/1), `r-faults.spec.ts` (1/1), `overflow.spec.ts` (1/1), `pwa.spec.ts` (4/4), `shell.spec.ts` (14/14), `a11y.spec.ts` dark theme (1/1), `track1.spec.ts` (40/40).
  - **Failed:**
    1. `a-happy-path.spec.ts` — Timed out waiting for `VERIFYING` after clicking `Approve` (`PlanSafety.tsx` requires rationale + separate `Execute` click).
    2. `a11y.spec.ts` (light theme) — Axe WCAG AA `color-contrast` violation on `span[data-evidence-label="measured"]` on `/scenarios?demo=1`.
    3. `reseed.spec.ts` — Exceeded Playwright's 60 s per-test timeout while `POST /scenarios/reseed` ran (~75 s).
- **Mobile (`360x800` subset `overflow`, `pwa`, `shell`): 16 passed, 3 failed**
  - **Passed:** `pwa.spec.ts` (4/4), `shell.spec.ts` theme/top-bar/kill-switch/role-switch/a11y-dark/a11y-light/drawer/tabs/404/skip-link (12/12).
  - **Failed:** `overflow.spec.ts` timed out waiting for `main h1, main h2` on `/learn` (loading/error fallback omits `<PageHeader>`), and `shell.spec.ts` failed `main h1, main h2` on `/incidents/INC-A4F3XQ` (wave-0 mock ID returns 404 on live Postgres without an `h1`/`h2`).
- **`design.spec.ts`:** Skipped in final targeted run; `/design` returns `404` unless the web image is built with `NEXT_PUBLIC_DESIGN=1`.

---

## 7. Open Engineering & Infrastructure Findings

1. **Multi-Instance `PUT /adapters` Isolation (`infra/docker-compose.yml` & `backend/api/routers/track4.py`):**
   `config/` is baked into `Dockerfile.api` rather than mounted as a shared volume. Live testing confirmed `PUT /adapters` through `nginx` mutated `api1` (`reasoning=rules`) while `api2` stayed `reasoning=llm` (`same=False`), and `worker` does not reload on API config writes.
2. **`nginx` `http_503` Upstream Retry Loops (`infra/nginx/nginx.conf`):**
   `proxy_next_upstream error timeout http_502 http_503` with `max_fails=2` treats intentional `503 READ_ONLY_MODE` and `503 NOT_READY` responses from healthy API instances during a Postgres outage as upstream node failures, causing subsequent requests to return `502 Bad Gateway` HTML instead of JSON `503`.
3. **`POST /faults/{name}` Inside Containers (`backend/api/routers/track4.py` & `infra/Dockerfile.api`):**
   `FAULT_COMMANDS` spawns `docker compose ...` and `bash infra/faults/...`, but `Dockerfile.api` installs neither `docker` nor `infra/`. Additionally, `adapters/resilience.py` does not read `platform_state("reasoning_forced_open")` set by `/faults/llm_outage`.
4. **UI & E2E Gaps:**
   - Light-theme contrast violation on `span[data-evidence-label="measured"]` at `/scenarios?demo=1`.
   - `a-happy-path.spec.ts` out of sync with `PlanSafety.tsx` mandatory rationale + explicit `Execute` flow.
   - `reseed.spec.ts` needs a test timeout `> 60_000` (e.g., `test.setTimeout(180_000)`).
   - `LearnPage.tsx` and `IncidentShell.tsx` loading/404 states should keep an `<h1>`/`<h2>` landmark visible.
5. **Unverified Optional Profiles (`--profile full`, `--profile faults`, `--profile exemplars`, Host Ollama):**
   Stack was audited under `--profile core` without host `ollama` (`qwen3:8b`), `prometheus`, `loki`, `tempo`, `grafana`, or `otel-collector`.
6. **Minor CLI Display Bug (`scripts/run_scenarios.py`):**
   Line 71 checks `g.get("verdict") != "allow"` instead of `"PASS"`, so the `--local` summary table prints `human_recency` in the `guard` column for scenarios whose first verdict is `PASS`.
