CREATE TABLE IF NOT EXISTS buyer_intent_settings(id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS buyer_intent_source_versions(source_type TEXT NOT NULL,source_id TEXT NOT NULL,revision INTEGER NOT NULL,PRIMARY KEY(source_type,source_id));
CREATE TABLE IF NOT EXISTS buyer_intent_scan_cursor(id INTEGER PRIMARY KEY CHECK(id=1),kind INTEGER NOT NULL DEFAULT 0,position INTEGER NOT NULL DEFAULT 0);
INSERT OR IGNORE INTO buyer_intent_scan_cursor(id) VALUES(1);
CREATE TRIGGER IF NOT EXISTS intent_enquiry_version AFTER UPDATE ON enquiries BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('enquiry',NEW.id,COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='enquiry' AND source_id=NEW.id),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_enquiry_deleted AFTER DELETE ON enquiries BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('enquiry',OLD.id,COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='enquiry' AND source_id=OLD.id),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_buyer_event_version AFTER UPDATE ON buyer_events BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('buyer_event',CAST(NEW.id AS TEXT),COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='buyer_event' AND source_id=CAST(NEW.id AS TEXT)),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_buyer_reply_version AFTER UPDATE ON sendout_messages BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('buyer_reply',CAST(NEW.id AS TEXT),COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='buyer_reply' AND source_id=CAST(NEW.id AS TEXT)),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_event_deleted AFTER DELETE ON buyer_events BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('buyer_event',CAST(OLD.id AS TEXT),COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='buyer_event' AND source_id=CAST(OLD.id AS TEXT)),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_reply_deleted AFTER DELETE ON sendout_messages BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('buyer_reply',CAST(OLD.id AS TEXT),COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='buyer_reply' AND source_id=CAST(OLD.id AS TEXT)),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_rfq_deleted AFTER DELETE ON buyer_rfqs BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('rfq',OLD.id,COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='rfq' AND source_id=OLD.id),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_rfq_version AFTER UPDATE ON buyer_rfqs BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('rfq',NEW.id,COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='rfq' AND source_id=NEW.id),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_rfq_state_version AFTER UPDATE ON buyer_rfq_workflow BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('rfq',NEW.rfq_id,COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='rfq' AND source_id=NEW.rfq_id),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_rfq_extraction_version AFTER UPDATE ON buyer_rfq_extractions BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions VALUES('rfq',NEW.rfq_id,COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='rfq' AND source_id=NEW.rfq_id),0)+1); END;
CREATE TRIGGER IF NOT EXISTS intent_rfq_correction_version AFTER INSERT ON buyer_rfq_revisions BEGIN INSERT OR REPLACE INTO buyer_intent_source_versions SELECT 'rfq',rfq_id,COALESCE((SELECT revision FROM buyer_intent_source_versions WHERE source_type='rfq' AND source_id=rfq_id),0)+1 FROM buyer_rfq_extractions WHERE id=NEW.extraction_id; END;
CREATE TABLE IF NOT EXISTS buyer_intent_jobs(
 id INTEGER PRIMARY KEY,event_id TEXT NOT NULL UNIQUE,source_type TEXT NOT NULL,source_id TEXT NOT NULL,source_version TEXT NOT NULL,
 snapshot TEXT NOT NULL,policy_version TEXT NOT NULL,policy TEXT NOT NULL,actor_id INTEGER,status TEXT NOT NULL DEFAULT 'Queued',stage TEXT NOT NULL DEFAULT 'Queued',attempt INTEGER NOT NULL DEFAULT 0,
 use_ai INTEGER NOT NULL DEFAULT 0,ai_status TEXT NOT NULL DEFAULT 'Disabled',error TEXT,created_at TEXT NOT NULL,finished_at TEXT,
 UNIQUE(source_type,source_id,source_version,policy_version)
);
CREATE UNIQUE INDEX IF NOT EXISTS buyer_intent_active ON buyer_intent_jobs((1)) WHERE status='Running';
CREATE TABLE IF NOT EXISTS buyer_intent_assessments(
 id INTEGER PRIMARY KEY,job_id INTEGER NOT NULL UNIQUE REFERENCES buyer_intent_jobs(id),buyer_id INTEGER REFERENCES buyers(id),
 source_type TEXT NOT NULL,source_id TEXT NOT NULL,source_version TEXT NOT NULL,source_snapshot TEXT NOT NULL,
 payload TEXT NOT NULL,policy_version TEXT NOT NULL,priority INTEGER NOT NULL,priority_rationale TEXT NOT NULL,completeness INTEGER NOT NULL,
 opportunity INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL,UNIQUE(source_type,source_id,source_version,policy_version)
);
CREATE TABLE IF NOT EXISTS buyer_intent_reviews(
 id INTEGER PRIMARY KEY,assessment_id INTEGER NOT NULL REFERENCES buyer_intent_assessments(id),action TEXT NOT NULL,
 reason TEXT NOT NULL,actor_id INTEGER NOT NULL,priority_override INTEGER,created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS buyer_intent_changes(
 id INTEGER PRIMARY KEY,assessment_id INTEGER NOT NULL REFERENCES buyer_intent_assessments(id),previous_id INTEGER NOT NULL,
 field TEXT NOT NULL,previous_value TEXT,new_value TEXT,evidence TEXT NOT NULL,created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS buyer_intent_followups(
 id INTEGER PRIMARY KEY,assessment_id INTEGER NOT NULL REFERENCES buyer_intent_assessments(id),action_index INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'Pending',assigned_to INTEGER REFERENCES users(id),due_at TEXT,reason TEXT NOT NULL DEFAULT '',
 version INTEGER NOT NULL DEFAULT 0,UNIQUE(assessment_id,action_index)
);
CREATE TRIGGER IF NOT EXISTS intent_snapshot_immutable BEFORE UPDATE ON buyer_intent_assessments BEGIN SELECT RAISE(ABORT,'Assessments are immutable; analyze a new source version'); END;
CREATE TRIGGER IF NOT EXISTS intent_reviews_immutable BEFORE UPDATE ON buyer_intent_reviews BEGIN SELECT RAISE(ABORT,'Review history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS intent_snapshot_no_delete BEFORE DELETE ON buyer_intent_assessments BEGIN SELECT RAISE(ABORT,'Assessment history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS intent_reviews_no_delete BEFORE DELETE ON buyer_intent_reviews BEGIN SELECT RAISE(ABORT,'Review history is immutable'); END;
