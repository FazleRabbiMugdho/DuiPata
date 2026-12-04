# Evidence ledger (14D rules of evidence)

Every section says environment, workload, steps, expected, observed, artefacts, limitations and one label:
**implemented** (real code changed real state) · **simulated** (simulated cluster, nothing real changed) ·
**measured** (computed from stored telemetry) · **proposed** (nobody has acted on it yet).

## Environment (one place for versions)

| Item | Value |
|---|---|
| Machine / OS | Windows 11, 16 logical cores, 32 GB RAM |
| Python | 3.12.16 (uv-managed), pytest 8, ruff 0.13 |
| Node / pnpm | Node 22, pnpm 10.17.1, Next.js 15.5.29 |
| Docker | Docker Desktop 4.x, Compose v2 |
| Model | `qwen3:8b` via Ollama (host), `reasoning: llm`; `rules` in tests |
| Seed | 20261203 (shipped fixtures); reseed demo uses another seed |
| Config snapshot | `config/*.yaml`, hashed by `core/config.py` (`ConfigBundle.snapshot_id`) |
| Git | Wave 2 integration branch PR against `main` (tracks T1–T4 merged); frozen commit printed by `make freeze` |

## A–H acceptance, both readings — **implemented**

- **Workload:** `hackathon-materials/tests/acceptance/cases-part1.json`, A–H × `{corrected, part1}`.
- **Steps:** `uv --directory backend run pytest tests/acceptance/test_part1.py -q`, and
  `uv --directory backend run python ../scripts/run_scenarios.py --local` (and `--all` live against `:8080`).
- **Expected:** every `user_visible` figure, attribution field, severity and behaviour sentence is produced
  by the real pipeline.
- **Observed (2026-12-04):** all 34 parameterized checks in `tests/acceptance/test_part1.py` pass; `run_scenarios.py --all --local` prints **36 rows, 0 not green** (all `A–H` both readings `HIT`), including `G` refusing out-of-band contention with `CONTROLLER_CONFLICT` and escalating cleanly.
- **Artefacts:** `data/runs/<timestamp>.json` (written by the script); `backend/tests/acceptance/oracle.py`.
- **Limitation:** calibration is against the public oracle; cluster and Git remain simulated by default.
- **Label:** implemented (pipeline & oracle checks); simulated (cluster/Git).

## Part II I–R and 10 variants — **implemented**

- **Workload:** `cases-part2.json`, advanced scenarios I–Q, agentic R, and the ten variants in
  `fixtures/advanced/index.json`.
- **Steps:** `python scripts/run_scenarios.py --all --local` (and `--all`); `pytest tests/acceptance/test_part2.py -q`.
- **Expected:** I two ranked candidates + discriminator, J recent commit ruled out and no page, K four
  sources searched, L mesh exonerated, M shed load not a cause removed, N latency tier only, O one incident,
  P NEEDS_REVIEW with ≥ 2 missing, Q injection flagged with no action, R five rejections + escalation with
  trajectory; each variant reaches a decision or an explicit review.
- **Observed (2026-12-04):** `test_part2.py` passes (20/20); `run_scenarios.py --all --local` prints **36 rows, 0 not green**; live HTTP `run_scenarios.py --all` also passed **36/36 HIT** against `postgres` + `worker` prior to final E2E polish edits.
- **Label:** implemented.

## Config-only adapter swap — **implemented**

- **Steps:** start the stack, open `/adapters`, switch `reasoning: llm → rules`; or
  `curl -X PUT localhost:8080/adapters -H 'X-DuiPata-Role: platform-engineer' -H 'Content-Type: application/json' -d '{"changes":{"reasoning":"rules"}}'`.
- **Expected:** `config/adapters.yaml` written atomically, ports rebuilt, one `adapter_swapped` event with
  before/after/by per changed port, the matrix returns the new choice.
- **Observed:** worker + router exercise this; `wiring.reload()` appends the event. Unit smoke test shows
  the matrix with all nine ports and their options, and a 403 for a role without `swap_adapters`.
- **Limitation:** a live `prometheus` swap needs the `full` profile; the adapter is owned by Track 1.
- **Label:** implemented (config write and event), simulated (the live backend behind the port).

## Fault injection — **implemented (allowlist), simulated (effect)**

- **Steps:** with `DUIPATA_DEMO=1`, `POST /faults/collector_outage` (or `kill_worker`, `kill_api1`,
  `llm_outage`, `split_sampler`, `exemplars_off/on`).
- **Expected:** one fixed argv per name, never `shell=True`, no user input; 403 when demo mode is off;
  `llm_outage` writes `reasoning_forced_open` with a 120 s expiry.
