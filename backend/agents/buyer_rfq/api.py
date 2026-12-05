import json
import re
from pathlib import Path
from typing import Optional, Literal
from uuid import uuid4
from email.message import EmailMessage
from fastapi import APIRouter,Cookie,Depends,File,HTTPException,Query,Request,UploadFile,Response
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field,ConfigDict
from core.auth import session_user
from core.roles import BUYER_WORK_ROLES
from agents.supplier_discovery.storage import connection,database_path,now
from agents.supplier_stock_monitor.mail import safe_header
from .extraction import MAX_FILE_BYTES,validate_attachment,attachment_hash,RFQExtractionDraft
from .storage import auto_extract_enquiry,extract_and_persist,intake_enquiry
from .review import workflow,transition,event,effective,validate_approval,TRANSITIONS

def admin(request:Request,cp_session:Optional[str]=Cookie(default=None)):
    with connection() as c:
        row=session_user(c,cp_session,('id','role'))
    if not row:raise HTTPException(401,'Sign in required')
    if row['role'] not in BUYER_WORK_ROLES or (request.method!='GET' and row['role']!='admin'):raise HTTPException(403,'Admin access required')
    return dict(row)

router=APIRouter(prefix='/api/v1/buyer-rfq',dependencies=[Depends(admin)])
class Create(BaseModel):
    source_id:str=Field(min_length=1,max_length=200)
    company:str=Field('',max_length=200)
    email:str=Field('',max_length=200)
    message:str=Field('',max_length=12000)
    enquiry_id:Optional[str]=None
class Correction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    draft:RFQExtractionDraft
    rejected:list[int]=Field(default_factory=list,max_length=2000)
    version:int=Field(ge=0)
    note:str=Field(min_length=3,max_length=2000)
class Decision(BaseModel):
    extraction_id:int
    version:int=Field(ge=0)
    action:Literal['approve','reject']
class StateChange(BaseModel):
    state:str
    version:int=Field(ge=0)
class Link(BaseModel):
    buyer_id:int=Field(ge=1)
    version:int=Field(ge=0)
class Clarification(BaseModel):
    questions:list[str]=Field(default_factory=list,max_length=30)
    version:int=Field(0,ge=0)
class Reply(BaseModel):
    source_id:str=Field(min_length=1,max_length=200)
    body:str=Field(min_length=1,max_length=12000)

@router.get('/settings')
def settings():return {'formats':['csv','xlsx','pdf'],'max_bytes':MAX_FILE_BYTES,'email_mode':'local export only','gemini_enabled':False,'states':list(TRANSITIONS)}
@router.get('/options')
def options():
    with connection() as c:
        from agents.buyer_discovery.geography import buyer_market
        buyers=[]
        for r in c.execute('SELECT id,name,country,is_demo,status FROM buyers ORDER BY name'):
            allowed,reason,_=buyer_market(r['country'])
            buyers.append({'id':r['id'],'name':r['name'],'country':r['country'],'demo':bool(r['is_demo']),'status':r['status'],'eligible':bool(allowed) and not r['is_demo'] and r['status']!='blocked','reason':reason if not allowed else 'Demo buyer: matching needs a genuine buyer' if r['is_demo'] else 'Buyer is blocked' if r['status']=='blocked' else ''})
        return {'buyers':buyers,'enquiries':[dict(r) for r in c.execute('SELECT id,company FROM enquiries ORDER BY received_at DESC LIMIT 100')]}
@router.get('/summary')
def summary():
    with connection() as c:
        total=c.execute('SELECT count(*) FROM buyer_rfqs').fetchone()[0]
        states={r['state']:r['n'] for r in c.execute("SELECT COALESCE(w.state,'Received') state,count(*) n FROM buyer_rfqs r LEFT JOIN buyer_rfq_workflow w ON w.rfq_id=r.id GROUP BY 1")}
        return {'counts':{'total':total,'awaiting_extraction':states.get('Received',0),'awaiting_review':states.get('Needs Review',0),'extraction_failed':c.execute("SELECT count(*) FROM buyer_rfqs WHERE extraction_status='Failed'").fetchone()[0],'approved_requirement_sets':c.execute("SELECT count(*) FROM buyer_rfq_extractions WHERE status='Approved'").fetchone()[0]},'states':states}
