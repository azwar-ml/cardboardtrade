import datetime as dt,json
from typing import Literal,Optional
from fastapi import APIRouter,Depends,Cookie,HTTPException,BackgroundTasks,Query,Request
from pydantic import Field
from buyer_foundation.permissions import can_perform,BuyerAction
from .models import Strict,Settings,Handoff
from .storage import connection,now,settings as config,audit
from .sources import load,eligible,buyer_access
from .service import enqueue,run,describe,stale,reviewed
from . import ai

from core.auth import require_console
from core.roles import BUYER_WORK_ROLES
def user(request:Request,cp_session:Optional[str]=Cookie(None)):
    actor=require_console(request,cp_session,BUYER_WORK_ROLES)
    with connection() as c:
        row=c.execute('SELECT id,name,role FROM users WHERE id=? AND active=1',(actor['id'],)).fetchone()
    if not row:raise HTTPException(401,'Session expired')
    if not can_perform(row['role'],BuyerAction.READ):raise HTTPException(403,'Buyer read permission required')
    return dict(row)
def reviewer(u=Depends(user)):
    if not can_perform(u['role'],BuyerAction.REVIEW):raise HTTPException(403,'Review permission required')
    return u
def admin(u=Depends(user)):
    if u['role']!='admin':raise HTTPException(403,'Admin settings permission required')
    return u
router=APIRouter(prefix='/api/v1/buyer-intent',dependencies=[Depends(user)])
class Input(Strict):
    source_type:Literal['enquiry','rfq','buyer_event','buyer_reply']
    source_id:str=Field(min_length=1,max_length=200)
class Analyze(Strict):
    sources:list[Input]=Field(min_length=1,max_length=25)
    use_ai:bool=False
class Review(Strict):
    action:Literal['Approved','Rejected','Reopened']
    reason:str=Field(min_length=3,max_length=2000)
    review_version:int=Field(ge=0)
class Priority(Strict):
    value:int=Field(ge=0,le=100)
    reason:str=Field(min_length=3,max_length=2000)
    review_version:int=Field(ge=0)
class Followup(Strict):
    status:Literal['Reviewed','Dismissed','Deferred']
    reason:str=Field(min_length=3,max_length=2000)
    version:int=Field(ge=0)
    due_at:Optional[dt.datetime]=None
    assigned_to:Optional[int]=None

def get_assessment(c,id,u):
    row=c.execute('SELECT * FROM buyer_intent_assessments WHERE id=?',(id,)).fetchone()
    if not row:raise HTTPException(404,'Assessment not found')
    return describe(c,row,u)
def review_version(c,id):return c.execute('SELECT COALESCE(max(id),0) FROM buyer_intent_reviews WHERE assessment_id=?',(id,)).fetchone()[0]
def current_only(c,data):
    if data['stale']:raise HTTPException(409,'Source or policy changed; analyze the current version first')
    if c.execute('SELECT 1 FROM buyer_intent_assessments WHERE source_type=? AND source_id=? AND id>?',(data['source_type'],data['source_id'],data['id'])).fetchone():raise HTTPException(409,'A newer assessment exists')

def list_data(c,u,q='',status='',category='',opportunities=False):
    rows=c.execute('SELECT a.* FROM buyer_intent_assessments a WHERE NOT EXISTS(SELECT 1 FROM buyer_intent_assessments n WHERE n.source_type=a.source_type AND n.source_id=a.source_id AND n.id>a.id) ORDER BY a.id DESC').fetchall()
    out=[]
    for row in rows:
        if not buyer_access(c,row['buyer_id'],u):continue
        data=describe(c,row,u)
        if opportunities and (not data['opportunity'] or data['review_status']=='Rejected' or data['stale']):continue
        if status and data['review_status']!=status:continue
        if category and category not in data['payload']['intent_categories']:continue
        if q and q.casefold() not in (data['source_snapshot']['buyer_name']+' '+data['source_id']+' '+json.dumps(data['payload']['intent_categories'])).casefold():continue
        out.append(data)
    return out

