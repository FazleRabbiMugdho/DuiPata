-- Track 3 additions: simulated cluster state & simulated local Git PR state (additive-only).

CREATE TABLE IF NOT EXISTS sim_cluster_state (
    object_key TEXT PRIMARY KEY,
    service TEXT NOT NULL,
    state JSONB NOT NULL,
    revision INT NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pull_requests (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL,
    plan_id TEXT,
    repo_path TEXT NOT NULL,
    branch TEXT NOT NULL,
    title TEXT NOT NULL,
    diff_summary TEXT NOT NULL DEFAULT '',
    patch JSONB NOT NULL DEFAULT '{}'::jsonb,
    ci_status TEXT NOT NULL DEFAULT 'passing',
    merged BOOLEAN NOT NULL DEFAULT FALSE,
    merge_commit TEXT,
    conflict_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS pull_requests_incident_idx ON pull_requests (incident_id);