@router.get('/rfqs')
def listing(page:int=Query(1,ge=1)):
    with connection() as c:
        rows=c.execute("SELECT r.*,COALESCE(w.state,'Received') lifecycle,w.buyer_id linked_buyer_id FROM buyer_rfqs r LEFT JOIN buyer_rfq_workflow w ON w.rfq_id=r.id ORDER BY r.created_at DESC LIMIT 20 OFFSET ?",((page-1)*20,)).fetchall()
        return {'items':[dict(r) for r in rows],'page':page,'total':c.execute('SELECT count(*) FROM buyer_rfqs').fetchone()[0]}
@router.post('/rfqs')
def create(p:Create,user=Depends(admin)):
    data={'id':p.source_id,'company':p.company,'email':p.email,'message':p.message,'attachments':[]}
    if p.enquiry_id:
        with connection() as c:row=c.execute('SELECT * FROM enquiries WHERE id=?',(p.enquiry_id,)).fetchone()
        if not row:raise HTTPException(404,'Enquiry not found')
        data=dict(row)
    rfq=intake_enquiry(connection,data,user['id'])
    return auto_extract_enquiry(connection,rfq,user['id']) if p.enquiry_id else rfq
@router.get('/rfqs/{rfq_id}')
def detail(rfq_id:str):
    with connection() as c:
        state=workflow(c,rfq_id)
        rows=c.execute('SELECT * FROM buyer_rfq_extractions WHERE rfq_id=? ORDER BY id DESC',(rfq_id,)).fetchall()
        extractions=[]
        for row in rows:
            extractions.append({**dict(row),**effective(c,row),'original':json.loads(row['draft_json']),'history':[dict(r) for r in c.execute('SELECT * FROM buyer_rfq_revisions WHERE extraction_id=? ORDER BY version',(row['id'],))]})
        rfq=dict(c.execute('SELECT * FROM buyer_rfqs WHERE id=?',(rfq_id,)).fetchone())
        duplicates=[dict(r) for r in c.execute('SELECT id,buyer_company FROM buyer_rfqs WHERE id<>? AND (content_hash=? OR (buyer_email<>\'\' AND lower(buyer_email)=lower(?)))',(rfq_id,rfq['content_hash'],rfq['buyer_email']))]
        return {'rfq':rfq,'workflow':state,'transitions':list(TRANSITIONS[state['state']]),'extractions':extractions,'duplicates':duplicates,'events':[dict(r) for r in c.execute('SELECT * FROM buyer_rfq_events WHERE rfq_id=? ORDER BY id DESC',(rfq_id,))],'clarifications':[dict(r) for r in c.execute('SELECT * FROM buyer_rfq_clarifications WHERE rfq_id=? ORDER BY id DESC',(rfq_id,))],'replies':[dict(r) for r in c.execute('SELECT r.* FROM buyer_rfq_replies r JOIN buyer_rfq_clarifications q ON r.clarification_id=q.id WHERE q.rfq_id=?',(rfq_id,))]}