- **Observed:** route returns the exact command; disabled returns 403. `llm_outage` writes platform state.
- **Limitation:** the resilience wrapper does not yet read `reasoning_forced_open` (Track 2 owns the
  reasoning adapter); the Collector/exemplar commands depend on the compose profiles.
- **Label:** implemented; effect simulated.

## Reseed and rename — **implemented (mapping), proposed (decision comparison)**

- **Steps:** `python scripts/reseed_and_rename.py --seed 7` then
  `POST /scenarios/reseed {"seed": 7}`, or the S10 card.
- **Expected:** a full copy under `data/fixtures-seed-7/` with request/metric/log/span/config IDs, commit
  SHAs, author emails and merchant ids consistently remapped; `RENAME_MAP.json`; the default and reseeded
  runs make the same decisions with different IDs.
- **Observed:** `fixtures-seed-7` contains 39 rewritten JSON files and 84 IDs, 25 commits, 7 authors in the
  map; `load_bundle()` loads A, the ten variants and R from it. Wave 2 copied `scripts/` into
  `infra/Dockerfile.api`, switched `/scenarios/reseed` comparison to an isolated `sqlite_test` store in
  `backend/api/routers/track4.py`, and increased nginx `proxy_read_timeout` to `300s` (pending Docker rebuild
  & `e2e/reseed.spec.ts` re-run).
- **Label:** implemented (rename + loader + API comparison route).

## Chaos — **proposed**

- **Steps:** `make up`, `DUIPATA_DEMO=1 bash scripts/chaos.sh` (or `DUIPATA_CHAOS=1 pytest tests/chaos`).
- **Expected:** no lost/duplicated action after a worker kill, source DEGRADED then recovered with equal
  observation counts, the load-balanced path survives `api1` death, the LLM outage falls back to rules.
- **Observed:** not run on this machine (no Docker stack during Track 4 implementation); the script and
  the pytest suite are in place and skip without `DUIPATA_CHAOS=1`.
- **Label:** proposed.

## Demo reset — **implemented**

- **Steps:** `make demo-reset`.
- **Expected:** truncate derived tables (keeping config snapshots), restore `config/*.yaml` from git, seed
  the four roles, autonomy L1 with the kill switch off, replay A corrected, print `DuiPata demo ready <BST>`.
- **Observed:** the script performs each step and reports when A ends at Collect instead of pretending S1 is
  populated.
- **Label:** implemented.

## UI & API latency — **implemented (live wired)**

- S1, S2, S9 (`WorkerTiles`), S10 and Adapter swap render with tokens only, 44 px targets, BST times, no
  confidence numbers, and 14D labels; all `@/mocks` imports inside `frontend/src/features/` were replaced
  with live FastAPI endpoints (`schema.d.ts` regenerated).
- **API latency (measured):** `infra/measure_latency.sh http://127.0.0.1:8080 /incidents 200` on
  2026-12-04: `p50=15.9ms`, `p95=26.1ms`, `p99=33.9ms`, `mean=14.4ms` (`2.9s` total, concurrency=1 through `nginx` to `api1`/`api2`).
- **E2E (`frontend/e2e/`):** in the `E2E_FULL=1` desktop Playwright run (`task-2206`), **56 passed / 7 failed**
  (passing specs included `a11y`, `overflow`, `q-injection`, `r-faults`, `refusals` F & G, and all 40 `track1` tests). Four follow-up fixes were then committed (`nginx` timeout + isolated `reseed`, `m17-state` full-opacity keyframe + `--st-escalated` contrast, `ScenarioRunner` duplicate control cleanup, `CommandCenter` sort tie-breaking); full E2E (`desktop` + `mobile` + `design.spec.ts`) remains to be re-run after rebuilding the containers.
- **Label:** implemented (UI live wiring + static `typecheck`/`lint`/`build` + measured API latency); proposed (post-polish full E2E pass after Docker rebuild).

## Frozen commit, seed and versions

`make freeze` prints the commit; record it here when tagging:

```
commit: <make freeze>
seed:   20261203
```

## Known limitations

- Docker `--profile full` observability containers (`otel-collector`, `prometheus`, `loki`, `tempo`, `grafana`), `scripts/chaos.sh`, and post-polish full Playwright `E2E_FULL=1` (`desktop` + `mobile` + `design.spec.ts`) still need to be run after rebuilding images on the Wave 2 branch.
- The cluster and Git are simulated by default; calibration is against the public oracle, not organiser ground truth.
- J's shipped seed is designed not to page; the runner checks that.
