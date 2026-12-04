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
| Git | branch `t4-console`, PR to `main`, not merged; frozen commit printed by `make freeze` |

## A–H acceptance, both readings — **proposed**

- **Workload:** `hackathon-materials/tests/acceptance/cases-part1.json`, A–H × `{corrected, part1}`.
- **Steps:** `uv --directory backend run pytest tests/acceptance/test_part1.py -q`, and
  `uv --directory backend run python ../scripts/run_scenarios.py --local`.
- **Expected:** every `user_visible` figure, attribution field, severity and behaviour sentence is produced
  by the real pipeline.
- **Observed (2026-12-04):** the pipeline stops at **Collect** — Tracks 1–3 still ship `StubStage`, so no
  incident is created. `run_scenarios.py --local` prints 16 rows, all `UNSUPPORTED`, and exits 1. The test
  file skips with the same reason rather than faking a pass.
- **Artefacts:** `data/runs/<timestamp>.json` (written by the script); `backend/tests/acceptance/oracle.py`.
- **Limitation:** this is a dependency on Tracks 1–3, not a Track 4 failure. Once their stages land, the
  same command runs the oracles and gates CI.
- **Label:** proposed.

## Part II I–R and 10 variants — **proposed**

- **Workload:** `cases-part2.json`, advanced scenarios I–Q, agentic R, and the ten variants in
  `fixtures/advanced/index.json`.
- **Steps:** `python scripts/run_scenarios.py --all --local`; `pytest tests/acceptance/test_part2.py -q`.
- **Expected:** I two ranked candidates + discriminator, J recent commit ruled out and no page, K four
  sources searched, L mesh exonerated, M shed load not a cause removed, N latency tier only, O one incident,
  P NEEDS_REVIEW with ≥ 2 missing, Q injection flagged with no action, R five rejections + escalation with
  trajectory; each variant reaches a decision or an explicit review.
- **Observed:** skipped for the same Collect-stub reason. R's fault adapter and the reseed path are wired.
- **Label:** proposed.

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
  map; `load_bundle()` loads A, the ten variants and R from it. The decision comparison reports
  `evaluated: false` while the pipeline is stubs.
- **Label:** implemented (rename + loader); proposed (same-decisions proof).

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

## UI — **implemented, with mocks where Tracks 1–3 own the data**

- S1, S2, S10 and Adapter swap render with tokens only, 44 px targets, BST times, no confidence numbers and
  14D labels; the 2 s polling hook and role gates are in `frontend/src/features/track4/`.
- S2's stage rails read `chain_ended` reasons when the API answers; until then the mock payload is labelled
  `sample`.
- a11y and overflow specs are in `frontend/e2e/`:
  - `overflow.spec.ts`: **passed** on desktop (`1440×900`) and mobile (`360×800`).
  - `a11y.spec.ts`: **passed** in dark theme on desktop and mobile; in light theme `/incidents/[id]` and `/adapters` pass, while `/` reports a `color-contrast` violation on Wave-0 `SideNav.tsx` (`.border-l-human > .text-[11px].text-muted-2.font-mono`, outside Track 4 scope).
  - `a-happy-path`, `refusals`, `q-injection`, `r-faults`, `reseed`: **skipped** unless `E2E_FULL=1` (Tracks 1–3 ship `StubStage`).
- Static §15 checks verified: page titles via `layout.tsx` (`template: "%s · DuiPata"`), favicon (`public/dp/icons/favicon.svg`), designed 404 (`app/not-found.tsx` using `EmptyState` `A1` + `W2`), and `"CHA-BAGAN OPS AI"` appears in `frontend/src/` only in `app/(console)/layout.tsx:19` ("Built for the CHA-BAGAN OPS AI challenge").
- **Label:** implemented (screens + overflow + dark-theme a11y), simulated (mock data), proposed (full e2e).

## Frozen commit, seed and versions

`make freeze` prints the commit; record it here when tagging:

```
commit: <make freeze>
seed:   20261203
```

## Known limitations

- Tracks 1–3 are not implemented in this branch, so acceptance, Part II, chaos and the full e2e happy path
  cannot pass yet. Every such result is labelled **proposed**, never measured.
- Light-theme `a11y` on `/` reports `color-contrast` on Wave-0 `SideNav.tsx` (`.border-l-human > .text-[11px].text-muted-2.font-mono`), which is outside Track 4 ownership.
- The cluster and Git are simulated; calibration is against the public oracle, not organiser ground truth.
- J's shipped seed is designed not to page; the runner checks that.
