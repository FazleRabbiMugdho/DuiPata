# Contract change requests (append-only, applied in Wave 2)

One line per request: `- [T<n>] <file> <what and why>`.
- [T3] backend/tests/unit/w0a/test_api.py: test_unbuilt_endpoint_names_its_owner asserts 501 NOT_BUILT on GET /incidents which Track 3 implements; keep or parameterize in Wave 2 once all tracks are merged.
- [T3] backend/adapters/store/postgres_audit.py & sqlite_test.py: _project and rebuild_projections only sync/restore proj["incidents"] despite truncating plans_view, actions_view, budgets_view; Wave 2 should project plans, actions, budgets in _project and rebuild_projections directly so CLI rebuild-projections restores all four view tables cleanly.