@router.get('/summary')
def summary(u=Depends(user)):
    with connection() as c:
        data=list_data(c,u);cfg=config(c)
        fresh=[d for d in data if not d['stale'] and d['review_status']!='Rejected']
        opportunities=[d for d in fresh if d['opportunity']]
        followups=sum(c.execute("SELECT count(*) FROM buyer_intent_followups WHERE assessment_id=? AND status IN ('Pending','Deferred')",(d['id'],)).fetchone()[0] for d in fresh)
        total=c.execute('SELECT count(*) FROM buyer_intent_assessments').fetchone()[0] if u['role']=='admin' else len(data)
        last=c.execute("SELECT finished_at FROM buyer_intent_jobs WHERE status='Completed' ORDER BY id DESC LIMIT 1").fetchone() if u['role']=='admin' else None
        return {'total_processed':total,'latest_signals':len(data),'active_opportunities':len(opportunities),'high_priority_reviews':sum(d['effective_priority']>=cfg.high_priority_threshold and d['review_status']=='Pending Review' for d in fresh),'missing_information_cases':sum(bool(d['payload']['missing_fields']) for d in fresh),'followups_requiring_attention':followups,'stale_signals':sum(d['stale'] for d in data),'last_successful_analysis':last[0] if last else None,'priority_distribution':{'high':sum(d['effective_priority']>=cfg.high_priority_threshold for d in opportunities),'standard':sum(d['effective_priority']<cfg.high_priority_threshold for d in opportunities)},'provider':{'configured':ai.configured(),'authorized':ai.authorized(),'fallback':'Evidence-based deterministic rules'},'eligible_sources':len(eligible(c,u,100))}

@router.get('/sources')
def sources(u=Depends(user)):
    with connection() as c:return {'items':[{'source_type':s.source_type,'source_id':s.source_id,'source_version':s.source_version,'buyer_name':s.buyer_name,'buyer_id':s.buyer_id,'created_at':s.created_at,'review_status':s.review_status} for s in eligible(c,u,100)]}
@router.post('/analyze',status_code=202)
def analyze(p:Analyze,background:BackgroundTasks,u=Depends(reviewer)):
    with connection() as c:
        cfg=config(c)
        if len(p.sources)>cfg.analysis_limit:raise HTTPException(422,'Selection exceeds configured analysis limit')
        for s in p.sources:load(c,s.source_type,s.source_id,u)
    jobs=[enqueue(s.source_type,s.source_id,u,p.use_ai) for s in p.sources]
    for job in jobs:
        if job['status']=='Queued':background.add_task(run,job['id'])
    return {'jobs':[{'id':j['id'],'status':j['status'],'source_version':j['source_version']} for j in jobs]}
@router.get('/signals')
@router.get('/opportunities')
def signals(request:Request,q:str=Query('',max_length=200),status:str='',category:str='',page:int=Query(1,ge=1),sort:Literal['newest','priority']='newest',u=Depends(user)):
    with connection() as c:data=list_data(c,u,q,status,category,request.url.path.endswith('/opportunities'))
    if sort=='priority':data.sort(key=lambda d:d['effective_priority'],reverse=True)
    return {'items':data[(page-1)*20:page*20],'total':len(data),'page':page}
@router.get('/signals/{id}')
def detail(id:int,u=Depends(user)):
    with connection() as c:
        data=get_assessment(c,id,u);data['review_version']=review_version(c,id)
        data['reviews']=[dict(r) for r in c.execute('SELECT * FROM buyer_intent_reviews WHERE assessment_id=? ORDER BY id DESC',(id,))]
        data['changes']=[dict(r) for r in c.execute('SELECT * FROM buyer_intent_changes WHERE assessment_id=?',(id,))]
        data['followups']=[{**dict(r),'recommendation':data['payload']['recommended_actions'][r['action_index']]} for r in c.execute('SELECT * FROM buyer_intent_followups WHERE assessment_id=?',(id,))]
        return data
