import asyncio, json, sqlite3
from typing import Optional, Literal
from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from .storage import connection, migrate, now, decoded, save_lead
from .workflow import execute, live_enabled
from .providers import searxng_endpoint
from .candidates import from_evidence
from .management import Settings
from agents.supplier_discovery.providers import configuration as provider_configuration, usage_status as provider_usage

from core.auth import session_user
from core.roles import BUYER_WORK_ROLES
def admin(request:Request, cp_session:Optional[str]=Cookie(default=None)):
    if not cp_session: raise HTTPException(401,'Sign in required')
    with connection() as c: u=session_user(c,cp_session,('id','email','role'))
    if not u: raise HTTPException(401,'Session expired')
    if u['role'] not in BUYER_WORK_ROLES or (request.method!='GET' and u['role']!='admin'): raise HTTPException(403,'Admin access required')
    return dict(u)
router=APIRouter(prefix='/api/v1/buyer-discovery',dependencies=[Depends(admin)])
class Research(Settings):
    seed_urls:list[str]=Field(default_factory=list,max_length=20)
    mode:Literal['automatic','seeds']='automatic'
    authorization_confirmed:bool=False
class Review(BaseModel):
    action:Literal['approve','reject','duplicate','reopen']; linked_buyer_id:Optional[int]=Field(None,ge=1); note:str=Field('',max_length=2000)
    expected_updated_at:Optional[str]=None
@router.get('/summary')
def summary():
    with connection() as c:
        counts={s:c.execute('SELECT count(*) FROM buyer_discovery_leads WHERE status=?',(s,)).fetchone()[0] for s in ('Pending Review','Approved','Rejected','Duplicate')}; total=c.execute('SELECT count(*) FROM buyer_discovery_leads').fetchone()[0]; job_count=c.execute('SELECT count(*) FROM buyer_discovery_jobs').fetchone()[0]; last=c.execute('SELECT * FROM buyer_discovery_jobs ORDER BY id DESC LIMIT 1').fetchone(); sched=c.execute('SELECT * FROM buyer_discovery_schedule WHERE id=1').fetchone()
    config = provider_configuration()
    usage = provider_usage()
    reason = 'Buyer automation is disabled by default; explicit Admin authorization is required.'
    if config['setup_errors']:
        reason = '; '.join(config['setup_errors'])
    elif usage.get('paused_reason'):
        reason = usage['paused_reason']
    from .control import blockers
    scope={**Settings().model_dump(),**decoded(sched)['filters']}
    reasons=blockers(scope)
    searxng=scope.get('provider')=='searxng'
    configured=bool(searxng_endpoint()) if searxng else config['search_configured']
    with connection() as c:
        new=c.execute("SELECT count(*) FROM buyer_discovery_leads WHERE julianday(discovered_at)>=julianday('now','-7 days')").fetchone()[0]
        success=c.execute("SELECT finished_at FROM buyer_discovery_jobs WHERE status LIKE 'Completed%' ORDER BY id DESC LIMIT 1").fetchone()
        active=c.execute("SELECT * FROM buyer_discovery_jobs WHERE status IN ('Queued','Running') LIMIT 1").fetchone()
    return {'total':total,'counts':counts,'new_leads':new,'last_successful_research':success[0] if success else None,'active_job':decoded(active) if active else None,'blockers':reasons,'live_enabled':live_enabled(),'jobs':job_count,'latest_job':decoded(last) if last else None,'schedule':decoded(sched),
            'provider':{'search_provider':'searxng' if searxng else config['search_provider'],'configured':configured,'automatic_ready':configured and not reasons if searxng else config['automatic_ready'],
                        'source_policy':scope['source_policy'],'reason':'; '.join(reasons) if reasons else 'Research configured; explicit per-run confirmation required','usage':{'used':usage['used'],'limit':usage['limit'],'reserved':usage['reserved']}},
            'status':'Running' if active else 'Provider unavailable' if not configured else 'Live execution disabled' if not live_enabled() else 'Configuration blocked' if reasons else 'Research configured'}
@router.get('/leads')
def leads(q:str=Query('',max_length=200),status:str='',country:str='',industry:str='',page:int=Query(1,ge=1),sort:Literal['newest','company','status']='newest'):
    with connection() as c:
        where=['1=1']; args=[]
        if q: where.append('(company LIKE ? OR industry LIKE ? OR city LIKE ?)'); args += ['%'+q+'%']*3
        if country: where.append('country=? COLLATE NOCASE'); args.append(country)
        if industry: where.append('industry LIKE ?'); args.append('%'+industry+'%')
        if status: where.append('status=?'); args.append(status)
        order={'newest':'id DESC','company':'company COLLATE NOCASE,id','status':'status,id DESC'}[sort]
        clause=' AND '.join(where); total=c.execute('SELECT count(*) FROM buyer_discovery_leads WHERE '+clause,args).fetchone()[0]; rows=c.execute('SELECT * FROM buyer_discovery_leads WHERE '+clause+' ORDER BY '+order+' LIMIT 20 OFFSET ?',args+[(page-1)*20]).fetchall()
    return {'items':[decoded(r) for r in rows],'total':total,'page':page}
