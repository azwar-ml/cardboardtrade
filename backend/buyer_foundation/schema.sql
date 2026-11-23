CREATE TABLE IF NOT EXISTS buyer_workflow_events (
  event_id TEXT PRIMARY KEY,
  event_type TEXT NOT NULL,
  aggregate_type TEXT NOT NULL,
  aggregate_id TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  occurred_at TEXT NOT NULL,
  actor_id INTEGER,
  payload TEXT NOT NULL DEFAULT '{}',
  requires_review INTEGER NOT NULL DEFAULT 1 CHECK (requires_review IN (0,1))
);
CREATE INDEX IF NOT EXISTS buyer_workflow_events_aggregate ON buyer_workflow_events(aggregate_type, aggregate_id);

CREATE TABLE IF NOT EXISTS buyer_workflow_runs (
  execution_id TEXT PRIMARY KEY,
  workflow TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL,
  attempt INTEGER NOT NULL DEFAULT 0,
  payload TEXT NOT NULL DEFAULT '{}',
  error TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS buyer_workflow_runs_status ON buyer_workflow_runs(status);

CREATE TABLE IF NOT EXISTS buyer_audit_log (
  id INTEGER PRIMARY KEY,
  actor_id INTEGER,
  action TEXT NOT NULL,
  aggregate_type TEXT NOT NULL,
  aggregate_id TEXT,
  detail TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
