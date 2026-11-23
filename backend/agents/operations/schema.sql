CREATE TABLE IF NOT EXISTS ops_policy_versions (
    id INTEGER PRIMARY KEY,
    agent TEXT NOT NULL CHECK(agent IN ('pricing','compliance')),
    payload TEXT NOT NULL CHECK(json_valid(payload)),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ops_policy_latest ON ops_policy_versions(agent,id DESC);

CREATE TABLE IF NOT EXISTS ops_evaluations (
    id INTEGER PRIMARY KEY,
    agent TEXT NOT NULL CHECK(agent IN ('pricing','compliance')),
    policy_id INTEGER REFERENCES ops_policy_versions(id),
    fingerprint TEXT NOT NULL UNIQUE,
    correlation_id TEXT NOT NULL UNIQUE,
    source_ref TEXT NOT NULL,
    request TEXT NOT NULL CHECK(json_valid(request)),
    result TEXT NOT NULL CHECK(json_valid(result)),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ops_eval_history ON ops_evaluations(agent,id DESC);

CREATE TABLE IF NOT EXISTS ops_decisions (
    evaluation_id INTEGER PRIMARY KEY REFERENCES ops_evaluations(id),
    action TEXT NOT NULL CHECK(action IN ('Approve','Reject')),
    reason TEXT NOT NULL,
    actor_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ops_audit (
    id INTEGER PRIMARY KEY,
    agent TEXT NOT NULL CHECK(agent IN ('pricing','compliance')),
    action TEXT NOT NULL,
    policy_id INTEGER REFERENCES ops_policy_versions(id),
    evaluation_id INTEGER REFERENCES ops_evaluations(id),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ops_audit_history ON ops_audit(agent,id DESC);