@router.post('/rfqs/{rfq_id}/upload')
def upload(rfq_id:str,file:UploadFile=File(...),user=Depends(admin)):
    # FastAPI runs this synchronous handler in its thread pool, including document parsing.
    content=file.file.read(MAX_FILE_BYTES+1)
    try:kind=validate_attachment(file.filename or '',content)
    except ValueError as exc:raise HTTPException(422,str(exc))
    allowed={'csv':{'text/csv','application/csv','application/vnd.ms-excel','application/octet-stream'},'xlsx':{'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','application/octet-stream'},'pdf':{'application/pdf','application/octet-stream'}}
    if file.content_type not in allowed[kind]:raise HTTPException(422,'MIME type does not match supported format')
    digest=attachment_hash(content)
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');state=workflow(c,rfq_id)
        if c.execute('SELECT 1 FROM buyer_rfq_extractions WHERE rfq_id=? AND attachment_hash=?',(rfq_id,digest)).fetchone():return detail(rfq_id)
        transition(c,rfq_id,'Extracting',state['version'],user['id'])
    name=re.sub(r'[^A-Za-z0-9._ -]','_',Path(file.filename or ('upload.'+kind)).name)[:180]
    directory=database_path().parent/'files'/'rfqs'
    directory.mkdir(parents=True,exist_ok=True)
    target=directory/(digest+'.'+kind)
    if not target.exists():
        with target.open('xb') as handle:handle.write(content)
    try:
        extract_and_persist(connection,rfq_id,name,content)
    except Exception:
        with connection() as c:
            c.execute("UPDATE buyer_rfqs SET extraction_status='Failed' WHERE id=?",(rfq_id,))
            event(c,rfq_id,'rfq.extraction_failed',user['id'],{'source':name})
        raise HTTPException(422,'Parsing failed; original retained for review')
    finally:
        with connection() as c:
            state=workflow(c,rfq_id)
            if state['state']=='Extracting':transition(c,rfq_id,'Needs Review',state['version'],user['id'],continuation=True)
    return detail(rfq_id)

@router.get('/rfqs/{rfq_id}/extractions/{extraction_id}/source')
def source(rfq_id:str,extraction_id:int):
    with connection() as c:
        workflow(c,rfq_id)
        row=c.execute('SELECT attachment_hash,attachment_name FROM buyer_rfq_extractions WHERE id=? AND rfq_id=?',(extraction_id,rfq_id)).fetchone()
    if not row:raise HTTPException(404,'Extraction not found')
    suffix=Path(row['attachment_name']).suffix.lower()
    if suffix not in ('.csv','.xlsx','.pdf') or not re.fullmatch('[a-f0-9]{64}',row['attachment_hash']):raise HTTPException(404,'Source unavailable')
    path=database_path().parent/'files'/'rfqs'/(row['attachment_hash']+suffix)
    if not path.is_file():raise HTTPException(404,'Original source not in secure storage')
    return FileResponse(path,filename=row['attachment_name'])

