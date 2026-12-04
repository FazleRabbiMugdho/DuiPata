-- 001_init.sql  (Wave 0A). Plain SQL, no extensions. Timestamps UTC.
CREATE TABLE IF NOT EXISTS events (
  id           BIGSERIAL PRIMARY KEY,
  stream_id    TEXT        NOT NULL,              -- 'incident:INC-…', 'plan:PLAN-…', 'action:ACT-…', 'platform'
  seq          INTEGER     NOT NULL,
  type         TEXT        NOT NULL,              -- DomainEvent discriminator (see core/events.py)
  payload      JSONB       NOT NULL,
  actor        TEXT        NOT NULL,              -- 'sre-demo' | 'auto-agent' | 'rules' | 'system'
  role         TEXT        NOT NULL,              -- 'sre-oncall' | 'platform-engineer' | 'service-owner' | 'eng-manager' | 'agent' | 'system'
  decision_source TEXT     NOT NULL CHECK (decision_source IN ('ai_proposed','rule_decided','human_confirmed','system_refused','system')),
  config_snapshot_id TEXT,
  ts           TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (stream_id, seq)
);
CREATE INDEX IF NOT EXISTS events_stream ON events (stream_id, seq);
CREATE INDEX IF NOT EXISTS events_type_ts ON events (type, ts);

CREATE TABLE IF NOT EXISTS outbox (
  id              BIGSERIAL PRIMARY KEY,
  event_id        BIGINT      NOT NULL REFERENCES events(id),
  kind            TEXT        NOT NULL,            -- 'execute_action' | 'run_agent' | 'notify' | 'saga_step'
  payload         JSONB       NOT NULL,
  idempotency_key TEXT        NOT NULL UNIQUE,
  status          TEXT        NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','in_progress','done','failed','dead')),
  attempts        INTEGER     NOT NULL DEFAULT 0,
  locked_by       TEXT,
  locked_at       TIMESTAMPTZ,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  dispatched_at   TIMESTAMPTZ,
  last_error      TEXT
);
CREATE INDEX IF NOT EXISTS outbox_pending ON outbox (status, created_at);

CREATE TABLE IF NOT EXISTS idempotency_keys (
  key            TEXT PRIMARY KEY,
  request_hash   TEXT        NOT NULL,             -- sha256 of canonical request body
  status_code    INTEGER     NOT NULL,
  response       JSONB       NOT NULL,
  stream_id      TEXT        NOT NULL,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS observations (
  id            TEXT        NOT NULL,              -- source ID from fixture/backend (never rewritten)
  run_id        TEXT        NOT NULL,              -- scenario replay run
  source        TEXT        NOT NULL,              -- 'fixture' | 'prometheus' | 'loki' | 'tempo' | 'git' | 'gitops' | 'k8s_audit' | 'feature_flag'
  kind          TEXT        NOT NULL CHECK (kind IN ('request','metric','counter','log','span','change')),
  entity        TEXT        NOT NULL,              -- normalised service / object identity
  window_start  TIMESTAMPTZ,
  window_end    TIMESTAMPTZ,
  payload       JSONB       NOT NULL,
  content_hash  TEXT        NOT NULL,
  ingested_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (run_id, id),                          -- the same fixture id recurs in every replay run
  UNIQUE (run_id, content_hash)
);
CREATE INDEX IF NOT EXISTS observations_run_kind ON observations (run_id, kind);

CREATE TABLE IF NOT EXISTS request_observations (   -- Part I rows, columnar from fixtures (30k–32.4k per run)
  run_id TEXT NOT NULL, id TEXT NOT NULL, ts TIMESTAMPTZ NOT NULL, route TEXT NOT NULL, service TEXT NOT NULL,
  outcome TEXT NOT NULL, attempt_number INTEGER NOT NULL, is_canary BOOLEAN NOT NULL, mesh_rejected BOOLEAN NOT NULL,
  latency_ms INTEGER, PRIMARY KEY (run_id, id)
);

CREATE TABLE IF NOT EXISTS config_snapshots (
  id         TEXT PRIMARY KEY,                     -- 'CFG-SNAP-' + first 12 of sha256
  sha256     TEXT NOT NULL UNIQUE,
  kind       TEXT NOT NULL,                        -- 'slo' | 'agent' | 'mechanisms' | 'ladder' | 'adapters' | 'safety_chain'
  yaml       TEXT NOT NULL,
  loaded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  loaded_by  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS incidents_view (          -- projection (rebuildable)
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, scenario TEXT, service TEXT, summary TEXT NOT NULL,
  severity TEXT NOT NULL, severity_reason TEXT NOT NULL,
  status TEXT NOT NULL, pipeline_status TEXT NOT NULL, decision_status TEXT NOT NULL,
  autonomy_level TEXT NOT NULL DEFAULT 'L1', attributed_cause JSONB, blast_radius JSONB,
  error_budget_consumed NUMERIC, error_budget_remaining NUMERIC, burn JSONB,
  last_seq INTEGER NOT NULL, updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS plans_view (
  id TEXT PRIMARY KEY, incident_id TEXT NOT NULL, actions JSONB NOT NULL, ladder_level TEXT NOT NULL,
  requires_approval BOOLEAN NOT NULL, approval_state TEXT NOT NULL, guard_verdicts JSONB NOT NULL,
  edited_from TEXT, last_seq INTEGER NOT NULL, updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS actions_view (
  id TEXT PRIMARY KEY, incident_id TEXT NOT NULL, plan_id TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL,
  idempotency_key TEXT NOT NULL, status TEXT NOT NULL, before JSONB, after JSONB, replay_count INTEGER NOT NULL DEFAULT 0,
  evidence_label TEXT NOT NULL DEFAULT 'simulated', last_seq INTEGER NOT NULL, updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS budgets_view (
  service TEXT NOT NULL, objective NUMERIC NOT NULL, window_days INTEGER NOT NULL, budget_total NUMERIC NOT NULL,
  consumed NUMERIC NOT NULL, remaining NUMERIC NOT NULL, by_incident JSONB NOT NULL, config_snapshot_id TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL, PRIMARY KEY (service, config_snapshot_id)
);
CREATE TABLE IF NOT EXISTS trajectories (
  id BIGSERIAL PRIMARY KEY, incident_id TEXT NOT NULL, step INTEGER NOT NULL, role TEXT NOT NULL,
  input_digest TEXT NOT NULL, reasoning_summary TEXT NOT NULL, tool TEXT, args JSONB, result_digest TEXT,
  guardrail_decisions JSONB NOT NULL, duration_ms INTEGER NOT NULL, tokens_in INTEGER NOT NULL, tokens_out INTEGER NOT NULL,
  ts TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (incident_id, step)
);
CREATE TABLE IF NOT EXISTS corrections (
  id TEXT PRIMARY KEY, incident_id TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('attribution_override','plan_edit','severity_change')),
  pattern_key TEXT NOT NULL,                       -- mechanism + object_kind + field (NOT record ids)
  before JSONB NOT NULL, after JSONB NOT NULL, rationale TEXT NOT NULL, actor TEXT NOT NULL, role TEXT NOT NULL,
  ts TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS corrections_pattern ON corrections (pattern_key);
CREATE TABLE IF NOT EXISTS platform_state (
  key TEXT PRIMARY KEY, value JSONB NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);  -- 'kill_switch', 'adapters', 'source_status:<name>', 'worker_heartbeat', 'alert:<id>'
