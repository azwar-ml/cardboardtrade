"""Transactional review state and immutable correction revisions."""
import json
import math
from fastapi import HTTPException
from .extraction import RFQExtractionDraft
from agents.supplier_discovery.storage import now

TRANSITIONS={
 'Received':{'Extracting','Closed'}, 'Extracting':{'Needs Review'},
 'Needs Review':{'Extracting','Needs Clarification','Under Review','Closed'},
 'Needs Clarification':{'Needs Review','Closed'},
 'Under Review':{'Needs Review','Needs Clarification','Ready for Matching','Closed'},
 'Ready for Matching':{'Under Review','Closed'}, 'Closed':set()
}

def event(c,rfq,action,actor,detail):
    c.execute('INSERT INTO buyer_rfq_events(rfq_id,event_type,actor_id,detail,created_at) VALUES(?,?,?,?,?)',(rfq,action,actor,json.dumps(detail),now()))

def workflow(c,rfq):
    if not c.execute('SELECT 1 FROM buyer_rfqs WHERE id=?',(rfq,)).fetchone():raise HTTPException(404,'RFQ not found')
    row=c.execute('SELECT * FROM buyer_rfq_workflow WHERE rfq_id=?',(rfq,)).fetchone()
    return dict(row) if row else {'rfq_id':rfq,'state':'Received','buyer_id':None,'version':0}

def transition(c,rfq,target,version,actor,*,continuation=False):
    current=workflow(c,rfq)
    if current['version']!=version:raise HTTPException(409,'RFQ changed; refresh before saving')
    if target not in TRANSITIONS[current['state']]:raise HTTPException(409,'Invalid lifecycle transition')
    if target=='Ready for Matching' and not c.execute("SELECT 1 FROM buyer_rfq_extractions WHERE rfq_id=? AND status='Approved'",(rfq,)).fetchone():raise HTTPException(409,'Approve validated requirements first')
    if target=='Ready for Matching' and c.execute("SELECT 1 FROM buyer_rfq_extractions WHERE rfq_id=? AND status IN ('Review Required','Failed')",(rfq,)).fetchone():raise HTTPException(409,'Review every extraction before matching readiness')
    if target=='Ready for Matching':
        # A buyer must be linked, and it must pass the same target-market check (Gulf, UK, USA, EU) used when linking.
        if not current.get('buyer_id'):raise HTTPException(422,'Link an eligible buyer before matching')
        from agents.buyer_discovery.geography import buyer_row_block
        blocked=buyer_row_block(c,current['buyer_id'])
        if blocked:raise HTTPException(422,blocked)
    if not continuation or target in ('Under Review', 'Ready for Matching', 'Closed'):
        from agents.operations.api import enforce_action
        enforce_action(c, 'rfq_progression', rfq, actor, [version, target])
    c.execute('INSERT OR IGNORE INTO buyer_rfq_workflow(rfq_id) VALUES(?)',(rfq,))
    c.execute('UPDATE buyer_rfq_workflow SET state=?,version=version+1 WHERE rfq_id=?',(target,rfq))
    event(c,rfq,'rfq.state_changed',actor,{'from':current['state'],'to':target})

def effective(c,row):
    revision=c.execute('SELECT * FROM buyer_rfq_revisions WHERE extraction_id=? ORDER BY version DESC LIMIT 1',(row['id'],)).fetchone()
    return {'draft':json.loads(revision['draft_json'] if revision else row['draft_json']), 'rejected':json.loads(revision['rejected']) if revision else [],'version':revision['version'] if revision else 0}

def validate_approval(data):
    draft=RFQExtractionDraft.model_validate(data['draft'])
    items=[item for i,item in enumerate(draft.line_items) if i not in data['rejected']]
    if draft.missing_fields or not items:raise HTTPException(422,'Resolve missing fields and retain at least one valid item')
    for item in items:
        if not math.isfinite(item.quantity or 0) or (item.gsm is not None and not math.isfinite(item.gsm)):
            raise HTTPException(422,'Numeric requirements must be finite')
        if not item.product_name or not item.material or not item.quantity or item.unit not in ('pcs','pieces','sheets','kg','ton','tons','tonnes','boxes'):
            raise HTTPException(422,'Each accepted item requires product, material, positive quantity and supported unit')
