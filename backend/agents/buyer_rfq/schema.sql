CREATE TABLE IF NOT EXISTS buyer_rfqs (
  id TEXT PRIMARY KEY,
  source_type TEXT NOT NULL,
  source_id TEXT NOT NULL UNIQUE,
  buyer_company TEXT NOT NULL,
  buyer_email TEXT NOT NULL,
  country TEXT NOT NULL DEFAULT '',
  city TEXT NOT NULL DEFAULT '',
  subject TEXT NOT NULL DEFAULT '',
  raw_message TEXT NOT NULL DEFAULT '',
  attachments TEXT NOT NULL DEFAULT '[]',
  content_hash TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Received' CHECK(status IN ('Received','Needs Review','Approved','Rejected','Failed')),
  extraction_status TEXT NOT NULL DEFAULT 'Not Started' CHECK(extraction_status IN ('Not Started','Queued','Completed','Failed')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_rfqs_status ON buyer_rfqs(status);
CREATE TABLE IF NOT EXISTS buyer_rfq_events (
  id INTEGER PRIMARY KEY,
  rfq_id TEXT NOT NULL REFERENCES buyer_rfqs(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  actor_id INTEGER,
  detail TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_rfq_events_rfq ON buyer_rfq_events(rfq_id, created_at);
CREATE TABLE IF NOT EXISTS buyer_rfq_extractions (
  id INTEGER PRIMARY KEY,
  rfq_id TEXT NOT NULL REFERENCES buyer_rfqs(id) ON DELETE CASCADE,
  attachment_name TEXT NOT NULL,
  attachment_hash TEXT NOT NULL,
  parser TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Review Required' CHECK(status IN ('Review Required','Approved','Rejected','Failed')),
  draft_json TEXT NOT NULL,
  warnings TEXT NOT NULL DEFAULT '[]',
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(rfq_id, attachment_hash)
);
CREATE INDEX IF NOT EXISTS buyer_rfq_extractions_rfq ON buyer_rfq_extractions(rfq_id);
CREATE TABLE IF NOT EXISTS buyer_rfq_workflow (
 rfq_id TEXT PRIMARY KEY REFERENCES buyer_rfqs(id),
 state TEXT NOT NULL DEFAULT 'Received' CHECK(state IN ('Received','Extracting','Needs Review','Needs Clarification','Ready for Matching','Under Review','Closed')),
 buyer_id INTEGER REFERENCES buyers(id), version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS buyer_rfq_revisions (
 id INTEGER PRIMARY KEY, extraction_id INTEGER NOT NULL REFERENCES buyer_rfq_extractions(id),
 version INTEGER NOT NULL, draft_json TEXT NOT NULL, rejected TEXT NOT NULL DEFAULT '[]',
 note TEXT NOT NULL, actor_id INTEGER NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(extraction_id,version)
);
CREATE TRIGGER IF NOT EXISTS rfq_revision_no_update BEFORE UPDATE ON buyer_rfq_revisions BEGIN SELECT RAISE(ABORT,'Correction history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS rfq_revision_no_delete BEFORE DELETE ON buyer_rfq_revisions BEGIN SELECT RAISE(ABORT,'Correction history is immutable'); END;
CREATE TABLE IF NOT EXISTS buyer_rfq_clarifications (
 id INTEGER PRIMARY KEY, rfq_id TEXT NOT NULL REFERENCES buyer_rfqs(id),
 questions TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Draft' CHECK(status IN ('Draft','Approved','Local Outbox','Replied')),
 version INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS buyer_rfq_replies (
 id INTEGER PRIMARY KEY, clarification_id INTEGER NOT NULL REFERENCES buyer_rfq_clarifications(id),
 source_id TEXT NOT NULL UNIQUE, body TEXT NOT NULL, actor_id INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_rfqs_content_hash ON buyer_rfqs(content_hash);

CREATE TABLE IF NOT EXISTS buyer_portal_accounts (
  id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, company TEXT NOT NULL,
  country TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS buyer_portal_sessions (
  digest TEXT PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES buyer_portal_accounts(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS buyer_portal_invitations (
  email TEXT PRIMARY KEY COLLATE NOCASE, company TEXT NOT NULL, country TEXT NOT NULL,
  staff_id INTEGER NOT NULL REFERENCES users(id), digest TEXT NOT NULL UNIQUE, expires_at TEXT NOT NULL,
  enquiry_reference TEXT
);
CREATE TABLE IF NOT EXISTS buyer_portal_account_staff (
  account_id INTEGER PRIMARY KEY REFERENCES buyer_portal_accounts(id) ON DELETE CASCADE,
  staff_id INTEGER NOT NULL REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS buyer_portal_auth_limits (
  bucket INTEGER NOT NULL, scope TEXT NOT NULL, identity TEXT NOT NULL, attempts INTEGER NOT NULL,
  PRIMARY KEY(bucket,scope,identity)
);
CREATE TABLE IF NOT EXISTS buyer_portal_cart (
  id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES buyer_portal_accounts(id) ON DELETE CASCADE,
  payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_portal_cart_owner ON buyer_portal_cart(account_id,id);
CREATE TABLE IF NOT EXISTS buyer_portal_requests (
  rfq_id TEXT PRIMARY KEY REFERENCES buyer_rfqs(id), account_id INTEGER NOT NULL REFERENCES buyer_portal_accounts(id),
  request_key TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(account_id,request_key)
);

CREATE TABLE IF NOT EXISTS buyer_portal_request_staff (
  rfq_id TEXT PRIMARY KEY REFERENCES buyer_portal_requests(rfq_id),
  user_id INTEGER NOT NULL REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS buyer_portal_request_staff_user ON buyer_portal_request_staff(user_id);
CREATE TABLE IF NOT EXISTS buyer_portal_thread_events (
  id INTEGER PRIMARY KEY,
  rfq_id TEXT NOT NULL REFERENCES buyer_portal_requests(rfq_id),
  sender TEXT NOT NULL CHECK(sender IN ('buyer','staff')),
  actor_id INTEGER REFERENCES users(id),
  kind TEXT NOT NULL CHECK(kind IN ('message','appointment_requested','appointment_confirmed','appointment_cancelled')),
  payload TEXT NOT NULL,
  action_key TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(rfq_id,sender,action_key)
);
CREATE INDEX IF NOT EXISTS buyer_portal_thread_events_rfq ON buyer_portal_thread_events(rfq_id,id);

CREATE TABLE IF NOT EXISTS buyer_portal_documents (
  id TEXT PRIMARY KEY, rfq_id TEXT NOT NULL REFERENCES buyer_portal_requests(rfq_id),
  name TEXT NOT NULL, sender TEXT NOT NULL CHECK(sender IN ('buyer','staff')),
  content BLOB NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_portal_documents_rfq ON buyer_portal_documents(rfq_id,created_at);

CREATE TABLE IF NOT EXISTS buyer_portal_delivery_updates (
  id INTEGER PRIMARY KEY, rfq_id TEXT NOT NULL REFERENCES buyer_portal_requests(rfq_id),
  staff_id INTEGER NOT NULL REFERENCES users(id), status TEXT NOT NULL,
  expected_date TEXT, tracking_reference TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_portal_delivery_rfq ON buyer_portal_delivery_updates(rfq_id,id);

CREATE TABLE IF NOT EXISTS buyer_portal_quotes (
  reference TEXT PRIMARY KEY,
  rfq_id TEXT NOT NULL REFERENCES buyer_portal_requests(rfq_id),
  export_id INTEGER NOT NULL UNIQUE REFERENCES export_records(id),
  published_by INTEGER NOT NULL REFERENCES users(id),
  payload TEXT NOT NULL, published_at TEXT NOT NULL,
  response TEXT CHECK(response IN ('accepted','declined')), responded_at TEXT
);
CREATE INDEX IF NOT EXISTS buyer_portal_quotes_rfq ON buyer_portal_quotes(rfq_id,published_at);