@router.get('/jobs')
def jobs():
    with connection() as c:
        rows=c.execute('SELECT j.*,r.payload report FROM buyer_discovery_jobs j LEFT JOIN buyer_discovery_job_reports r ON r.job_id=j.id ORDER BY j.id DESC LIMIT 100').fetchall()
    return {'items':[{**decoded(r),'report':json.loads(r['report']) if r['report'] else None} for r in rows]}

@router.get('/leads/{lead_id}')
def lead_detail(lead_id:int):
    with connection() as c:
        row=c.execute('SELECT * FROM buyer_discovery_leads WHERE id=?',(lead_id,)).fetchone()
        if not row:raise HTTPException(404,'Lead not found')
        return {'lead':decoded(row),'sources':[{**dict(r),'evidence':json.loads(r['evidence'])} for r in c.execute('SELECT * FROM buyer_discovery_sources WHERE lead_id=?',(lead_id,))],'activity':[dict(r) for r in c.execute('SELECT * FROM buyer_discovery_activity WHERE lead_id=? ORDER BY id DESC',(lead_id,))]}

@router.post('/preview')
def preflight(p:Research):
    from .control import preview
    result=preview(p.model_dump())
    with connection() as c:
        if c.execute("SELECT 1 FROM buyer_discovery_jobs WHERE status IN ('Queued','Running')").fetchone():result['blockers'].append('Another buyer job is active')
    return result
@router.post('/jobs',status_code=202)
def start(p:Research,background:BackgroundTasks,user=Depends(admin)):
    if not live_enabled(): raise HTTPException(403,'Live buyer research is disabled until explicitly authorized')
    from .control import blockers
    reasons=blockers(p.model_dump())
    if reasons:raise HTTPException(409,'; '.join(reasons))
    if not p.authorization_confirmed:raise HTTPException(403,'Confirm the displayed scope and maximum allowance before running research')
    if p.mode=='seeds' and not p.seed_urls: raise HTTPException(422,'Authorized public seed URLs are required')
    with connection() as c:
        try: jid=c.execute('INSERT INTO buyer_discovery_jobs(trigger_type,actor,status,stage,filters,created_at) VALUES(?,?,?,?,?,?)',('Manual',user['email'],'Queued','Queued',p.model_dump_json(),now())).lastrowid
        except sqlite3.IntegrityError: raise HTTPException(409,'A buyer discovery job is already active')
    background.add_task(run_job,jid,p.model_dump()); return {'id':jid,'status':'Queued'}
@router.post('/leads/{lead_id}/review')
def review(lead_id:int,p:Review,user=Depends(admin)):
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute('SELECT * FROM buyer_discovery_leads WHERE id=?',(lead_id,)).fetchone()
        if not r: raise HTTPException(404,'Lead not found')
        if p.action=='approve':
            from .geography import buyer_market
            allowed, reason, _ = buyer_market(r['country'])
            if not allowed: raise HTTPException(422,reason)
        if p.expected_updated_at and r['updated_at']!=p.expected_updated_at:raise HTTPException(409,'Lead changed; refresh before reviewing')
        if p.linked_buyer_id and p.action!='approve':raise HTTPException(422,'Linking requires an explicit approval decision')
        if p.action=='approve' and p.linked_buyer_id and not c.execute('SELECT 1 FROM buyers WHERE id=?',(p.linked_buyer_id,)).fetchone(): raise HTTPException(404,'Buyer record not found')
        if p.action=='approve' and p.linked_buyer_id:
            from .geography import buyer_row_block
            blocked=buyer_row_block(c,p.linked_buyer_id)
            if blocked: raise HTTPException(422,blocked)
        status={'approve':'Approved','reject':'Rejected','duplicate':'Duplicate','reopen':'Pending Review'}[p.action]; c.execute('UPDATE buyer_discovery_leads SET status=?,linked_buyer_id=COALESCE(?,linked_buyer_id),updated_at=? WHERE id=?',(status,p.linked_buyer_id,now(),lead_id)); c.execute('INSERT INTO buyer_discovery_activity(lead_id,actor,action,detail,at) VALUES(?,?,?,?,?)',(lead_id,user['email'],status,json.dumps({'note':p.note,'previous_status':r['status'],'linked_buyer_id':p.linked_buyer_id,'previous_linked_buyer_id':r['linked_buyer_id']}),now()))
    return {'id':lead_id,'status':status}

# Every API/background entry point resolves the shared executor at call time.
from .jobs import run_job
from .management import attach
attach(router, admin)
