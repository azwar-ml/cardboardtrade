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

CREATE TABLE IF NOT EXISTS buyer_portal_document_reviews (
  id INTEGER PRIMARY KEY,
  document_id TEXT NOT NULL REFERENCES buyer_portal_documents(id),
  staff_id INTEGER NOT NULL REFERENCES users(id),
  decision TEXT NOT NULL CHECK(decision IN ('approved','changes_requested')),
  note TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_portal_document_reviews_latest ON buyer_portal_document_reviews(document_id,id DESC);

CREATE TABLE IF NOT EXISTS buyer_price_evidence (
  id INTEGER PRIMARY KEY,
  rfq_id TEXT NOT NULL REFERENCES buyer_portal_requests(rfq_id),
  action_key TEXT NOT NULL UNIQUE,
  source_kind TEXT NOT NULL CHECK(source_kind IN ('buyer_quote','buyer_invoice','public_listing','public_tender')),
  product_description TEXT NOT NULL,
  specification TEXT NOT NULL DEFAULT '',
  quantity TEXT NOT NULL,
  quantity_unit TEXT NOT NULL,
  price_minor INTEGER NOT NULL CHECK(price_minor > 0),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency=upper(currency)),
  delivery_basis TEXT NOT NULL CHECK(delivery_basis IN ('EXW','FOB','CFR','CIF','DAP','DDP','Unknown')),
  shipping_included INTEGER NOT NULL CHECK(shipping_included IN (0,1)),
  tax_included INTEGER NOT NULL CHECK(tax_included IN (0,1)),
  observed_on TEXT NOT NULL,
  source_label TEXT NOT NULL,
  source_url TEXT,
  document_id TEXT REFERENCES buyer_portal_documents(id),
  source_terms_confirmed INTEGER NOT NULL CHECK(source_terms_confirmed IN (0,1)),
  status TEXT NOT NULL DEFAULT 'pending_review' CHECK(status IN ('pending_review','approved','rejected')),
  version INTEGER NOT NULL DEFAULT 0,
  recorded_by INTEGER NOT NULL REFERENCES users(id),
  recorded_at TEXT NOT NULL,
  CHECK((source_kind IN ('buyer_quote','buyer_invoice') AND document_id IS NOT NULL AND source_url IS NULL AND source_terms_confirmed=0)
     OR (source_kind IN ('public_listing','public_tender') AND document_id IS NULL AND source_url IS NOT NULL AND source_terms_confirmed=1))
);
CREATE INDEX IF NOT EXISTS buyer_price_evidence_rfq ON buyer_price_evidence(rfq_id,status,id DESC);
CREATE TABLE IF NOT EXISTS buyer_price_evidence_reviews (
  id INTEGER PRIMARY KEY,
  evidence_id INTEGER NOT NULL REFERENCES buyer_price_evidence(id),
  decision TEXT NOT NULL CHECK(decision IN ('approved','rejected')),
  note TEXT NOT NULL,
  staff_id INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_price_evidence_reviews_latest ON buyer_price_evidence_reviews(evidence_id,id DESC);
CREATE TRIGGER IF NOT EXISTS buyer_price_evidence_reviews_no_update BEFORE UPDATE ON buyer_price_evidence_reviews BEGIN SELECT RAISE(ABORT,'Price evidence review history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS buyer_price_evidence_reviews_no_delete BEFORE DELETE ON buyer_price_evidence_reviews BEGIN SELECT RAISE(ABORT,'Price evidence review history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS buyer_price_evidence_update_guard BEFORE UPDATE ON buyer_price_evidence
WHEN OLD.rfq_id IS NOT NEW.rfq_id OR OLD.action_key IS NOT NEW.action_key OR OLD.source_kind IS NOT NEW.source_kind
 OR OLD.product_description IS NOT NEW.product_description OR OLD.specification IS NOT NEW.specification
 OR OLD.quantity IS NOT NEW.quantity OR OLD.quantity_unit IS NOT NEW.quantity_unit OR OLD.price_minor IS NOT NEW.price_minor
 OR OLD.currency IS NOT NEW.currency OR OLD.delivery_basis IS NOT NEW.delivery_basis
 OR OLD.shipping_included IS NOT NEW.shipping_included OR OLD.tax_included IS NOT NEW.tax_included
 OR OLD.observed_on IS NOT NEW.observed_on OR OLD.source_label IS NOT NEW.source_label
 OR OLD.source_url IS NOT NEW.source_url OR OLD.document_id IS NOT NEW.document_id
 OR OLD.source_terms_confirmed IS NOT NEW.source_terms_confirmed OR OLD.recorded_by IS NOT NEW.recorded_by
 OR OLD.recorded_at IS NOT NEW.recorded_at OR OLD.status!='pending_review'
 OR NEW.status NOT IN ('approved','rejected') OR NEW.version!=OLD.version+1
 OR NOT EXISTS (SELECT 1 FROM buyer_price_evidence_reviews v
                WHERE v.evidence_id=OLD.id AND v.decision=NEW.status AND v.staff_id!=OLD.recorded_by)
BEGIN SELECT RAISE(ABORT,'Price evidence is immutable and needs an independent review'); END;
CREATE TRIGGER IF NOT EXISTS buyer_price_evidence_no_delete BEFORE DELETE ON buyer_price_evidence BEGIN SELECT RAISE(ABORT,'Price evidence cannot be deleted'); END;

CREATE TABLE IF NOT EXISTS buyer_portal_delivery_updates (
  id INTEGER PRIMARY KEY, rfq_id TEXT NOT NULL REFERENCES buyer_portal_requests(rfq_id),
  staff_id INTEGER NOT NULL REFERENCES users(id), status TEXT NOT NULL,
  expected_date TEXT, tracking_reference TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_portal_delivery_rfq ON buyer_portal_delivery_updates(rfq_id,id);

CREATE TABLE IF NOT EXISTS buyer_portal_delivery_proofs (
  delivery_update_id INTEGER PRIMARY KEY REFERENCES buyer_portal_delivery_updates(id),
  document_id TEXT NOT NULL REFERENCES buyer_portal_documents(id)
);

CREATE TABLE IF NOT EXISTS buyer_portal_quotes (
  reference TEXT PRIMARY KEY,
  rfq_id TEXT NOT NULL REFERENCES buyer_portal_requests(rfq_id),
  export_id INTEGER NOT NULL UNIQUE REFERENCES export_records(id),
  published_by INTEGER NOT NULL REFERENCES users(id),
  payload TEXT NOT NULL, published_at TEXT NOT NULL,
  response TEXT CHECK(response IN ('accepted','declined')), responded_at TEXT
);
CREATE INDEX IF NOT EXISTS buyer_portal_quotes_rfq ON buyer_portal_quotes(rfq_id,published_at);

CREATE TABLE IF NOT EXISTS buyer_shipment_bookings (
  quote_reference TEXT PRIMARY KEY REFERENCES buyer_portal_quotes(reference),
  freight_id INTEGER NOT NULL REFERENCES export_records(id),
  provider_name TEXT NOT NULL,
  booking_number TEXT NOT NULL,
  origin_hub TEXT NOT NULL,
  confirmed_on TEXT NOT NULL,
  evidence_reference TEXT NOT NULL,
  recorded_by INTEGER NOT NULL REFERENCES users(id),
  recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS buyer_shipment_milestones (
  delivery_update_id INTEGER PRIMARY KEY REFERENCES buyer_portal_delivery_updates(id),
  quote_reference TEXT NOT NULL REFERENCES buyer_shipment_bookings(quote_reference),
  evidence_reference TEXT NOT NULL,
  carrier_release_reference TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS buyer_shipment_milestones_quote
  ON buyer_shipment_milestones(quote_reference,delivery_update_id);

CREATE TABLE IF NOT EXISTS buyer_invoices (
  quote_reference TEXT PRIMARY KEY REFERENCES buyer_portal_quotes(reference),
  number TEXT NOT NULL COLLATE NOCASE UNIQUE,
  currency TEXT NOT NULL CHECK(currency IN ('USD','PKR')),
  total_minor INTEGER NOT NULL CHECK(total_minor > 0),
  issued_on TEXT NOT NULL, due_on TEXT NOT NULL CHECK(due_on >= issued_on),
  recorded_by INTEGER NOT NULL REFERENCES users(id), recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS buyer_invoice_payments (
  id INTEGER PRIMARY KEY,
  action_key TEXT NOT NULL UNIQUE,
  quote_reference TEXT NOT NULL REFERENCES buyer_invoices(quote_reference),
  reference TEXT NOT NULL COLLATE NOCASE,
  amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
  received_on TEXT NOT NULL,
  recorded_by INTEGER NOT NULL REFERENCES users(id), recorded_at TEXT NOT NULL,
  reversed_by INTEGER REFERENCES users(id), reversed_at TEXT, reversal_reason TEXT,
  CHECK((reversed_by IS NULL AND reversed_at IS NULL AND reversal_reason IS NULL) OR
        (reversed_by IS NOT NULL AND reversed_at IS NOT NULL AND reversal_reason IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS buyer_invoice_payments_quote ON buyer_invoice_payments(quote_reference,id);
CREATE UNIQUE INDEX IF NOT EXISTS buyer_invoice_payments_active_reference
  ON buyer_invoice_payments(quote_reference,reference) WHERE reversed_at IS NULL;