@router.patch('/rfqs/{rfq_id}/extractions/{extraction_id}')
def correct(rfq_id:str,extraction_id:int,p:Correction,user=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');state=workflow(c,rfq_id)
        if state['state'] not in ('Needs Review','Needs Clarification','Under Review'):raise HTTPException(409,'Return to review before correcting')
        row=c.execute('SELECT * FROM buyer_rfq_extractions WHERE id=? AND rfq_id=?',(extraction_id,rfq_id)).fetchone()
        if not row:raise HTTPException(404,'Extraction not found')
        current=effective(c,row)
        if p.version!=current['version']:raise HTTPException(409,'Extraction changed; refresh')
        if any(i<0 or i>=len(p.draft.line_items) for i in p.rejected):raise HTTPException(422,'Invalid rejected item index')
        c.execute('INSERT INTO buyer_rfq_revisions(extraction_id,version,draft_json,rejected,note,actor_id,created_at) VALUES(?,?,?,?,?,?,?)',(extraction_id,p.version+1,p.draft.model_dump_json(),json.dumps(sorted(set(p.rejected))),p.note,user['id'],now()))
        c.execute("UPDATE buyer_rfq_extractions SET status='Review Required',updated_at=? WHERE id=?",(now(),extraction_id))
        event(c,rfq_id,'rfq.extraction_corrected',user['id'],{'extraction_id':extraction_id,'version':p.version+1,'note':p.note})
    return detail(rfq_id)
@router.post('/rfqs/{rfq_id}/decision')
def decide(rfq_id:str,p:Decision,user=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');state=workflow(c,rfq_id)
        if state['state'] not in ('Needs Review','Under Review'):raise HTTPException(409,'RFQ is not in review')
        row=c.execute('SELECT * FROM buyer_rfq_extractions WHERE id=? AND rfq_id=?',(p.extraction_id,rfq_id)).fetchone()
        if not row:raise HTTPException(404,'Extraction not found')
        data=effective(c,row)
        if p.version!=data['version']:raise HTTPException(409,'Extraction changed; refresh')
        desired='Approved' if p.action=='approve' else 'Rejected'
        if row['status']==desired:return detail(rfq_id)
        if p.action=='approve':validate_approval(data)
        from agents.operations.api import enforce_action
        enforce_action(c, 'rfq_progression', rfq_id, user['id'],
                       [state['version'], p.extraction_id, p.version, row['status'], p.action])
        c.execute('UPDATE buyer_rfq_extractions SET status=? WHERE id=?',('Approved' if p.action=='approve' else 'Rejected',p.extraction_id))
        event(c,rfq_id,'rfq.extraction_'+p.action,user['id'],{'extraction_id':p.extraction_id,'version':p.version})
    return detail(rfq_id)
@router.post('/rfqs/{rfq_id}/state')
def state_change(rfq_id:str,p:StateChange,user=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        transition(c,rfq_id,p.state,p.version,user['id'])
    return detail(rfq_id)
@router.post('/rfqs/{rfq_id}/buyer')
def link(rfq_id:str,p:Link,user=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');state=workflow(c,rfq_id)
        if state['version']!=p.version:raise HTTPException(409,'RFQ changed; refresh')
        if not c.execute('SELECT 1 FROM buyers WHERE id=?',(p.buyer_id,)).fetchone():raise HTTPException(404,'Buyer not found')
        from agents.buyer_discovery.geography import buyer_row_block
        blocked=buyer_row_block(c,p.buyer_id)
        if blocked:raise HTTPException(422,blocked)
        c.execute('INSERT OR IGNORE INTO buyer_rfq_workflow(rfq_id) VALUES(?)',(rfq_id,))
        c.execute('UPDATE buyer_rfq_workflow SET buyer_id=?,version=version+1 WHERE rfq_id=?',(p.buyer_id,rfq_id))
        event(c,rfq_id,'rfq.buyer_linked',user['id'],{'buyer_id':p.buyer_id})
    return detail(rfq_id)

@router.post('/rfqs/{rfq_id}/clarifications')
def draft_clarification(rfq_id:str,p:Clarification,user=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');state=workflow(c,rfq_id)
        if state['state'] not in ('Needs Review','Needs Clarification','Under Review'):raise HTTPException(409,'Review requirements before clarification')
        questions=[q.strip() for q in p.questions if q.strip()]
        if not questions:
            for row in c.execute('SELECT * FROM buyer_rfq_extractions WHERE rfq_id=?',(rfq_id,)):
                data=effective(c,row)
                questions.extend('Please confirm '+field for field in data['draft']['missing_fields'])
        questions=list(dict.fromkeys(questions))
        if not questions or any(len(q)>1000 for q in questions):raise HTTPException(422,'Provide at least one bounded clarification question')
        from agents.operations.api import enforce_action
        from agents.buyer_matching.storage import digest
        enforce_action(c, 'rfq_progression', rfq_id, user['id'],
                       [state['version'], 'draft clarification', digest(questions)])
        existing=c.execute("SELECT id FROM buyer_rfq_clarifications WHERE rfq_id=? AND questions=? AND status='Draft'",(rfq_id,json.dumps(questions))).fetchone()
        if not existing:
            cid=c.execute('INSERT INTO buyer_rfq_clarifications(rfq_id,questions,created_at) VALUES(?,?,?)',(rfq_id,json.dumps(questions),now())).lastrowid
            event(c,rfq_id,'rfq.clarification_drafted',user['id'],{'id':cid,'questions':questions})
        if state['state']!='Needs Clarification':transition(c,rfq_id,'Needs Clarification',state['version'],user['id'],continuation=True)
    return detail(rfq_id)
@router.post('/rfqs/{rfq_id}/clarifications/{cid}/{action}')
def clarification_action(rfq_id:str,cid:int,action:Literal['edit','approve','local'],p:Clarification,user=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');workflow(c,rfq_id)
        row=c.execute('SELECT * FROM buyer_rfq_clarifications WHERE id=? AND rfq_id=?',(cid,rfq_id)).fetchone()
        if not row:raise HTTPException(404,'Clarification not found')
        if row['version']!=p.version:raise HTTPException(409,'Draft changed; refresh')
        if action in ('edit','approve') and row['status']!='Draft':raise HTTPException(409,'Only drafts can be edited or approved')
        questions=[q.strip() for q in p.questions if q.strip()] if action=='edit' else json.loads(row['questions'])
        if not questions or any(len(q)>1000 for q in questions):raise HTTPException(422,'Questions required')
        status='Draft' if action=='edit' else 'Approved' if action=='approve' else 'Local Outbox'
        if action=='local':
            if row['status']!='Approved':raise HTTPException(409,'Approve draft before local export')
            rfq=c.execute('SELECT * FROM buyer_rfqs WHERE id=?',(rfq_id,)).fetchone()
            doc=EmailMessage();doc['Subject']=safe_header('Clarification '+rfq_id);doc['To']=safe_header(rfq['buyer_email']);doc['From']='rfq@cardboardpackage.com'
            doc.set_content('\n'.join(questions))
            folder=database_path().parent/'outbox'/'buyer-rfq';folder.mkdir(parents=True,exist_ok=True)
            with (folder/(str(cid)+'.eml')).open('wb') as handle:handle.write(doc.as_bytes())
        c.execute('UPDATE buyer_rfq_clarifications SET questions=?,status=?,version=version+1 WHERE id=?',(json.dumps(questions),status,cid))
        event(c,rfq_id,'rfq.clarification_'+action,user['id'],{'id':cid,'before':dict(row),'questions':questions,'status':status})
    return detail(rfq_id)
@router.post('/rfqs/{rfq_id}/clarifications/{cid}/reply/capture')
def reply(rfq_id:str,cid:int,p:Reply,user=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');state=workflow(c,rfq_id)
        row=c.execute('SELECT * FROM buyer_rfq_clarifications WHERE id=? AND rfq_id=?',(cid,rfq_id)).fetchone()
        if not row:raise HTTPException(404,'Clarification not found')
        if c.execute('SELECT 1 FROM buyer_rfq_replies WHERE source_id=?',(p.source_id,)).fetchone():raise HTTPException(409,'Reply source already associated')
        if row['status'] not in ('Approved','Local Outbox'):raise HTTPException(409,'Reply requires an approved clarification')
        from agents.operations.api import enforce_action
        from agents.buyer_matching.storage import digest
        enforce_action(c, 'rfq_progression', rfq_id, user['id'],
                       [state['version'], cid, row['version'], 'capture reply', digest([p.source_id, p.body])])
        c.execute('INSERT INTO buyer_rfq_replies(clarification_id,source_id,body,actor_id,created_at) VALUES(?,?,?,?,?)',(cid,p.source_id,p.body,user['id'],now()))
        c.execute("UPDATE buyer_rfq_clarifications SET status='Replied',version=version+1 WHERE id=?",(cid,))
        event(c,rfq_id,'rfq.reply_associated',user['id'],{'clarification_id':cid,'source_id':p.source_id})
        if state['state']=='Needs Clarification':transition(c,rfq_id,'Needs Review',state['version'],user['id'],continuation=True)
    return detail(rfq_id)
