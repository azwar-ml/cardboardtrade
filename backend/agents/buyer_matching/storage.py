import json,hashlib,sqlite3
from pathlib import Path
from agents.supplier_discovery.storage import connection,now
from .models import Settings

def dump(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,default=str)
def digest(v):return hashlib.sha256(dump(v).encode()).hexdigest()
def migrate():
    with connection() as c:
        statement=''
        for line in Path(__file__).with_name('schema.sql').read_text().splitlines():
            statement+=line+'\n'
            if sqlite3.complete_statement(statement):c.execute(statement);statement=''
        c.execute('INSERT OR IGNORE INTO buyer_match_settings VALUES(1,?)',(Settings().model_dump_json(),))
def settings(c):return Settings.model_validate_json(c.execute('SELECT payload FROM buyer_match_settings WHERE id=1').fetchone()[0])
def audit(c,user,action,id=None,detail=None):
    c.execute("INSERT INTO buyer_audit_log(actor_id,action,aggregate_type,aggregate_id,detail,created_at) VALUES(?,?,'buyer_matching',?,?,?)",(user,action,str(id) if id else None,dump(detail or {}),now()))
def event(c,kind,id,payload,actor):
    from buyer_foundation.events import BuyerWorkflowEvent
    e=BuyerWorkflowEvent(event_type=kind,aggregate_type='buyer_matching',aggregate_id=str(id),idempotency_key=kind+':'+str(id),actor_id=actor,payload=payload)
    c.execute('INSERT OR IGNORE INTO buyer_workflow_events(event_id,event_type,aggregate_type,aggregate_id,idempotency_key,occurred_at,actor_id,payload,requires_review) VALUES(?,?,?,?,?,?,?,?,1)',(e.event_id,e.event_type.value,e.aggregate_type,e.aggregate_id,e.idempotency_key,e.occurred_at.isoformat(),actor,dump(payload)))