@router.post('/signals/{id}/review')
def review(id:int,p:Review,u=Depends(reviewer)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');data=get_assessment(c,id,u);current_only(c,data)
        if review_version(c,id)!=p.review_version:raise HTTPException(409,'Review changed; refresh')
        c.execute('INSERT INTO buyer_intent_reviews(assessment_id,action,reason,actor_id,created_at) VALUES(?,?,?,?,?)',(id,p.action,p.reason,u['id'],now()));audit(c,u['id'],'Intent '+p.action,id,{'reason':p.reason})
    return detail(id,u)
@router.post('/signals/{id}/priority')
def priority(id:int,p:Priority,u=Depends(reviewer)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');data=get_assessment(c,id,u);current_only(c,data)
        if review_version(c,id)!=p.review_version:raise HTTPException(409,'Review changed; refresh')
        c.execute('INSERT INTO buyer_intent_reviews(assessment_id,action,reason,actor_id,priority_override,created_at) VALUES(?,?,?,?,?,?)',(id,'Priority override',p.reason,u['id'],p.value,now()));audit(c,u['id'],'Intent priority override',id,{'reason':p.reason,'priority':p.value})
    return detail(id,u)
@router.get('/changes')
def changes(u=Depends(user)):
    with connection() as c:
        visible={d['id'] for d in list_data(c,u)}
        return {'items':[dict(r) for r in c.execute('SELECT h.*,j.actor_id AS detected_by FROM buyer_intent_changes h JOIN buyer_intent_assessments a ON a.id=h.assessment_id JOIN buyer_intent_jobs j ON j.id=a.job_id ORDER BY h.id DESC LIMIT 200') if r['assessment_id'] in visible]}
@router.get('/followups')
def followups(u=Depends(user)):
    with connection() as c:
        data=list_data(c,u);out=[]
        for a in data:
            if a['review_status']=='Rejected':continue
            for r in c.execute('SELECT * FROM buyer_intent_followups WHERE assessment_id=?',(a['id'],)):
                out.append({**dict(r),'buyer':a['source_snapshot']['buyer_name'],'source_type':a['source_type'],'source_id':a['source_id'],'stale':a['stale'],'recommendation':a['payload']['recommended_actions'][r['action_index']]})
        return {'items':out}
@router.post('/followups/{id}')
def followup(id:int,p:Followup,u=Depends(reviewer)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT * FROM buyer_intent_followups WHERE id=?',(id,)).fetchone()
        if not row:raise HTTPException(404,'Recommendation not found')
        data=get_assessment(c,row['assessment_id'],u);current_only(c,data)
        if data['review_status']=='Rejected':raise HTTPException(409,'Reopen the rejected assessment before follow-up handling')
        if row['version']!=p.version:raise HTTPException(409,'Recommendation changed; refresh')
        if p.status=='Deferred' and (not p.due_at or p.due_at.tzinfo is None or p.due_at<=dt.datetime.now(dt.timezone.utc)):raise HTTPException(422,'Deferral needs an explicit future timezone-aware date')
        if p.assigned_to:
            target=c.execute('SELECT 1 FROM users WHERE id=? AND active=1',(p.assigned_to,)).fetchone()
            if not target or (u['role']!='admin' and p.assigned_to!=u['id']):raise HTTPException(403,'Assignment not permitted')
        c.execute('UPDATE buyer_intent_followups SET status=?,due_at=?,assigned_to=?,reason=?,version=version+1 WHERE id=?',(p.status,p.due_at.isoformat() if p.due_at else row['due_at'],p.assigned_to,p.reason,id));audit(c,u['id'],'Intent follow-up '+p.status,row['assessment_id'],{'followup_id':id,'reason':p.reason,'assigned_to':p.assigned_to})
    return {'status':p.status}
@router.post('/signals/{id}/clarification')
def clarification(id:int,u=Depends(admin)):
    with connection() as c:
        data=get_assessment(c,id,u);current_only(c,data)
        if data['source_type']!='rfq' or data['review_status']!='Approved':raise HTTPException(409,'Approved current RFQ assessment required')
        questions=['Please confirm '+f.replace('_',' ') for f in data['payload']['missing_fields']]
    if not questions:raise HTTPException(422,'No missing fields to clarify')
    from agents.buyer_rfq.api import draft_clarification,Clarification
    result=draft_clarification(data['source_id'],Clarification(questions=questions),u)
    with connection() as c:audit(c,u['id'],'Intent linked RFQ clarification',id,{'rfq_id':data['source_id']})
    return {'rfq_id':data['source_id'],'status':'Draft created through RFQ Triage','clarifications':result['clarifications']}
@router.get('/signals/{id}/handoff')
def handoff(id:int,u=Depends(user)):
    with connection() as c:
        data=get_assessment(c,id,u);current_only(c,data)
        if data['review_status']!='Approved' or data['payload']['missing_fields'] or data['payload']['ambiguities']:raise HTTPException(409,'Approve complete, unambiguous requirements before future matching handoff')
        if data['source_type']=='rfq' and data['source_snapshot']['review_status']!='Approved source requirements':raise HTTPException(409,'RFQ Triage must approve the source requirement sets first')
        return Handoff(assessment_id=id,source_type=data['source_type'],source_id=data['source_id'],source_version=data['source_version'],buyer_id=data['buyer_id'],requirements=data['payload']['extracted_requirements'])
@router.get('/jobs')
def jobs(u=Depends(user)):
    with connection() as c:
        rows=c.execute('SELECT * FROM buyer_intent_jobs ORDER BY id DESC LIMIT 100').fetchall()
        return {'items':[{k:r[k] for k in ('id','source_type','source_id','source_version','status','stage','attempt','ai_status','error','created_at','finished_at')} for r in rows if buyer_access(c,json.loads(r['snapshot'])['buyer_id'],u)]}
@router.post('/jobs/{id}/retry')
def retry(id:int,background:BackgroundTasks,u=Depends(reviewer)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT * FROM buyer_intent_jobs WHERE id=?',(id,)).fetchone()
        if not row:raise HTTPException(404,'Job not found')
        source=load(c,row['source_type'],row['source_id'],u)
        if source.source_version!=row['source_version']:raise HTTPException(409,'Source changed; analyze current version')
        if row['status']!='Failed' or row['attempt']>=2:raise HTTPException(409,'Only failed jobs with fewer than two attempts may retry')
        c.execute("UPDATE buyer_intent_jobs SET status='Queued',stage='Queued for deterministic retry',error=NULL,use_ai=0 WHERE id=?",(id,));audit(c,u['id'],'Intent retry queued',id)
    background.add_task(run,id);return {'id':id,'status':'Queued'}
@router.get('/activity')
def activity(u=Depends(user)):
    with connection() as c:return {'items':[dict(r) for r in c.execute("SELECT * FROM buyer_audit_log WHERE aggregate_type='buyer_intent' ORDER BY id DESC LIMIT 200") if u['role']=='admin' or r['actor_id']==u['id']]}
@router.get('/settings')
def settings(u=Depends(user)):
    with connection() as c:
        return {'settings':config(c),'ai_configured':ai.configured(),'ai_authorized':ai.authorized(),'internal_tasks_supported':False,'users':[dict(r) for r in c.execute('SELECT id,name FROM users WHERE active=1')],'permissions':{'configure':u['role']=='admin','review':can_perform(u['role'],BuyerAction.REVIEW)},'rules_note':'Priority is operational review urgency, never purchase likelihood. Core completeness measures seven requirement fields. No commercial value is calculated.'}
@router.post('/settings')
def save_settings(p:Settings,u=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        from agents.operations.api import enforce_configuration
        enforce_configuration(c, 'buyer-intent', u['id'], c.execute('SELECT * FROM buyer_intent_settings WHERE id=1').fetchone(), p.model_dump(mode='json'))
        c.execute('UPDATE buyer_intent_settings SET payload=? WHERE id=1',(p.model_dump_json(),));audit(c,u['id'],'Intent settings saved',None,p.model_dump())
    return settings(u)
