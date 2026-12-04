# Contract change requests (append-only, applied in Wave 2)

One line per request: `- [T<n>] <file> <what and why>`.
- [T3] backend/tests/unit/w0a/test_api.py: test_unbuilt_endpoint_names_its_owner asserts 501 NOT_BUILT on GET /incidents which Track 3 implements; keep or parameterize in Wave 2 once all tracks are merged.
- [T3] backend/adapters/store/postgres_audit.py & sqlite_test.py: _project and rebuild_projections only sync/restore proj["incidents"] despite truncating plans_view, actions_view, budgets_view; Wave 2 should project plans, actions, budgets in _project and rebuild_projections directly so CLI rebuild-projections restores all four view tables cleanly.
- [T3] ADR rolling-release & fail-closed HA: `infra/rolling_release.sh` updates api1 -> waits /ready -> updates api2 -> updates worker so LB stays warm with 0s downtime; additive migrations (004_track3.sql) precede code rollout and 14C keeps GET cache warm for 60s before failing closed 503 READ_ONLY_MODE.
- [T3] backend/adapters/store/sqlite_test.py: applied_migrations() hardcodes ["001_init.sql"] instead of listing *.sql from migrations/; Wave 2 should return all *.sql files dynamically so W0A test_ready_names_the_failing_dependency passes when track migrations 002-004 exist.
