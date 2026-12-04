# Contract change requests (append-only, applied in Wave 2)

One line per request: `- [T<n>] <file> <what and why>`.
- [T1] backend/core/pipeline.py ChainEnded gains optional `events: list[EventBase] = []`; the runner persists them before `chain_ended`. Backward compatible. Why: Observe must record `indicator_computed` even when nothing is burning (R1).
- [T1] config/slo.yaml gained `correlate: {lookback_hours: 72}` and `collect: {poll_seconds, degraded_after_failures, down_after_failures}`; SloConfig has matching defaulted models (additive).
- [T1] GET /sli/{service} accepts `budgeting=occurrences|timeslices` (preview, not saved). Track 1 accepts it now.
- [T1] SliResult.canary_health stays a single error rate; canary request count is `exclusions[canary rule].removed`. No model change needed.
- [T1→T4] backend/worker/handlers_pipeline.py run_pipeline now loads the fixture bundle (adapters.fixtures.loader), puts it in ctx.scratch['bundle'] for the pure Collect stage, and pins the FixtureClock. Keep these lines when you take the file over.
- [T1] SliResult gains optional request_path_sli, metric_path_sli, path_diff_pp (all default None). Additive; lets S3 show both paths of the R1 dual-path check.
- [T1] frontend/src/components/domain/EvidenceChip.tsx: the sheet now links to /telemetry?port=&q=&flash= (additive). Telemetry explorer reads those params.
- [T1] New path GET /sli/{service}/advanced (Part II findings: latency, merchants, routes, sparkline data). Additive; the 72 h run has more to show than SliResult holds.
- [T1] infra/otel-collector.yaml: health_check extension on :13133; infra/replay.sh and infra/backfill_counters.sh added (Track 1 owns these).
- [T1] frontend/src/components/domain/DegradedBanner.tsx: optional `message` prop; DegradedSlot also renders features/track1/SourceBanner (R7 banner). Additive.
- [T1] HealthSnapshot gains optional services, worker, own, llm, monitoring_blind, instances_seen; AlertStatus gains optional severity, condition, recovery, window, last_fired, last_cleared, value. All default empty/None, so Tracks 2-4 are unaffected.
- [T1→W0A] Makefile: COMPOSE passes --env-file .env when it exists (compose otherwise reads infra/.env and ignores the repo-root one, so OTEL_SDK_DISABLED / DUIPATA_EXPECT_PROMETHEUS never applied).
- [T3] backend/tests/unit/w0a/test_api.py: test_unbuilt_endpoint_names_its_owner asserts 501 NOT_BUILT on GET /incidents which Track 3 implements; keep or parameterize in Wave 2 once all tracks are merged.
- [T3] backend/adapters/store/postgres_audit.py & sqlite_test.py: _project and rebuild_projections only sync/restore proj["incidents"] despite truncating plans_view, actions_view, budgets_view; Wave 2 should project plans, actions, budgets in _project and rebuild_projections directly so CLI rebuild-projections restores all four view tables cleanly.
- [T3] ADR rolling-release & fail-closed HA: `infra/rolling_release.sh` updates api1 -> waits /ready -> updates api2 -> updates worker so LB stays warm with 0s downtime; additive migrations (004_track3.sql) precede code rollout and 14C keeps GET cache warm for 60s before failing closed 503 READ_ONLY_MODE.
- [T3] backend/adapters/store/sqlite_test.py: applied_migrations() hardcodes ["001_init.sql"] instead of listing *.sql from migrations/; Wave 2 should return all *.sql files dynamically so W0A test_ready_names_the_failing_dependency passes when track migrations 002-004 exist.
- [T4] backend/api/routers/track4.py `POST /scenarios/{id}/replay` returns `ReplayOut{run_id, incident_ids}` instead of `{run_id, status: queued}` so callers and the S10 UI can navigate directly to the created incident (or show the non-burning indicator link when `incident_ids` is empty).
