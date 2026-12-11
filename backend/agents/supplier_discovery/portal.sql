CREATE TABLE IF NOT EXISTS supplier_profiles (
 vendor_id INTEGER PRIMARY KEY REFERENCES vendors(id),
 email TEXT NOT NULL COLLATE NOCASE UNIQUE,
 password_hash TEXT,
 email_verified_at TEXT,
 suspended INTEGER NOT NULL DEFAULT 0 CHECK(suspended IN (0,1)),
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS supplier_application_links (
 application_id TEXT PRIMARY KEY REFERENCES supplier_applications(id),
 vendor_id INTEGER NOT NULL REFERENCES vendors(id)
);
CREATE TABLE IF NOT EXISTS supplier_access_tokens (
 id TEXT PRIMARY KEY, vendor_id INTEGER NOT NULL REFERENCES supplier_profiles(vendor_id),
 email TEXT NOT NULL, purpose TEXT NOT NULL CHECK(purpose IN ('invite','reset')),
 digest TEXT NOT NULL UNIQUE, expires_at TEXT NOT NULL, created_at TEXT NOT NULL,
 status TEXT NOT NULL, provider_id TEXT UNIQUE, consumed_at TEXT, revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS supplier_token_owner ON supplier_access_tokens(vendor_id,purpose,created_at);
CREATE TABLE IF NOT EXISTS supplier_sessions (
 digest TEXT PRIMARY KEY, vendor_id INTEGER NOT NULL REFERENCES supplier_profiles(vendor_id),
 expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS supplier_session_owner ON supplier_sessions(vendor_id);
CREATE TABLE IF NOT EXISTS supplier_rate_limits (
 scope TEXT NOT NULL, identity TEXT NOT NULL, bucket INTEGER NOT NULL,
 attempts INTEGER NOT NULL, PRIMARY KEY(scope,identity,bucket)
);
CREATE TABLE IF NOT EXISTS supplier_portal_records (
 id INTEGER PRIMARY KEY, vendor_id INTEGER NOT NULL REFERENCES supplier_profiles(vendor_id),
 kind TEXT NOT NULL CHECK(kind IN ('company','document','product','catalog','stock','message')),
 parent_id INTEGER REFERENCES supplier_portal_records(id),
 natural_key TEXT NOT NULL, UNIQUE(vendor_id,kind,natural_key)
);
CREATE TABLE IF NOT EXISTS supplier_portal_revisions (
 id INTEGER PRIMARY KEY, record_id INTEGER NOT NULL REFERENCES supplier_portal_records(id),
 payload TEXT NOT NULL, fingerprint TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(record_id,fingerprint)
);
CREATE INDEX IF NOT EXISTS supplier_revision_latest ON supplier_portal_revisions(record_id,id DESC);
CREATE TABLE IF NOT EXISTS supplier_portal_reviews (
 id INTEGER PRIMARY KEY, revision_id INTEGER NOT NULL REFERENCES supplier_portal_revisions(id),
 actor_id INTEGER NOT NULL REFERENCES users(id),
 decision TEXT NOT NULL CHECK(decision IN ('Approved','Rejected','Changes requested')),
 company_revision_id INTEGER REFERENCES supplier_portal_revisions(id),
 product_revision_id INTEGER REFERENCES supplier_portal_revisions(id),
 reason TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS supplier_review_latest ON supplier_portal_reviews(revision_id,id DESC);
CREATE TABLE IF NOT EXISTS supplier_portal_files (
 digest TEXT PRIMARY KEY, content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS supplier_portal_audit (
 id INTEGER PRIMARY KEY, vendor_id INTEGER NOT NULL REFERENCES vendors(id),
 actor_id INTEGER REFERENCES users(id), action TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS supplier_portal_audit_owner ON supplier_portal_audit(vendor_id,id DESC);
CREATE TRIGGER IF NOT EXISTS supplier_portal_audit_no_update BEFORE UPDATE ON supplier_portal_audit
BEGIN SELECT RAISE(ABORT,'Supplier audit is append only'); END;
CREATE TRIGGER IF NOT EXISTS supplier_portal_audit_no_delete BEFORE DELETE ON supplier_portal_audit
BEGIN SELECT RAISE(ABORT,'Supplier audit is append only'); END;
CREATE TABLE IF NOT EXISTS supplier_catalog_stock_links (
 catalog_id INTEGER PRIMARY KEY REFERENCES catalog_products(id),
 stock_id INTEGER NOT NULL UNIQUE REFERENCES supplier_portal_records(id),
 actor_id INTEGER NOT NULL REFERENCES users(id),
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS supplier_review_assignments (
 record_id INTEGER PRIMARY KEY REFERENCES supplier_portal_records(id),
 user_id INTEGER NOT NULL REFERENCES users(id),
 assigned_by INTEGER REFERENCES users(id),
 assigned_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS supplier_buyer_listings (
 stock_id INTEGER PRIMARY KEY REFERENCES supplier_portal_records(id),
 reference TEXT NOT NULL UNIQUE,
 revision_id INTEGER NOT NULL REFERENCES supplier_portal_revisions(id),
 approval_id INTEGER NOT NULL REFERENCES supplier_portal_reviews(id),
 title TEXT NOT NULL,
 visible INTEGER NOT NULL CHECK(visible IN (0,1)),
 updated_at TEXT NOT NULL
);
