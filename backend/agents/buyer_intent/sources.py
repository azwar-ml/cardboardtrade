"""Read authorized buyer data only; discovery prospects never act as intent inputs."""
import hashlib,json
from fastapi import HTTPException
from .models import Source

def buyer_access(c,buyer_id,user,rfq_id=None):
    if user['role']=='admin':return True
    if not buyer_id:return False
    if user['role']=='supplier_manager':
        if not rfq_id or not c.execute("SELECT 1 FROM sqlite_master WHERE name='buyer_portal_request_staff'").fetchone():
            return False
        return bool(c.execute('''SELECT 1 FROM buyer_portal_request_staff a JOIN buyer_rfq_workflow w ON w.rfq_id=a.rfq_id
                                 WHERE a.rfq_id=? AND a.user_id=? AND w.buyer_id=?''', (rfq_id, user['id'], buyer_id)).fetchone())
    row=c.execute('SELECT am_user_id FROM buyers WHERE id=?',(buyer_id,)).fetchone()
    return bool(row and row['am_user_id']==user['id'])

def load(c,kind,identifier,user):
    buyer_id=None;name='Unknown buyer';structured={};lifecycle=None;review='Unreviewed source'
    if kind=='enquiry':
        row=c.execute('SELECT * FROM enquiries WHERE id=?',(identifier,)).fetchone()
        if not row or (row['subject'] or '').casefold()=='selling request':raise HTTPException(404,'Eligible buyer enquiry not found')
        row=dict(row)
        matches=c.execute('SELECT DISTINCT b.id FROM buyers b JOIN contacts t ON b.id=t.buyer_id WHERE lower(t.email)=lower(?)',(row['email'],)).fetchall()
        buyer_id=matches[0]['id'] if len(matches)==1 else None
        name=row['company'];created=row['received_at'];structured={k:row[k] for k in ('product','quantity','country','subject') if row.get(k)}
        text=json.dumps({'original_message':row['message'],'provided_fields':structured},ensure_ascii=False)
    elif kind=='rfq':
        row=c.execute('SELECT * FROM buyer_rfqs WHERE id=?',(identifier,)).fetchone()
        if not row:raise HTTPException(404,'RFQ not found')
        row=dict(row);name=row['buyer_company'];created=row['created_at']
        state=c.execute('SELECT * FROM buyer_rfq_workflow WHERE rfq_id=?',(identifier,)).fetchone()
        buyer_id=state['buyer_id'] if state else None;lifecycle=state['state'] if state else 'Received'
        if lifecycle=='Closed' or row['status']=='Rejected':
            raise HTTPException(409,'Closed or rejected RFQs are not eligible for intent processing')
        from agents.buyer_rfq.review import effective
        sets=[]
        for extraction in c.execute("SELECT * FROM buyer_rfq_extractions WHERE rfq_id=? AND status NOT IN ('Rejected','Failed') ORDER BY id",(identifier,)):
            data=effective(c,extraction);sets.append({**data,'extraction_id':extraction['id'],'status':extraction['status']})
        review='Approved source requirements' if sets and all(s['status']=='Approved' for s in sets) else 'Unreviewed source requirements'
        replies=[dict(r) for r in c.execute('SELECT r.source_id,r.body,r.created_at FROM buyer_rfq_replies r JOIN buyer_rfq_clarifications q ON r.clarification_id=q.id WHERE q.rfq_id=? ORDER BY r.id',(identifier,))]
        structured={'requirement_sets':sets,'replies':replies,'lifecycle':lifecycle}
        text=json.dumps({'original_message':row['raw_message'],'structured_requirements':structured},ensure_ascii=False)
    elif kind=='buyer_event':
        row=c.execute("SELECT * FROM buyer_events WHERE id=? AND kind='rfq'",(identifier,)).fetchone()
        if not row:raise HTTPException(404,'Recorded buyer RFQ activity not found')
        row=dict(row);buyer_id=row['buyer_id'];created=row['at'];structured={'product':row['line'],'quantity':row['qty'],'historical':True}
        text=json.dumps({'recorded_note':row['note'],'recorded_rfq_fields':structured},ensure_ascii=False)
    elif kind=='buyer_reply':
        row=c.execute("SELECT m.id,m.buyer_id,m.reply_note,m.sent_at,s.created_at FROM sendout_messages m JOIN sendouts s ON m.sendout_id=s.id WHERE m.id=? AND m.status='replied' AND m.reply_note IS NOT NULL",(identifier,)).fetchone()
        if not row:raise HTTPException(404,'Authorized buyer reply note not found')
        row=dict(row);buyer_id=row['buyer_id'];created=row['sent_at'] or row['created_at'];structured={'time_basis':'Original sendout time, not verified reply receipt'};text=row['reply_note']
    else:raise HTTPException(422,'Unsupported source type')
    if buyer_id:
        buyer=c.execute('SELECT name,is_demo FROM buyers WHERE id=?',(buyer_id,)).fetchone()
        if not buyer or buyer['is_demo']:raise HTTPException(404,'Demo or unavailable buyer is not an eligible production source')
        name=buyer['name']
        context=[dict(r) for r in c.execute("SELECT id,company,website FROM buyer_discovery_leads WHERE linked_buyer_id=? AND status='Approved'",(buyer_id,))]
        structured={**structured,'buyer_identity_context':context}
    if not buyer_access(c,buyer_id,user,identifier if kind=='rfq' else None):raise HTTPException(403,'Source belongs to another account or requires Admin linking')
    if len(text.encode('utf-8'))>500000:raise HTTPException(422,'Source exceeds bounded analysis input; split or review it manually')
    payload={'source_type':kind,'source_id':str(identifier),'buyer_id':buyer_id,'buyer_name':name,'created_at':created,'text':text,'structured':structured,'lifecycle':lifecycle,'review_status':review}
    version_row=c.execute('SELECT revision FROM buyer_intent_source_versions WHERE source_type=? AND source_id=?',(kind,str(identifier))).fetchone()
    payload['source_revision']=version_row['revision'] if version_row else 0
    version=hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return Source(**payload,source_version=version)

LOOKUPS=[('enquiry','SELECT id FROM enquiries ORDER BY received_at DESC'),('rfq','SELECT id FROM buyer_rfqs ORDER BY created_at DESC'),('buyer_event',"SELECT id FROM buyer_events WHERE kind='rfq' ORDER BY id DESC"),('buyer_reply',"SELECT id FROM sendout_messages WHERE status='replied' ORDER BY id DESC")]

def eligible(c,user,limit=100):
    out=[]
    for kind,sql in LOOKUPS:
        for row in c.execute(sql+' LIMIT ?', (limit,)).fetchall():
            try:source=load(c,kind,str(row['id']),user)
            except HTTPException:continue
            out.append(source)
            if len(out)>=limit:return out
    return out
