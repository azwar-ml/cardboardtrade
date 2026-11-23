import json,sqlite3
from pathlib import Path
from agents.supplier_discovery.storage import connection,now
from .models import Settings

def migrate():
    with connection() as c:
        statement=''
        for line in Path(__file__).with_name('schema.sql').read_text(encoding='utf-8').splitlines():
            statement+=line+'\n'
            if sqlite3.complete_statement(statement):c.execute(statement);statement=''
        c.execute('INSERT OR IGNORE INTO buyer_intent_settings VALUES(1,?)',(Settings().model_dump_json(),))

def settings(c):return Settings.model_validate_json(c.execute('SELECT payload FROM buyer_intent_settings WHERE id=1').fetchone()[0])

def audit(c,actor,action,aggregate=None,detail=None):
    c.execute('INSERT INTO buyer_audit_log(actor_id,action,aggregate_type,aggregate_id,detail,created_at) VALUES(?,?,?,?,?,?)',(actor,action,'buyer_intent',str(aggregate) if aggregate is not None else None,json.dumps(detail or {}),now()))
